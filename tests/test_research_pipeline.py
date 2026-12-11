import unittest
from datetime import date
from research_pipeline import collect_candidates

class PipelineTests(unittest.TestCase):
    def test_parallel_sources_and_deduplication(self):
        def pubmed(topics,**kwargs):
            return [{"source":"pubmed","identifier":"pubmed:42","title":"Study","abstract":"Abstract","pmid":"42","doi":"10/example"}]
        def europe(topics,**kwargs):
            return [{"source":"europepmc","identifier":"europepmc:MED:42","title":"Study","abstract":"Abstract","pmid":"42"}]
        result=collect_candidates("topic",date_from=date(2026,1,1),date_to=date(2026,12,31),readers={"pubmed":pubmed,"europepmc":europe})
        self.assertEqual(1,len(result['items']))
        self.assertEqual(['europepmc','pubmed'],result['items'][0]['found_in'])
    def test_source_boundary(self):
        with self.assertRaises(ValueError):
            collect_candidates('topic',date_from=date(2026,1,1),date_to=date(2026,12,31),readers={'arxiv':lambda **kw:[]})
if __name__=='__main__':unittest.main()
