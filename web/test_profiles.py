"""Profile boundaries with temporary data and mocked model calls; no GPU needed."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import base64
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from PIL import Image
from test_app import gui
from profiles import CURRENT, ProfileStore
from tryon import TryOnService, TryOnRequest
from wardrobe_tool import search_wardrobe

class ProfileTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.db_patch=patch.object(gui,'DB',Path(self.tmp.name)/'wardrobe.sqlite3');self.db_patch.start()
        self.root_patch=patch.object(gui,'ROOT',Path(self.tmp.name));self.root_patch.start()
        self.client=TestClient(gui.app)
        self.headers={'x-closet-key':gui.KEY}
        self.attrs=dict(category='top',type='shirt',color='blue',formality='casual',season=None,brand=None)
        self.pid=self.create('Second').json()['id']
        gui.drafts.clear()
    def tearDown(self):
        self.root_patch.stop();self.db_patch.stop();self.tmp.cleanup()
    def create(self,name):return self.client.post('/api/profiles',json={'name':name},headers=self.headers)
    def post(self,path,data,pid='default'):
        return self.client.post(path,json=data,headers=dict(self.headers,**{'x-closet-profile':pid}))
    def draft(self,pid='default',photo=False):
        body={'text':'My blue shirt'}
        if photo:
            b=io.BytesIO();Image.new('RGB',(60,80),'blue').save(b,'PNG')
            body['image']=base64.b64encode(b.getvalue()).decode()
        with patch.object(gui,'ask',return_value=(json.dumps(self.attrs),.1,'stop','2b')):
            r=self.post('/api/analyze',body,pid)
        self.assertEqual(r.status_code,200,r.text)
        return r.json()['draft_id']
    def save(self,pid='default',photo=False):
        return self.post('/api/items',{'draft_id':self.draft(pid,photo),'attributes':self.attrs},pid).json()['item_id']
    def test_profile_limit_and_non_destructive_downgrade(self):
        self.assertEqual(self.create('Third').status_code,200)
        self.assertEqual(self.create('Fourth').status_code,409)
        self.assertEqual(self.post('/api/account/plan',{'plan':'personal'}).status_code,409)
        self.assertEqual(len(self.client.get('/api/account').json()['profiles']),3)
    def test_single_profile_plan_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            store=ProfileStore(Path(tmp)/'wardrobe.sqlite3')
            store.set_plan('personal')
            from profiles import ProfileInput
            from fastapi import HTTPException
            with self.assertRaises(HTTPException) as caught:store.create(ProfileInput(name='Another'))
            self.assertEqual(caught.exception.status_code,409)
    def test_retired_free_plan_migrates_without_losing_profiles(self):
        with tempfile.TemporaryDirectory() as tmp:
            store=ProfileStore(Path(tmp)/'wardrobe.sqlite3')
            before=store.account()['profiles']
            with sqlite3.connect(store.path) as db:
                db.execute("UPDATE account SET plan='free'")
            account=store.account()
            self.assertEqual(account['plan'],'personal')
            self.assertEqual(account['profiles'],before)
            self.assertEqual(set(account['plans']),{'personal','plus','family'})
        self.assertEqual(self.post('/api/account/plan',{'plan':'free'}).status_code,422)

    def test_drafts_items_photos_and_edits_are_separate(self):
        draft=self.draft('default',photo=True)
        body={'draft_id':draft,'attributes':self.attrs}
        self.assertEqual(self.post('/api/items',body,self.pid).status_code,410)
        item=self.post('/api/items',body).json()['item_id']
        self.assertEqual(self.client.get('/api/items',params={'profile':self.pid}).json(),[])
        self.assertEqual(self.client.get('/api/items/'+item+'/image',params={'profile':self.pid}).status_code,404)
        self.assertEqual(self.client.get('/api/items/'+item+'/image').status_code,200)
        r=self.client.patch('/api/items/'+item,json={'attributes':self.attrs},headers=dict(self.headers,**{'x-closet-profile':self.pid}))
        self.assertEqual(r.status_code,404)
        other=self.save(self.pid,photo=True)
        self.assertNotEqual(item,other)
        self.assertEqual(len(self.client.get('/api/items').json()),1)
        self.assertEqual(len(self.client.get('/api/items',params={'profile':self.pid}).json()),1)
    def test_invalid_profile_never_falls_back_to_default(self):
        for pid in ['missing','../../wardrobe.sqlite3']:
            self.assertEqual(self.client.get('/api/items',params={'profile':pid}).status_code,404)
        self.assertEqual(self.client.get('/api/items?profile=default',headers={'x-closet-profile':self.pid}).status_code,400)
        self.assertEqual(self.client.post('/api/profiles',json={'name':'No key'}).status_code,403)
        self.assertEqual(self.create('  ').status_code,422)
    def test_parallel_requests_keep_their_own_wardrobe(self):
        item=self.save()
        def read(pid):return self.client.get('/api/items',params={'profile':pid}).json()
        with ThreadPoolExecutor(max_workers=4) as pool:
            rows=list(pool.map(read,['default',self.pid]*8))
        for i,result in enumerate(rows):
            self.assertEqual([r['id'] for r in result],[item] if i%2==0 else [])
    def test_chat_passes_selected_db_and_preferences(self):
        self.save()
        self.client.patch('/api/profiles/'+self.pid,json={'name':'Second','style':'Minimal','clothing':'menswear'},headers=self.headers)
        @contextmanager
        def inference(_):yield '2b'
        with patch.object(gui.runtime,'inference',inference),patch('wardrobe_chat.respond',return_value=('ignored',.1,'stop',[])) as respond,patch('wardrobe_tool.resolve_answer',return_value={'answer':'Nothing owned','outfit':None}):
            r=self.post('/api/chat',{'text':'Choose clothes','wardrobe':True},self.pid)
        self.assertEqual(r.status_code,200,r.text)
        args=respond.call_args.args
        self.assertEqual(args[3],gui.profile_store().path_for(self.pid))
        self.assertIn('Minimal',args[2])
        self.assertEqual(search_wardrobe(args[3],'shirt')['items'],[])
    def test_personalized_advice_scopes_pipeline(self):
        @contextmanager
        def inference(_):yield '2b'
        fake={'selected_items':[],'reason':'Empty wardrobe','seconds':.1,'status':'ok'}
        with patch.object(gui.runtime,'inference',inference),patch('agents.core.Pipeline') as pipeline:
            pipeline.return_value.run.return_value=fake
            r=self.post('/api/chat',{'text':'Pick clothes','pa3':True},self.pid)
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(pipeline.call_args.args[2],gui.profile_store().path_for(self.pid))
    def test_preview_source_and_saved_jobs_scoped(self):
        item=self.save(photo=True)
        service=TryOnService(Path(self.tmp.name),gui.runtime)
        job_id='a'*32
        service.jobs[job_id]={'id':job_id,'state':'done','created':1,'profile_id':'default'}
        token=CURRENT.set(gui.profile_store().get(self.pid))
        try:
            from fastapi import HTTPException
            self.assertIsNone(service.status()['latest'])
            with self.assertRaises(HTTPException):service.get(job_id)
            with self.assertRaises(HTTPException):service.source(TryOnRequest(wardrobe_id=item))
        finally:CURRENT.reset(token)
        self.assertEqual(service.get(job_id)['id'],job_id)

if __name__=='__main__':unittest.main()
