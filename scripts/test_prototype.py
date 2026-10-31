"""Boundary checks for the read-only RAG prototype; inference is mocked here."""
import importlib.util
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock

spec = importlib.util.spec_from_file_location('prototype', Path(__file__).with_name('prototype.py'))
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)


class PrototypeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.db = self.root / 'library.sqlite3'
        self.log = self.root / 'trace.jsonl'
        with sqlite3.connect(self.db) as db:
            db.execute('CREATE TABLE products(id INTEGER PRIMARY KEY,title TEXT,article_type TEXT,color TEXT,gender TEXT)')
            db.executemany('INSERT INTO products VALUES (?,?,?,?,?)', [(1,'Men black polo','Tshirts','Black','Men'), (2,'Women black polo','Tshirts','Black','Women'), (3,'Boys black polo','Tshirts','Black','Men')])
        self.model = Mock(return_value=(json.dumps(dict(product_id=1, reason='Black polo for men.')), 'stop', {'total_tokens':100}))

    def tearDown(self):
        self.tmp.cleanup()

    def events(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def test_grounded_success_logs_stages_and_leaves_database_unchanged(self):
        before = self.db.read_bytes()
        result = p.run('polo',self.db,self.log,color='Black',generate=self.model)
        self.assertEqual(result['product']['id'],1)
        self.assertEqual(result['retrieved_ids'],[1])
        self.assertEqual(self.db.read_bytes(),before)
        self.assertIn('Men black polo',self.model.call_args.args[0][1]['content'])
        events=self.events()
        self.assertEqual(events[0]['input_chars'],4)
        self.assertEqual(events[-1]['stages'],['validation','retrieval','representation','inference','postprocessing','output'])
        self.assertEqual(events[-1]['output'],result)
        self.assertTrue(all('latency_ms' in e for e in events if e['event']=='stage'))

    def test_empty_query_rejected_and_logged_before_retrieval_or_model(self):
        with self.assertRaises(p.PipelineError): p.run('   ',self.db,self.log,generate=self.model)
        self.model.assert_not_called()
        self.assertEqual(self.events()[-1]['stages'],['validation'])
        self.assertEqual(self.events()[-1]['output']['status'],'error')

    def test_no_results_skips_model_and_does_not_create_a_database(self):
        result=p.run('unobtainium',self.db,self.log,generate=self.model)
        self.assertEqual(result['status'],'not_found')
        self.model.assert_not_called()
        missing=self.root/'missing.sqlite3'
        with self.assertRaises(p.PipelineError):p.run('polo',missing,self.log,generate=self.model)
        self.assertFalse(missing.exists())

    def test_literal_wildcards_do_not_expand_search(self):
        result=p.run('%',self.db,self.log,generate=self.model)
        self.assertEqual(result['status'],'not_found')
        self.model.assert_not_called()

    def test_malformed_or_ungrounded_output_is_rejected(self):
        records=[dict(id=1)]
        cases=[('{}','stop'),('{','stop'),('{"product_id":999,"reason":"made up"}','stop'),('{"product_id":true,"reason":"wrong type"}','stop'),('{"product_id":1,"reason":""}','stop'),('{"product_id":1,"reason":"ok"}','length')]
        for raw,finish in cases:
            with self.subTest(raw=raw,finish=finish),self.assertRaises(p.PipelineError):p.postprocess(raw,finish,records)

    def test_invalid_source_fields_do_not_reach_model(self):
        with sqlite3.connect(self.db) as db:db.execute('UPDATE products SET color=NULL WHERE id=1')
        with self.assertRaises(p.PipelineError):p.run('polo',self.db,self.log,generate=self.model)
        self.model.assert_not_called()
        self.assertEqual(self.events()[-1]['output']['stage'],'retrieval')

if __name__=='__main__':unittest.main()
