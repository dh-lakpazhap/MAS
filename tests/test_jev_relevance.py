import unittest
from jev_relevance import score_article


class JevRelevanceTests(unittest.TestCase):
    def test_choice_api_contract_and_model_version(self):
        captured = {}
        def fake_api(payload, key):
            captured.update(payload)
            self.assertEqual('demo-key', key)
            return {'model': 'jev-1.14.0', 'answers': {
                'topic': {'type': 'choice', 'choice': 'relevant',
                          'probabilities': {'relevant': 0.9, 'unrelated': 0.05, 'unclear': 0.05},
                          'confidence': 0.8}}}
        result = score_article({'title':'AI for ECG AF', 'abstract':'Research abstract'},
                               api_key='demo-key', model='jev-1.14.0', transport=fake_api)
        self.assertEqual('choice', captured['questions']['topic']['type'])
        self.assertEqual('jev-1.14.0', result['model'])
        self.assertEqual(0.9, result['probabilities']['relevant'])

    def test_no_key_no_request(self):
        with self.assertRaises(ValueError):
            score_article({'title':'T', 'abstract':'A'}, api_key='', transport=lambda *_: self.fail())


if __name__ == '__main__':
    unittest.main()
