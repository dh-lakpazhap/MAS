import os
import unittest
from datetime import date
from urllib.error import HTTPError, URLError

import plain_language as pl
import diagnostics


class FakeHTTP(Exception):
    def __init__(self, status):
        super().__init__(f'{status} Client Error')
        self.response = type('R', (), {'status_code': status})()


class ConnectionError(Exception):  # noqa: A001 — имитация requests.ConnectionError по имени класса
    pass


class ClassifyTests(unittest.TestCase):
    def test_kinds(self):
        self.assertEqual('rate_limit', pl.classify(FakeHTTP(429)))
        self.assertEqual('auth', pl.classify(FakeHTTP(401)))
        self.assertEqual('server', pl.classify(FakeHTTP(503)))
        self.assertEqual('no_internet', pl.classify(ConnectionError('HTTPSConnectionPool: Max retries exceeded')))
        self.assertEqual('timeout', pl.classify(TimeoutError('timed out')))
        self.assertEqual('missing_library', pl.classify(ModuleNotFoundError("No module named 'chromadb'", name='chromadb')))
        self.assertEqual('model_download', pl.classify(OSError("We couldn't connect to 'https://huggingface.co'")))
        self.assertEqual('bad_response', pl.classify(ValueError('Europe PMC вернул неожиданный ответ')))
        self.assertEqual('unknown', pl.classify(RuntimeError('boom')))

    def test_snapshot_roundtrip(self):
        snap = pl.snapshot(FakeHTTP(429))
        self.assertEqual(429, snap['status'])
        self.assertEqual('rate_limit', pl.classify(snap))


class ProblemTextTests(unittest.TestCase):
    def assert_human(self, problem):
        """Нет «питоновского» жаргона в основном тексте."""
        shown = ' '.join([problem.title, problem.what, problem.area, *problem.todo])
        for jargon in ('Traceback', 'Error:', 'tool_error', 'red_flag', 'harness', 'JSONL', 'Exception'):
            self.assertNotIn(jargon, shown)
        self.assertTrue(problem.todo, 'должно быть, что делать')
        self.assertTrue(problem.area)

    def test_missing_library_is_admin_task_with_name(self):
        p = pl.from_exception(ModuleNotFoundError('x', name='chromadb'), 'retrieval', 'поиск')
        self.assertEqual('admin', p.who)
        self.assertIn('chromadb', p.what)
        self.assertIn('Установка', p.area)
        self.assertIn('ModuleNotFoundError', p.tech)   # подробности есть, но только в tech
        self.assertNotIn('ModuleNotFoundError', p.what)
        self.assert_human(p)

    def test_source_errors_name_the_source(self):
        p = pl.from_source_error('pubmed', 'timeout')
        self.assertIn('PubMed', p.title)
        self.assertIn('PubMed', p.area)
        self.assertEqual('wait', p.who)
        self.assert_human(p)
        p = pl.from_source_error('europepmc', 'HTTPSConnectionPool(host=...): Max retries exceeded')
        self.assertIn('Europe PMC', p.title)
        self.assert_human(p)

    def test_every_stop_reason_has_plain_text(self):
        for reason in ('red_flag', 'outside_scope', 'step_limit', 'awaiting_human_approval',
                       'permission_denied', 'invalid_citation', 'model_unavailable', 'tool_error'):
            turn = {'stop_reason': reason, 'pending_tool': 'run_script', 'failed_tool': 'search',
                    'error': pl.snapshot(RuntimeError('x')), 'stop_detail': None}
            p = pl.from_stop(turn, 12)
            self.assert_human(p)
            self.assertNotEqual(reason, p.title)

    def test_red_flag_quotes_the_phrase_and_gives_emergency_hint(self):
        p = pl.from_stop({'stop_reason': 'red_flag', 'stop_detail': {'phrase': 'боль в груди'}})
        self.assertIn('боль в груди', p.what)
        self.assertTrue(any('112' in t for t in p.todo))

    def test_scope_variants(self):
        clinical = pl.from_stop({'stop_reason': 'outside_scope', 'stop_detail': {'kind': 'clinical', 'phrase': 'лечени'}})
        topic = pl.from_stop({'stop_reason': 'outside_scope', 'stop_detail': {'kind': 'topic'}})
        self.assertIn('лечени', clinical.what)
        self.assertNotEqual(clinical.title, topic.title)

    def test_model_unavailable_distinguishes_missing_library(self):
        missing = pl.from_stop({'stop_reason': 'model_unavailable', 'failed_tool': 'search',
                                'error': pl.snapshot(ModuleNotFoundError('x', name='sentence_transformers'))})
        self.assertEqual('admin', missing.who)
        ollama = pl.from_stop({'stop_reason': 'model_unavailable', 'failed_tool': 'generate',
                               'error': pl.snapshot(RuntimeError('model_unavailable'))})
        self.assertIn('Ollama', ollama.what)

    def test_no_answer_reasons(self):
        for why in ('no_current_fragment', 'unsupported_topic', 'need_single_study', 'unknown_metric'):
            p = pl.from_no_answer({'no_answer_reason': why, 'found': []}, 0.5)
            self.assertEqual('info', p.level)
            self.assert_human(p)
        obsolete = pl.from_no_answer({'no_answer_reason': 'no_current_fragment',
                                      'found': [{'status': 'obsolete'}]}, 0.1)
        self.assertIn('устаревш', obsolete.what)

    def test_validate_search_reports_everything_at_once(self):
        issues = pl.validate_search('deep learning', date(2025, 1, 1), date(2020, 1, 1))
        text = ' '.join(i.what for i in issues)
        self.assertIn('atrial fibrillation', text)
        self.assertIn('ECG', text)
        self.assertEqual(2, len(issues))                 # слова + даты
        self.assertEqual([], pl.validate_search('atrial fibrillation ECG', date(2020, 1, 1), date(2025, 1, 1)))
        self.assertEqual(1, len(pl.validate_search('  ', date(2020, 1, 1), date(2025, 1, 1))))

    def test_empty_search_explains_missing_abstracts(self):
        found = {'items': [], 'errors': {}, 'stats': {'pubmed': {'received': 5, 'no_abstract': 5, 'pii_removed': 0}}}
        p = pl.from_empty_search(found, date(2020, 1, 1), date(2025, 1, 1), 5)
        self.assertIn('нет аннотации', p.what)


class RenderingHelpersTests(unittest.TestCase):
    def test_citations_become_titles(self):
        found = [{'id': 'attia2019-01', 'title': 'Attia et al., Lancet 2019: AI-enabled ECG'}]
        out = pl.humanize_citations('Текст. [attia2019-01]', found)
        self.assertNotIn('[attia2019-01]', out)
        self.assertIn('Attia et al., Lancet 2019', out)
        self.assertIn('из таблицы показателей', pl.humanize_citations('PMID: 1 (MCP). [attia2019-01]', found))

    def test_steps_are_human(self):
        steps = pl.describe_steps([{'tool': 'search', 'result': [1, 2, 3]}, {'tool': 'read_skill'},
                                   {'tool': 'scope_gate', 'stop_reason': 'outside_scope'}])
        self.assertEqual(2, len(steps))
        self.assertIn('фрагментов: 3', steps[0]['note'])
        self.assertFalse(steps[1]['ok'])


class HarnessIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ['MAS_CHAT_BACKEND'] = 'tfidf'
        from final_chat.retrieval import build_index
        build_index()

    def test_stop_details_reach_the_ui(self):
        from final_chat.harness import process
        red = process('У меня боль в груди')
        self.assertEqual('red_flag', red['stop_reason'])
        self.assertEqual('боль в груди', red['stop_detail']['phrase'])
        self.assertIn('боль в груди', pl.from_stop(red).what)
        clinical = process('Какое лечение ФП по ЭКГ?')
        self.assertEqual('clinical', clinical['stop_detail']['kind'])
        topic = process('Что об экземе?')
        self.assertEqual('topic', topic['stop_detail']['kind'])

    def test_no_answer_reason(self):
        from final_chat.harness import process
        r = process('Какая AUC у Attia и Cai по ЭКГ?', min_similarity=0)
        # оба автора → исследование не определено
        self.assertEqual('нет в базе', r['answer'])
        self.assertEqual('need_single_study', r['no_answer_reason'])

    def test_tool_error_carries_error_snapshot(self):
        from unittest.mock import patch
        from final_chat import harness
        with patch.object(harness, 'search', side_effect=ModuleNotFoundError('x', name='chromadb')):
            r = harness.process('Что изучали Attia по ЭКГ?')
        self.assertEqual('model_unavailable', r['stop_reason'])
        self.assertEqual('search', r['failed_tool'])
        problem = pl.from_stop(r)
        self.assertIn('chromadb', problem.what + problem.tech)


class DiagnosticsTests(unittest.TestCase):
    def test_libraries(self):
        self.assertEqual('ok', diagnostics.check_libraries(lambda m: object())['status'])
        bad = diagnostics.check_libraries(lambda m: None if m == 'chromadb' else object())
        self.assertEqual('fail', bad['status'])
        self.assertIn('Хранилище', bad['detail'])
        self.assertEqual('ok', diagnostics.check_libraries(lambda m: None if m == 'chromadb' else object(),
                                                           backend='tfidf')['status'])

    def test_sources(self):
        def opener(request, timeout):
            if 'ebi.ac.uk' in request.full_url:
                raise URLError('no route')
            class R:
                def close(self): pass
            return R()
        pubmed, europe = diagnostics.check_sources(opener)
        self.assertEqual('ok', pubmed['status'])
        self.assertEqual('fail', europe['status'])
        self.assertIn('Не отвечает', europe['detail'])

    def test_http_error_still_means_reachable(self):
        def opener(request, timeout):
            raise HTTPError(request.full_url, 403, 'Forbidden', {}, None)
        self.assertEqual('ok', diagnostics.check_sources(opener)[0]['status'])

    def test_summary(self):
        ok = {'status': 'ok', 'optional': False, 'label': 'a'}
        optional_fail = {'status': 'fail', 'optional': True, 'label': 'b'}
        required_fail = {'status': 'fail', 'optional': False, 'label': 'c'}
        self.assertEqual('ok', diagnostics.summary([ok])[0])
        self.assertEqual('warn', diagnostics.summary([ok, optional_fail])[0])
        self.assertEqual('fail', diagnostics.summary([ok, required_fail])[0])

    def test_answer_model_off_by_default(self):
        c = diagnostics.check_answer_model(setting=lambda name, default='': '')
        self.assertEqual('ok', c['status'])

    def test_knowledge_base(self):
        self.assertEqual('fail', diagnostics.check_knowledge_base(lambda: [])['status'])
        def broken():
            raise ValueError('bad json')
        self.assertEqual('fail', diagnostics.check_knowledge_base(broken)['status'])


class CheckDocumentTests(unittest.TestCase):
    def test_all_problems_listed_together(self):
        from final_chat.knowledge_base import check_document
        problems = check_document(b'', 'x.txt', 'коротко', 'PubMed', 'https://example.com/x', 2023, 'v 1!')
        self.assertGreaterEqual(len(problems), 4)
        good = ('Исследование фибрилляции предсердий по ЭКГ описывает искусственный интеллект. '
                'Внешняя оценка модели выполнялась независимо в нескольких исследовательских группах.')
        self.assertEqual([], check_document(good.encode(), 'a.txt', 'Проверка модели ФП на ЭКГ', 'PubMed',
                                            'https://pubmed.ncbi.nlm.nih.gov/37354171/', 2023, '1.0'))


if __name__ == '__main__':
    unittest.main()
