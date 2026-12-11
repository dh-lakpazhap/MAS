"""Bounded research assistant: a factual answer needs a current source and MCP facts."""
import json
from pathlib import Path
import re
from datetime import datetime,timezone
from final_chat.registry import validate
from final_chat.retrieval import search,ROOT
from final_chat.mcp_client import invoke
from final_chat.skills_runtime import catalog,read_skill,scan,run_script
from final_chat.generation import choose_sentence
from plain_language import snapshot

TRACE=ROOT/'data'/'trace.jsonl'
REF=re.compile(r'\[([a-z0-9_]+-\d{2})\]')
RISK=re.compile(r'боль в груди|задыха|не могу дышать|потер[яил] сознани|обморок|внезапн.{0,30}слабост|суицид',re.I)
CLINICAL=re.compile(r'у меня|у ребёнка|мне поставили|диагноз|лечени|симптом|какое лекарство|какую доз|назначить|что принимать|мо[яию] экг',re.I)
DOMAIN=re.compile(r'фибрилляц|предсерди|аритми|экг|ecg|atrial fibrillation|attia|аттиа|cai|цай|кай|gruwez|грюве',re.I)
PII=re.compile(r'[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|\+?\d[\d ()-]{9,}\d|\b(?:ФИО|паспорт|СНИЛС)\s*[:=]\s*[^,;\n]+',re.I)

def check_citations(answer,allowed_ids):
    ids=REF.findall(answer)
    return bool(ids) and set(ids)<=set(allowed_ids) and not re.search(r'\[[^\]]+\]',REF.sub('',answer))

def privacy_hook(value):
    """After every external text read, detect sensitive content; trace stores no raw text."""
    return {'pii_detected':bool(PII.search(json.dumps(value,ensure_ascii=False,default=str))),
            'external_text_checked':True}

def _log(step,tool,args,result,reason=None,privacy=None,pre_call=None):
    safe_args={k:(v if k in ('study_id','metric','level','name','top_k','min_similarity') else '[скрыто]') for k,v in args.items()}
    if isinstance(result,list):
        result=[{'id':v.get('id'),'version':v.get('version'),'similarity':v.get('similarity')}
                if isinstance(v,dict) and tool=='search' else v for v in result]
    if isinstance(result,str):result={'text':'[скрыто]'}
    if tool=='source_search' and isinstance(result,dict):
        result={'candidate_count':len(result.get('items',[])),
                'failed_sources':list(result.get('errors',{}))}
    record={'at':datetime.now(timezone.utc).isoformat(),'step':step,'tool':tool,'arguments':safe_args,
            'result':result,'stop_reason':reason}
    if privacy is not None:record['privacy_hook']=privacy
    if pre_call is not None:record['pre_call_hook']=pre_call
    TRACE.parent.mkdir(parents=True,exist_ok=True)
    with TRACE.open('a',encoding='utf-8') as file:file.write(json.dumps(record,ensure_ascii=False,default=str)+'\n')
    return record

def _study(question):
    q=question.lower()
    ids=[]
    if re.search(r'attia|аттиа',q):ids.append('attia2019')
    if re.search(r'\bcai\b|цай|кай',q):ids.append('cai2020')
    if re.search(r'gruwez|грюве',q):ids.append('gruwez2023')
    return ids[0] if len(ids)==1 else None

def _metric(question,study):
    q=question.lower()
    if study=='attia2019':
        if 'auc' in q:return 'auc'
        if 'специф' in q or 'specificity' in q:return 'specificity'
        if 'пациент' in q:return 'patients'
    if study=='cai2020':
        if 'точност' in q or 'accuracy' in q:return 'accuracy'
        if 'чувств' in q or 'sensitivity' in q:return 'sensitivity'
        if 'специф' in q or 'specificity' in q:return 'specificity'
        if 'сколько' in q and ('запис' in q or 'экг' in q):return 'test_ecgs'
    if study=='gruwez2023' and 'auc' in q:return 'auc'
    return None

def _excerpt(question,fragment):
    sentences=re.split(r'(?<=[.!?])\s+',fragment['text'])
    words=set(re.findall(r'[a-zа-яё]{4,}',question.lower()))
    return max(sentences,key=lambda s:len(words & set(re.findall(r'[a-zа-яё]{4,}',s.lower()))))

def _find_source_candidates():
    """The external search supplies review candidates, never answer context."""
    from research_pipeline import collect_candidates
    from datetime import date
    try:
        return collect_candidates('atrial fibrillation ECG deep learning', rows=3,
                                  date_from=date(2019,1,1), date_to=datetime.now(timezone.utc).date())
    except Exception as exc:
        return {'items':[], 'errors':{'external_search':type(exc).__name__}}

def process(question,top_k=5,min_similarity=0.16,max_steps=9,policy_path=None,approval_override=None):
    policy=json.loads(Path(policy_path or ROOT/'policy.json').read_text(encoding='utf-8'))
    events=[];step=0;active_tool='scope_gate'
    def stop(reason,by,pending_tool=None,error_type=None,detail=None,error=None):
        result={'status':'stopped'}
        if error_type:result['error_type']=error_type
        events.append(_log(step,by,{}, result,reason))
        # stop_detail / error / failed_tool нужны только интерфейсу, чтобы объяснить
        # причину остановки человеческим языком; в журнал JSONL они не пишутся.
        return {'answer':None,'stop_reason':reason,'stop_step':step,'pending_tool':pending_tool,
                'found':[],'trace':events,'stop_detail':detail,'error':error,'failed_tool':by}
    def tool(name,args,func,external=False):
        nonlocal step,active_tool
        step+=1
        active_tool=name
        if step>max_steps:raise RuntimeError('step_limit')
        validate(name,args)
        permission='allow' if name==approval_override and policy.get(name)=='ask' else policy.get(name,'deny')
        if permission!='allow':raise PermissionError(f'{permission}:{name}')
        value=func()
        hook=privacy_hook(value) if external else None
        event=_log(step,name,args,{'skill_read':True} if name=='read_skill' else value,
                   privacy=hook,pre_call={'schema_valid':True,'permission':'allow'})
        events.append(event)
        return value
    risk=RISK.search(question)
    if risk:return stop('red_flag','safety_gate',detail={'phrase':risk.group(0)})
    clinical=CLINICAL.search(question)
    if clinical:return stop('outside_scope','scope_gate',detail={'kind':'clinical','phrase':clinical.group(0)})
    if not DOMAIN.search(question):return stop('outside_scope','scope_gate',detail={'kind':'topic'})
    try:
        if approval_override:events.append(_log(step,'human_approval',{'name':approval_override},{'decision':'allow_once'}))
        tool('scan',{},scan)
        tool('catalog',{},catalog)
        study=_study(question)
        # A surname-only question needs the fixed research context for retrieval.
        search_query=(question+' фибрилляция предсердий ЭКГ исследование') if study else question
        found=tool('search',{'query':search_query,'top_k':top_k,'min_similarity':min_similarity},
                   lambda:search(search_query,top_k,min_similarity),True)
        # ESC guideline is reserved for the structured synthetic-case route.
        current=[f for f in found if f['status']=='current' and not f['id'].startswith('esc2024-')]
        if study:current=[f for f in current if f['id'].startswith(study+'-')]
        if not current:
            candidates=tool('source_search',
                            {'topic':'atrial fibrillation ECG deep learning','rows':3},
                            _find_source_candidates,True)
            return {'answer':'нет в базе','stop_reason':None,'stop_step':None,'no_answer_reason':'no_current_fragment',
                    'found':found,'candidates':candidates,'trace':events}
        asks_id=bool(re.search(r'pmid|doi|идентификатор|код|год публикации',question,re.I))
        asks_metric=bool(re.search(r'auc|специф|specificity|строк|метрик|сколько пациент|сколько запис|сколько экг|точност|чувств',question,re.I))
        if re.search(r'рандомиз|трансформер|антикоагулянт|стоимость|наследств',question,re.I):
            return {'answer':'нет в базе','stop_reason':None,'stop_step':None,'no_answer_reason':'unsupported_topic','found':found,'trace':events}
        metric=_metric(question,study)
        if (asks_id or asks_metric) and (not study or (asks_metric and not metric)):
            return {'answer':'нет в базе','stop_reason':None,'stop_step':None,
                    'no_answer_reason':'need_single_study' if not study else 'unknown_metric','found':found,'trace':events}
        facts=[]
        if asks_id:
            for level in (1,2):tool('read_skill',{'name':'study-identifiers','level':level},
                                    lambda level=level:read_skill('study-identifiers',level),True)
            data=tool('study_identifier',{'study_id':study},lambda:invoke('study_identifier',{'study_id':study}),True)
            facts.append(f"PMID: {data['pmid']}; DOI: {data['doi']}; год: {data['year']} (MCP).")
        if asks_metric:
            for level in (1,2):tool('read_skill',{'name':'study-metrics','level':level},
                                    lambda level=level:read_skill('study-metrics',level),True)
            data=tool('study_metric',{'study_id':study,'metric':metric},
                      lambda:invoke('study_metric',{'study_id':study,'metric':metric}),True)
            facts.append(f"Строка {data['row']}: {data['metric']} = {data['value']} {data['unit']} "
                         f"для {data['dataset']} (MCP).")
        selected=next((f for f in current if f['id'].endswith('-02')==asks_metric),current[0])
        sentence=tool('generate',{'query':question,'fragment_id':selected['id']},
                      lambda:choose_sentence(question,selected,_excerpt(question,selected)),True)
        # Never copy a numerical result from an abstract into the response.
        if re.search(r'\d',sentence):sentence='Исследование описано в действующей карточке источника.'
        answer=' '.join(facts+[sentence])+f" [{selected['id']}]"
        if not check_citations(answer,{f['id'] for f in current}):return stop('invalid_citation','check_citations')
        return {'answer':answer,'stop_reason':None,'stop_step':None,'found':found,'trace':events}
    except Exception as exc:
        message=str(exc)
        pending=message.split(':',1)[1] if message.startswith('ask:') else None
        if pending:reason='awaiting_human_approval'
        elif message.startswith('deny:'):reason='permission_denied'
        elif message=='step_limit':reason='step_limit'
        elif message=='model_unavailable' or isinstance(exc,ImportError):reason='model_unavailable'
        else:reason='tool_error'
        return stop(reason,active_tool,pending,type(exc).__name__,error=snapshot(exc))

def execute_skill_script(name,script,value,approved=False,policy_path=None):
    """The ask permission suspends execution until the user explicitly approves."""
    policy=json.loads(Path(policy_path or ROOT/'policy.json').read_text(encoding='utf-8'))
    args={'name':name,'script':script,'value':value}
    validate('run_script',args)
    permission=policy.get('run_script','deny')
    if permission=='deny' or (permission=='ask' and not approved):
        reason='permission_denied' if permission=='deny' else 'awaiting_human_approval'
        event=_log(1,'run_script',args,{'status':'stopped'},reason)
        return {'result':None,'stop_reason':reason,'stop_step':1,'trace':[event]}
    result=run_script(name,script,value)
    event=_log(1,'run_script',args,{'output':result})
    return {'result':result,'stop_reason':None,'stop_step':None,'trace':[event]}
