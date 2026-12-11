import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from final_chat.case_harness import process_case
from final_chat.harness import check_citations
from final_chat.mcp_client import invoke
from final_chat.mcp_server import call
from final_chat.registry import validate
from final_chat.retrieval import build_index

CASE={'synthetic_confirmed':True,'age':68,'af_documented':True,
      'ecg_context':'sinus','symptoms':['сердцебиение'],
      'heart_failure':False,'hypertension':True,'diabetes':False,
      'prior_stroke_tia':False,'vascular_disease':False}

class EducationalCaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ['MAS_CHAT_BACKEND']='tfidf'
        build_index()

    def test_exact_score_from_stdio_mcp_and_grounded_sources(self):
        result=process_case(CASE)
        self.assertIsNone(result['stop_reason'])
        self.assertEqual(2,result['score']['score']) # age 65–74 + hypertension
        self.assertEqual('ESC/EACTS 2024, Table 10',result['score']['row'])
        self.assertIn('calculate_cha2ds2_va',[e['tool'] for e in result['trace']])
        self.assertTrue(check_citations(result['answer'],{f['id'] for f in result['found']}))
        self.assertIn('esc2024-01',{f['id'] for f in result['found']})
        self.assertIn('attia2019-01',{f['id'] for f in result['found']})
        self.assertNotIn('сердцебиение',str(result['trace']))

    def test_age_boundaries_and_weights(self):
        args={k:CASE[k] for k in ('age','heart_failure','hypertension','diabetes','prior_stroke_tia','vascular_disease')}
        self.assertEqual(2,invoke('calculate_cha2ds2_va',args)['score'])
        args['age']=75;args['prior_stroke_tia']=True
        self.assertEqual(5,call('calculate_cha2ds2_va',args)['score'])
        args['age']=64
        self.assertEqual(3,call('calculate_cha2ds2_va',args)['score'])
        with self.assertRaises(ValueError):
            validate('calculate_cha2ds2_va',args|{'dose':'extra'})
        with self.assertRaises(ValueError):
            validate('calculate_cha2ds2_va',args|{'age':True})

    def test_alarm_and_incomplete_case_stop_before_calculator(self):
        with patch('final_chat.case_harness.invoke') as client:
            alarm=process_case(CASE|{'symptoms':['обморок']})
            self.assertEqual(('red_flag',0,None),(alarm['stop_reason'],alarm['stop_step'],alarm['answer']))
            self.assertEqual('safety_gate',alarm['failed_tool'])
            self.assertEqual('outside_scope',process_case(CASE|{'af_documented':False})['stop_reason'])
            self.assertEqual('missing_data',process_case(CASE|{'diabetes':None})['stop_reason'])
            client.assert_not_called()

    def test_policy_denies_calculator(self):
        with TemporaryDirectory() as folder:
            source=json.loads((Path(__file__).resolve().parents[1]/'final_chat/policy.json').read_text())
            source['calculate_cha2ds2_va']='deny'
            path=Path(folder)/'policy.json';path.write_text(json.dumps(source))
            result=process_case(CASE,policy_path=path)
        self.assertEqual('permission_denied',result['stop_reason'])
        self.assertIsNone(result['score'])

    def test_free_text_normalizes_and_blocks_alarm_before_tools(self):
        from final_chat.case_terms import normalize_symptoms
        self.assertEqual(['palpitations','fatigue'],
                         normalize_symptoms([], 'Сердцебиение и усталость')['terms'])
        with patch('final_chat.case_harness.invoke') as client:
            result=process_case(CASE|{'symptoms':[],'symptom_text':'Боль в груди, сердцебиение'})
            self.assertEqual('red_flag',result['stop_reason'])
            client.assert_not_called()

    def test_external_research_gets_only_normalized_generic_terms(self):
        candidate={'items':[{'title':'Example','url':'https://pubmed.ncbi.nlm.nih.gov/1/'}],'errors':{}}
        with patch('research_pipeline.collect_candidates',return_value=candidate) as search:
            result=process_case(CASE|{'symptoms':[],'symptom_text':'Мне кажется сердцебиение',
                                      'find_articles':True})
        self.assertIsNone(result['stop_reason'])
        self.assertEqual(candidate,result['candidates'])
        self.assertEqual('atrial fibrillation ECG palpitations',search.call_args.args[0])
        self.assertNotIn('Мне кажется',str(result['trace']))
        self.assertIn('source_search',[e['tool'] for e in result['trace']])

if __name__=='__main__':unittest.main()
