"""Educational synthetic AF case: bounded retrieval and MCP-only score calculation."""
import json
from pathlib import Path
import re

from final_chat.harness import _log, check_citations, privacy_hook
from final_chat.mcp_client import invoke
from final_chat.registry import validate
from final_chat.retrieval import ROOT, chunks, search
from final_chat.case_terms import normalize_symptoms

FACTORS=('heart_failure','hypertension','diabetes','prior_stroke_tia','vascular_disease')
ALARM={'боль в груди','обморок','выраженная одышка'}

def process_case(case, max_steps=5, policy_path=None):
    """Return no score on alarms, unknown inputs or missing confirmed AF.

    No free patient text or laboratory measurements are sent to the model,
    MCP or JSONL trace. The case is never saved as a patient record.
    """
    policy=json.loads(Path(policy_path or ROOT/'policy.json').read_text(encoding='utf-8'))
    events=[]
    step=0
    def stop(reason,tool,detail=None):
        events.append(_log(step,tool,{}, {'status':'stopped'},reason))
        return {'answer':None,'score':None,'found':[], 'trace':events,
                'stop_reason':reason,'stop_step':step,'failed_tool':tool,'detail':detail}
    if not case.get('synthetic_confirmed'):
        return stop('outside_scope','scope_gate','Только вымышленные случаи без данных пациента.')
    free_text=case.get('symptom_text','')
    if privacy_hook(free_text)['pii_detected']:
        return stop('outside_scope','privacy_gate','Удалите личные данные из описания.')
    try:normalized=normalize_symptoms(case.get('symptoms',[]),free_text)
    except ValueError:return stop('invalid_arguments','input_gate')
    if normalized['alarms'] or ALARM.intersection(case.get('symptoms',[])):
        return stop('red_flag','safety_gate','В учебном случае указан тревожный признак.')
    if case.get('af_documented') is not True:
        return stop('outside_scope','scope_gate','Шкала применяется только при уже установленной ФП.')
    if any(case.get(key) is None for key in FACTORS):
        return stop('missing_data','input_gate','Один или несколько факторов не указаны.')
    args={'age':case.get('age'),**{key:case[key] for key in FACTORS}}
    try:validate('calculate_cha2ds2_va',args)
    except ValueError:return stop('invalid_arguments','input_gate')

    def tool(name,arguments,func,external=False):
        nonlocal step
        step+=1
        if step>max_steps:return None,'step_limit'
        validate(name,arguments)
        permission=policy.get(name,'deny')
        if permission!='allow':return None,('awaiting_human_approval' if permission=='ask' else 'permission_denied')
        result=func()
        events.append(_log(step,name,arguments,result,
                           privacy=privacy_hook(result) if external else None,
                           pre_call={'schema_valid':True,'permission':'allow'}))
        return result,None

    try:
        # Retrieve the relevant guideline and study fragments, including their versions.
        query=('ESC CHA2DS2-VA фибрилляция предсердий таблица факторов риска '
               +('синусовый ритм Attia ИИ ЭКГ' if case.get('ecg_context')=='sinus' else 'Cai ИИ ЭКГ')
               +' '+' '.join(normalized['terms']))
        found,error=tool('search',{'query':query,'top_k':len(list(chunks())),'min_similarity':0.0},
                         lambda:search(query,len(list(chunks())),0.0),True)
        if error:return stop(error,'search')
        by_id={f['id']:f for f in found if f['status']=='current'}
        guideline=by_id.get('esc2024-01')
        research_ids=(['attia2019-01','gruwez2023-01'] if case.get('ecg_context')=='sinus'
                      else ['cai2020-01'])
        if not guideline:return stop('no_grounding','search')
        result,error=tool('calculate_cha2ds2_va',args,
                          lambda:invoke('calculate_cha2ds2_va',args),True)
        if error:return stop(error,'calculate_cha2ds2_va')
        # This sentence is a source excerpt, not a patient-specific inference.
        answer=(f"В вымышленном случае сумма по CHA₂DS₂-VA: {result['score']} "
                f"(MCP; {result['row']}). Перечень факторов взят из учебной карточки ESC [{guideline['id']}]. "
                'Оценка не является диагнозом или назначением лечения.')
        shown=[guideline]
        for research_id in research_ids:
            study=by_id.get(research_id)
            if not study:continue
            sentence=re.split(r'(?<=[.!?])\s+',study['text'])[0]
            answer+=f" Для контекста исследований ИИ-ЭКГ: {sentence} [{study['id']}]."
            shown.append(study)
        if not check_citations(answer,{f['id'] for f in shown}):return stop('invalid_citation','check_citations')
        candidates=None
        if case.get('find_articles'):
            # The publication agents receive only generic normalized words.
            from research_pipeline import collect_candidates
            from datetime import date,datetime,timezone
            topic='atrial fibrillation ECG '+' '.join(normalized['terms'])
            def fetch():
                try:return collect_candidates(topic,rows=3,date_from=date(2019,1,1),
                                              date_to=datetime.now(timezone.utc).date(),timeout=30)
                except Exception as exc:return {'items':[], 'errors':{'search':type(exc).__name__}}
            candidates,error=tool('source_search',{'topic':topic,'rows':3},fetch,True)
            if error:return stop(error,'source_search')
        return {'answer':answer,'score':result,'found':shown,'trace':events,
                'normalized':normalized,'candidates':candidates,
                'stop_reason':None,'stop_step':None,'failed_tool':None}
    except Exception as exc:
        # No raw case fields or exception body are written to the trace.
        return stop('tool_error', 'case_harness', type(exc).__name__)
