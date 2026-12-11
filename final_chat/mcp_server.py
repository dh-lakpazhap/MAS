"""Local stdio MCP: paper facts and deterministic educational score calculation."""
import json
from pathlib import Path
import sys
from final_chat.registry import SCHEMAS,validate

ROOT=Path(__file__).resolve().parent
LOOKUP=json.loads((ROOT/'data'/'lookup.json').read_text(encoding='utf-8'))
TOOLS={k:SCHEMAS[k] for k in ('study_identifier','study_metric','calculate_cha2ds2_va')}

def calculate_cha2ds2_va(data):
    """ESC 2024 Table 10 weights; accepts established factors, never infers diagnoses."""
    age=data['age']
    if not 18 <= age <= 110:raise ValueError('age_out_of_range')
    weights={
        'heart_failure':int(data['heart_failure']),
        'hypertension':int(data['hypertension']),
        'age':2 if age>=75 else 1 if age>=65 else 0,
        'diabetes':int(data['diabetes']),
        'prior_stroke_tia':2*int(data['prior_stroke_tia']),
        'vascular_disease':int(data['vascular_disease']),
    }
    return {'scale':'CHA2DS2-VA','score':sum(weights.values()),'components':weights,
            'row':'ESC/EACTS 2024, Table 10','source_id':'esc2024-01',
            'source_url':'https://academic.oup.com/eurheartj/article/45/36/3314/7738779'}

def call(name,arguments):
    if name not in TOOLS:raise ValueError('unknown_tool')
    validate(name,arguments)
    if name=='calculate_cha2ds2_va':return calculate_cha2ds2_va(arguments)
    study=LOOKUP['studies'].get(arguments['study_id'])
    if study is None:return {'error':'нет в базе'}
    if name=='study_identifier':
        return {'study_id':arguments['study_id'],'pmid':study['pmid'],'doi':study['doi'],'year':study['year']}
    metric=study['metrics'].get(arguments['metric'])
    if metric is None:return {'error':'нет в базе'}
    return {'study_id':arguments['study_id'],'metric':arguments['metric'],**metric}

def respond(req):
    method=req.get('method');params=req.get('params') or {}
    if method=='initialize':
        result={'protocolVersion':'2024-11-05','capabilities':{'tools':{}},'serverInfo':{'name':'mas-study-facts','version':'1.0.0'}}
    elif method=='tools/list':
        result={'tools':[{'name':name,'description':'Deterministic curated bibliographic facts or ESC 2024 educational score','inputSchema':schema} for name,schema in TOOLS.items()]}
    elif method=='tools/call':
        try:
            data=call(params['name'],params.get('arguments',{}))
            result={'content':[{'type':'text','text':json.dumps(data,ensure_ascii=False)}],'isError':'error' in data}
        except (ValueError,KeyError) as exc:
            result={'content':[{'type':'text','text':str(exc)}],'isError':True}
    elif method=='notifications/initialized':return None
    else:return {'jsonrpc':'2.0','id':req.get('id'),'error':{'code':-32601,'message':'Method not found'}}
    return {'jsonrpc':'2.0','id':req.get('id'),'result':result}

def main():
    reader=sys.stdin.buffer;writer=sys.stdout.buffer
    while True:
        headers={}
        while True:
            line=reader.readline()
            if not line:return
            if line in (b'\r\n',b'\n'):break
            key,_,value=line.decode('ascii').partition(':');headers[key.lower().strip()]=value.strip()
        req=json.loads(reader.read(int(headers.get('content-length','0'))))
        output=respond(req)
        if output is not None:
            body=json.dumps(output,ensure_ascii=False).encode('utf-8')
            writer.write(f'Content-Length: {len(body)}\r\n\r\n'.encode('ascii')+body);writer.flush()
if __name__=='__main__':main()
