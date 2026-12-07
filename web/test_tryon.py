"""Try-on boundary/lifecycle tests; real GPU results are verified separately."""
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from unittest.mock import patch
from fastapi import HTTPException
from PIL import Image
from model_runtime import ModelRuntime
from tryon import TryOnService, TryOnRequest, normalized_image


class TryOnTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.runtime=ModelRuntime(self.root)
        self.service=TryOnService(self.root,self.runtime)
        self.data=io.BytesIO();Image.new('RGB',(100,100),'blue').save(self.data,'PNG')
        (self.root/'data/images').mkdir(parents=True)
        (self.root/'data/images/sample-white-tshirt.jpg').write_bytes(self.data.getvalue())

    def tearDown(self):
        self.service.shutdown();self.temp.cleanup()

    def test_invalid_image_and_ambiguous_source_do_not_reserve_gpu(self):
        for raw in (b'not an image',b'',b'x'*8_000_001):
            with self.assertRaises(HTTPException): normalized_image(raw)
        with patch.object(self.runtime,'reserve_image_job') as reserve:
            for request in [TryOnRequest(),TryOnRequest(sample=True,image='bad'),TryOnRequest(image='bad')]:
                with self.assertRaises(HTTPException):self.service.submit(request)
            reserve.assert_not_called()

    def test_library_gender_and_type_checks_and_read_only_source(self):
        path=self.root/'data/fashion.sqlite3'
        with sqlite3.connect(path) as db:
            db.execute('CREATE TABLE products(id INTEGER,title TEXT,article_type TEXT,gender TEXT,image_bytes BLOB)')
            db.executemany('INSERT INTO products VALUES (?,?,?,?,?)',[
                (1,'Men polo','Tshirts','Men',self.data.getvalue()),
                (2,'Women shirt','Shirts','Women',self.data.getvalue()),
                (3,'Men shoes','Casual Shoes','Men',self.data.getvalue())])
        before=path.read_bytes()
        _,title,size=self.service.source(TryOnRequest(library_id=1))
        self.assertEqual((title,size),('Men polo',(100,100)))
        for value in (2,3,999):
            with self.assertRaises(HTTPException):self.service.source(TryOnRequest(library_id=value))
        self.assertEqual(before,path.read_bytes())

    def test_external_server_never_stopped_and_gate_recovers(self):
        with patch('model_runtime.served',return_value={'root':'external'}),patch.object(self.runtime,'_stop') as stop:
            with self.assertRaises(HTTPException):self.runtime.reserve_image_job()
            stop.assert_not_called()
            self.assertFalse(self.runtime.gate.locked())
        with patch('model_runtime.served',return_value=None):
            self.runtime.reserve_image_job()
            self.assertTrue(self.runtime.image_active)
            self.assertEqual(self.runtime.status()['state'],'preview')
            for action in [lambda:self.runtime.launch('2b'),self.runtime.stop]:
                with self.assertRaises(HTTPException):action()
            with self.assertRaises(HTTPException),self.runtime.inference():pass
            self.runtime.release_image_job()
            self.assertFalse(self.runtime.gate.locked())

    def test_failed_worker_releases_gpu_and_reports_failure(self):
        with patch.object(self.service,'installed',return_value=True),patch('model_runtime.served',return_value=None),patch('tryon.subprocess.Popen',side_effect=OSError('test launch failure')):
            job=self.service.submit(TryOnRequest(sample=True))
            self.service.thread.join(timeout=5)
        result=self.service.get(job['id'])
        self.assertEqual(result['state'],'failed')
        self.assertIn('test launch failure',result['error'])
        self.assertFalse(self.runtime.gate.locked())
        self.assertIsNone(self.service.current)

    def test_concurrent_submit_is_rejected_and_done_result_is_cached(self):
        entered=threading.Event();release=threading.Event()
        def worker(job):
            entered.set();release.wait(3)
            directory=self.service.directory/job['id']
            Image.new('RGB',(384,512),'white').save(directory/'result.png')
            self.service._update(job,state='done',image_url='/api/tryon/jobs/'+job['id']+'/image')
            with self.service.lock:
                self.service.current=None
                self.runtime.release_image_job()
        with patch.object(self.service,'installed',return_value=True),patch('model_runtime.served',return_value=None),patch.object(self.service,'_work',side_effect=worker):
            first=self.service.submit(TryOnRequest(sample=True));self.assertTrue(entered.wait(1))
            with self.assertRaises(HTTPException):self.service.submit(TryOnRequest(sample=True))
            release.set();self.service.thread.join(3)
            again=self.service.submit(TryOnRequest(sample=True))
            self.assertEqual(first['id'],again['id']);self.assertTrue(again['cached'])
        with self.assertRaises(HTTPException):self.service.get('../garment')

    def test_outfit_job_uses_text_worker_and_releases_gpu_on_failure(self):
        self.service.cache=self.root/'cache'
        weights=self.service.cache/'inpainting-base/text_encoder/model.safetensors'
        weights.parent.mkdir(parents=True);weights.touch()
        outfit={'top':'white shirt','bottom':'blue jeans','shoes':'white sneakers'}
        with patch.object(self.service,'installed',return_value=True),patch('model_runtime.served',return_value=None),patch('tryon.subprocess.Popen',side_effect=OSError('intentional worker failure')) as process:
            job=self.service.submit_outfit(outfit)
            self.service.thread.join(5)
        saved=self.service.get(job['id'])
        self.assertEqual(saved['kind'],'outfit')
        self.assertEqual(saved['outfit'],outfit)
        self.assertEqual(saved['state'],'failed')
        self.assertTrue(process.call_args.args[0][1].endswith('outfit_worker.py'))
        self.assertFalse((self.service.directory/job['id']/'garment.jpg').exists())
        self.assertFalse(self.runtime.gate.locked())
        with patch.object(self.runtime,'reserve_image_job') as reserve:
            with self.assertRaises(ValueError):self.service.submit_outfit({'top':'shirt'})
            reserve.assert_not_called()

    def test_restart_marks_unfinished_job_failed(self):
        job_id='a'*32
        directory=self.root/'data/tryon'/job_id;directory.mkdir(parents=True)
        (directory/'job.json').write_text(json.dumps(dict(id=job_id,state='generating',created=1)))
        restarted=TryOnService(self.root,self.runtime)
        self.assertEqual(restarted.get(job_id)['state'],'failed')
        self.assertIsNone(restarted.current)

    def test_bottom_source_rejects_top_and_validates_before_gpu_reservation(self):
        from tryon import GarmentSource
        path=self.root/'data/fashion.sqlite3'
        with sqlite3.connect(path) as db:
            db.execute('CREATE TABLE products(id INTEGER,title TEXT,article_type TEXT,gender TEXT,image_bytes BLOB)')
            db.executemany('INSERT INTO products VALUES (?,?,?,?,?)',[
                (1,'Blue shirt','Tshirts','Men',self.data.getvalue()),
                (2,'Black trousers','Trousers','Men',self.data.getvalue())])
        before=path.read_bytes()
        _,title,_=self.service.source(GarmentSource(library_id=2),'bottom')
        self.assertEqual(title,'Black trousers');self.assertEqual(before,path.read_bytes())
        with patch.object(self.runtime,'reserve_image_job') as reserve:
            for bottom in [GarmentSource(library_id=1),GarmentSource(sample=True),GarmentSource(image='bad')]:
                with self.assertRaises(HTTPException):self.service.submit(TryOnRequest(sample=True,bottom=bottom))
            reserve.assert_not_called()

    def test_both_garments_saved_and_cache_changes_when_bottoms_change(self):
        import base64
        from tryon import GarmentSource
        def source(color):
            buf=io.BytesIO();Image.new('RGB',(100,100),color).save(buf,'PNG')
            return GarmentSource(image=base64.b64encode(buf.getvalue()).decode())
        def worker(job):
            directory=self.service.directory/job['id']
            Image.new('RGB',(768,1024),'white').save(directory/'result.png')
            self.service._update(job,state='done')
            with self.service.lock:
                self.service.current=None;self.runtime.release_image_job()
        with patch.object(self.service,'installed',return_value=True),patch('model_runtime.served',return_value=None),patch.object(self.service,'_work',side_effect=worker):
            one=self.service.submit(TryOnRequest(sample=True,bottom=source('black')));self.service.thread.join(3)
            two=self.service.submit(TryOnRequest(sample=True,bottom=source('blue')));self.service.thread.join(3)
            cached=self.service.submit(TryOnRequest(sample=True,bottom=source('black')))
        self.assertNotEqual(one['digest'],two['digest']);self.assertEqual(one['id'],cached['id'])
        self.assertTrue(cached['cached']);self.assertEqual(one['output_size'],[768,1024])
        directory=self.service.directory/one['id']
        self.assertTrue((directory/'garment.jpg').exists());self.assertTrue((directory/'bottom.jpg').exists())

if __name__=='__main__':unittest.main()
