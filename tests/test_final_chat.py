import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from final_chat.harness import process, check_citations, execute_skill_script
from final_chat.registry import validate
from final_chat.retrieval import build_index

class FinalChatTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ['MAS_CHAT_BACKEND']='tfidf'
        build_index()

    def test_two_mcp_tools_and_valid_citation(self):
        for question, tool in [('Какой PMID у Cai по ЭКГ?', 'study_identifier'),
                               ('Какая AUC у Attia по ЭКГ?', 'study_metric')]:
            answer=process(question,min_similarity=0)
            self.assertIsNone(answer['stop_reason'])
            self.assertIn(tool,[event['tool'] for event in answer['trace']])
            self.assertTrue(check_citations(answer['answer'],
                {f['id'] for f in answer['found'] if f['status']=='current'}))

    def test_gruwez_and_short_author_question(self):
        short=process('что у Attia')
        self.assertIn('[attia2019-01]',short['answer'])
        for question, tool in [('Какой PMID у Gruwez?', 'study_identifier'),
                               ('Какая AUC у Gruwez?', 'study_metric')]:
            answer=process(question)
            self.assertIsNone(answer['stop_reason'])
            self.assertIn('[gruwez2023-',answer['answer'])
            self.assertIn(tool,[event['tool'] for event in answer['trace']])

    def test_reviewed_upload_enters_rebuilt_search(self):
        from final_chat import retrieval,knowledge_base
        with TemporaryDirectory() as temp:
            file=Path(temp)/'uploaded_docs.json'
            db=Path(temp)/'vectors.sqlite3'
            with patch.object(retrieval,'UPLOADS',file), patch.object(knowledge_base,'UPLOADS',file), patch.object(retrieval,'DB',db):
                text=('Исследование фибрилляции предсердий по ЭКГ описывает искусственный интеллект. '
                      'Внешняя оценка модели выполнялась независимо в нескольких исследовательских группах.')
                item=knowledge_base.add_document(text.encode(),'paper.txt','Проверка модели ФП на ЭКГ',
                                                  'PubMed','https://pubmed.ncbi.nlm.nih.gov/37354171/',2023,'1.0')
                self.assertTrue(retrieval.index_exists())
                self.assertIn(item['id']+'-01',[f['id'] for f in retrieval.search('фибрилляция предсердий ЭКГ внешний интеллект',10,0)])
                with self.assertRaises(ValueError):
                    knowledge_base.add_document((text+' Контакт: private@example.com').encode(),'bad.txt',
                                                'Проверка модели ФП на ЭКГ','PubMed',
                                                'https://pubmed.ncbi.nlm.nih.gov/37354171/',2023,'1.0')
                backup=file.read_bytes()
                file.unlink()
                self.assertEqual(1,knowledge_base.import_documents(backup))
                self.assertTrue(retrieval.index_exists())
                self.assertEqual(item['id'],json.loads(file.read_text())[0]['id'])
                self.assertEqual(0,knowledge_base.import_documents(backup))
                bad=json.loads(backup)
                bad[0]['sections'][0]+=' Контакт: private@example.com'
                with self.assertRaises(ValueError):
                    knowledge_base.import_documents(json.dumps(bad).encode())

    def test_obsolete_is_retrieved_but_not_answered(self):
        result=process('Что исследовали Cai для фибрилляции предсердий по ЭКГ?',min_similarity=0)
        self.assertIn('cai2020_old-01',{f['id'] for f in result['found']})
        self.assertNotIn('[cai2020_old-01]',result['answer'])

    def test_user_note_can_be_corrected_or_removed(self):
        from final_chat import retrieval,knowledge_base
        with TemporaryDirectory() as temp:
            file=Path(temp)/'uploaded_docs.json';db=Path(temp)/'vectors.sqlite3'
            with patch.object(retrieval,'UPLOADS',file),patch.object(knowledge_base,'UPLOADS',file),patch.object(retrieval,'DB',db):
                note='Фибрилляция предсердий и ЭКГ: искусственный интеллект изучался в опубликованной статье. Проверенные факты.'
                args=('Название исследования ФП','PubMed','https://pubmed.ncbi.nlm.nih.gov/37354171/',2023)
                original=knowledge_base.add_document(note.encode(),'note.txt',*args,'1.0')
                revised=knowledge_base.update_document(original['id'],(note+' Другая выжимка.').encode(),*args,'1.1')
                self.assertNotEqual(original['id'],revised['id'])
                self.assertNotIn(original['id'],{d['id'] for d in retrieval.documents()})
                knowledge_base.delete_document(revised['id'])
                self.assertNotIn(revised['id'],{d['id'] for d in retrieval.documents()})
                with self.assertRaises(ValueError):knowledge_base.delete_document('attia2019')
                with self.assertRaises(ValueError):
                    knowledge_base.add_document((note*50).encode(),'note.txt',*args,'1.1')

    def test_stop_and_ask(self):
        self.assertEqual('red_flag',process('Боль в груди и обморок')['stop_reason'])
        self.assertIsNone(process('Что об экземе?')['answer'])
        self.assertEqual('awaiting_human_approval',execute_skill_script('study-metrics','types.py','auc')['stop_reason'])
        self.assertEqual('auc',execute_skill_script('study-metrics','types.py','auc',approved=True)['result'])

    def test_closed_registry_and_citation(self):
        with self.assertRaises(ValueError):validate('unknown',{})
        with self.assertRaises(ValueError):validate('study_metric',{'study_id':'attia2019','metric':'auc','extra':1})
        self.assertFalse(check_citations('Ответ [cai2020_old-01]',{'cai2020-01'}))

    def test_rag_miss_searches_sources_without_answering_from_abstract(self):
        candidate={'identifier':'pubmed:123','title':'Example ECG study',
                   'abstract':'External abstract must not appear in trace',
                   'url':'https://pubmed.ncbi.nlm.nih.gov/123/'}
        with patch('final_chat.harness._find_source_candidates',return_value={
            'items':[candidate],'errors':{}}):
            result=process('Что изучали Attia по ЭКГ?',min_similarity=1.0)
        self.assertEqual('нет в базе',result['answer'])
        self.assertEqual(candidate,result['candidates']['items'][0])
        event=next(e for e in result['trace'] if e['tool']=='source_search')
        self.assertEqual(1,event['result']['candidate_count'])
        self.assertNotIn(candidate['abstract'],str(event))
        self.assertTrue(event['privacy_hook']['external_text_checked'])

if __name__=='__main__':unittest.main()
