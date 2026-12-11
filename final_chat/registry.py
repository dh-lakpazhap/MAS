"""Closed tool registry: any unexpected field or tool name is rejected."""
SCHEMAS = {
    "build_index": {"type":"object","properties":{},"required":[],"additionalProperties":False},
    "search": {"type":"object","properties":{"query":{"type":"string"},"top_k":{"type":"integer"},"min_similarity":{"type":"number"}},"required":["query","top_k","min_similarity"],"additionalProperties":False},
    "source_search": {"type":"object","properties":{"topic":{"type":"string"},"rows":{"type":"integer"}},"required":["topic","rows"],"additionalProperties":False},
    "catalog": {"type":"object","properties":{},"required":[],"additionalProperties":False},
    "scan": {"type":"object","properties":{},"required":[],"additionalProperties":False},
    "read_skill": {"type":"object","properties":{"name":{"type":"string"},"level":{"type":"integer"}},"required":["name","level"],"additionalProperties":False},
    "run_script": {"type":"object","properties":{"name":{"type":"string"},"script":{"type":"string"},"value":{"type":"string"}},"required":["name","script","value"],"additionalProperties":False},
    "study_identifier": {"type":"object","properties":{"study_id":{"type":"string"}},"required":["study_id"],"additionalProperties":False},
    "study_metric": {"type":"object","properties":{"study_id":{"type":"string"},"metric":{"type":"string"}},"required":["study_id","metric"],"additionalProperties":False},
    "calculate_cha2ds2_va": {"type":"object","properties":{"age":{"type":"integer"},"heart_failure":{"type":"boolean"},"hypertension":{"type":"boolean"},"diabetes":{"type":"boolean"},"prior_stroke_tia":{"type":"boolean"},"vascular_disease":{"type":"boolean"}},"required":["age","heart_failure","hypertension","diabetes","prior_stroke_tia","vascular_disease"],"additionalProperties":False},
    "generate": {"type":"object","properties":{"query":{"type":"string"},"fragment_id":{"type":"string"}},"required":["query","fragment_id"],"additionalProperties":False},
}

def validate(name,args):
    if name not in SCHEMAS:raise ValueError('unknown_tool')
    schema=SCHEMAS[name]
    if not isinstance(args,dict) or set(args)!=set(schema['required']):raise ValueError('invalid_arguments')
    types={'string':str,'integer':int,'number':(int,float),'boolean':bool}
    for key,value in args.items():
        expected=schema['properties'][key]['type']
        if (isinstance(value,bool) and expected!='boolean') or not isinstance(value,types[expected]):
            raise ValueError('invalid_arguments')
