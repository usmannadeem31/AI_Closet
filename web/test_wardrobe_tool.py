import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import MagicMock,patch
from types import SimpleNamespace as NS
from wardrobe_tool import search_wardrobe,resolve_answer,execute_search
from wardrobe_chat import respond

class WardrobeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/'wardrobe.sqlite3'
        with sqlite3.connect(self.path) as db:
            for table in ['wardrobe_items','library_wardrobe_items']:
                db.execute(f'CREATE TABLE {table}(item_id TEXT,attributes_json TEXT,image_bytes BLOB,user_reviewed INT)')
            for i,slot,kind,color in [('shirt','top','shirt','white'),('pants','bottom','jeans','blue'),('shoes','footwear','sneakers','white'),('coat','outerwear','jacket','black')]:
                db.execute('INSERT INTO wardrobe_items VALUES(?,?,?,?)',(i,json.dumps(dict(category=slot,type=kind,color=color)),b'photo',1))
            db.execute('INSERT INTO library_wardrobe_items VALUES(?,?,?,?)',('imported',json.dumps(dict(category='top',type='polo',color='red')),b'pic',0))
    def tearDown(self):self.tmp.cleanup()
    def trace(self):return dict(name='search_wardrobe',result=search_wardrobe(self.path,'white shirt blue jeans sneakers'))

    def test_search_reads_saved_rows_and_preserves_database(self):
        before=self.path.read_bytes();r=search_wardrobe(self.path,'white shirt blue jeans')
        self.assertEqual(r['total'],5);self.assertEqual(self.path.read_bytes(),before)
        imported=next(i for i in r['items'] if i['id']=='imported')
        self.assertEqual(imported['origin'],'library');self.assertFalse(imported['reviewed'])
        self.assertEqual(imported['image_url'],'/api/items/imported/image')
        self.assertEqual(len({i['ref'] for i in r['items']}),len(r['items']))

    def test_selection_resolves_real_ids_and_layer_into_picture(self):
        trace=self.trace();refs={i['id']:i['ref'] for i in trace['result']['items']}
        raw=json.dumps(dict(answer='Wear these layers.',selection=dict(top=refs['shirt'],bottom=refs['pants'],shoes=refs['shoes'],layer=refs['coat'])))
        result=resolve_answer(raw,'stop',[trace])
        self.assertEqual(result['outfit'],dict(top='white shirt with black jacket',bottom='blue jeans',shoes='white sneakers'))
        self.assertEqual([i['id'] for i in result['selected_items']],['shirt','pants','shoes','coat'])

    def test_unknown_ref_wrong_slot_and_truncation_are_rejected(self):
        trace=self.trace();shoe=next(i['ref'] for i in trace['result']['items'] if i['slot']=='shoes')
        for ref in ['W999',shoe]:
            with self.assertRaises(ValueError):resolve_answer(json.dumps(dict(answer='Test',selection=dict(top=ref,bottom=None,shoes=None))),'stop',[trace])
        with self.assertRaises(ValueError):resolve_answer('{}','length',[trace])

    def test_empty_wardrobe_and_missing_slots_do_not_fabricate_picture(self):
        absent=Path(self.tmp.name)/'absent.db';r=search_wardrobe(absent)
        self.assertEqual(r['items'],[]);self.assertFalse(absent.exists())
        result=resolve_answer(json.dumps(dict(answer='Add some clothes first.',selection=dict(top=None,bottom=None,shoes=None))),'stop',[dict(name='search_wardrobe',result=r)])
        self.assertIsNone(result['outfit']);self.assertEqual(result['selected_items'],[])
        self.assertEqual(result['missing_slots'],['top','bottom','shoes'])

    def test_invalid_search_and_sql_text_cannot_mutate_database(self):
        self.assertEqual(execute_search('{"sql":"drop table wardrobe_items"}',self.path)['result']['status'],'error')
        before=self.path.read_bytes();search_wardrobe(self.path,"'; DROP TABLE wardrobe_items; --")
        self.assertEqual(self.path.read_bytes(),before)

    def test_native_search_call_feeds_verified_shortlist_to_final_turn(self):
        client=MagicMock();call=NS(id='wardrobe1',function=NS(name='search_wardrobe',arguments='{"query":"white shirt jeans"}'))
        client.chat.completions.create.side_effect=[NS(choices=[NS(message=NS(tool_calls=[call]),finish_reason='tool_calls')]),NS(choices=[NS(message=NS(content='{"answer":"Hi","selection":null}'),finish_reason='stop')])]
        raw,_,_,traces=respond(client,'local','Use my wardrobe',self.path,Path(self.tmp.name),weather=False)
        self.assertEqual(len(traces),1);self.assertEqual(traces[0]['name'],'search_wardrobe')
        first,last=client.chat.completions.create.call_args_list
        self.assertEqual(first.kwargs['tool_choice']['function']['name'],'search_wardrobe')
        self.assertEqual(last.kwargs['tool_choice'],'none')
        payload=json.loads(last.kwargs['messages'][-1]['content'])
        self.assertTrue(payload['items']);self.assertNotIn('image_bytes',payload['items'][0])

    def test_today_context_uses_current_weather_and_future_uses_forecast(self):
        for when in ['today','tomorrow']:
            client=MagicMock()
            wc=NS(id='weather1',function=NS(name='get_weather',arguments='{}'))
            sc=NS(id='search1',function=NS(name='search_wardrobe',arguments='{"query":"jacket jeans"}'))
            client.chat.completions.create.side_effect=[NS(choices=[NS(message=NS(tool_calls=[wc]),finish_reason='tool_calls')]),NS(choices=[NS(message=NS(tool_calls=[sc]),finish_reason='tool_calls')]),NS(choices=[NS(message=NS(content='{"answer":"Hi","selection":null}'),finish_reason='stop')])]
            weather={'name':'get_weather','result':{'status':'ok','when':when,'current':{'feels_like_c':12},'forecast':{'high_c':30,'rain_chance_percent':0}}}
            with patch('wardrobe_chat.execute_weather_call',return_value=weather):
                respond(client,'local','Beach in Bay Area',self.path,Path(self.tmp.name),weather=True)
            messages=client.chat.completions.create.call_args_list[-1].kwargs['messages']
            result=json.loads(next(m['content'] for m in messages if m.get('tool_call_id')=='weather1'))
            self.assertEqual('current' in result,when=='today')
            self.assertEqual('forecast' in result,when=='tomorrow')

    def test_cool_weather_adds_saved_layer_unless_user_declines(self):
        trace=self.trace();refs={i['id']:i['ref'] for i in trace['result']['items']}
        raw=json.dumps(dict(answer='No layer needed.',selection=dict(top=refs['shirt'],bottom=refs['pants'],shoes=refs['shoes'],layer=None)))
        weather=dict(name='get_weather',result=dict(status='ok',when='today',current=dict(feels_like_c=12,wind_kmh=10)))
        result=resolve_answer(raw,'stop',[weather,trace],'Beach outfit')
        self.assertIn('black jacket',result['outfit']['top'])
        self.assertIn('Weather check:',result['answer'])
        self.assertNotIn('No layer needed',result['answer'])
        declined=resolve_answer(raw,'stop',[weather,trace],'Beach outfit without a jacket')
        self.assertEqual(declined['outfit']['top'],'white shirt')

    def test_generation_schema_restricts_each_slot_and_allows_missing_items(self):
        from wardrobe_tool import answer_schema
        schema=answer_schema(self.trace()['result']['items'])
        slots=schema['$defs']['Selection']
        self.assertEqual(set(slots['required']),{'top','bottom','shoes','layer'})
        for slot,prop in slots['properties'].items():
            self.assertIn(None,prop['enum'])
            self.assertNotIn('W999',prop['enum'])
            for ref in prop['enum']:
                if ref is not None:
                    self.assertTrue(any(i['ref']==ref and i['slot']==slot for i in self.trace()['result']['items']))
        self.assertEqual(answer_schema([])['$defs']['Selection']['properties']['top']['enum'],[None])

    def test_invalid_answers_get_one_repair_without_repeating_tools(self):
        trace=self.trace();shoe=next(i['ref'] for i in trace['result']['items'] if i['slot']=='shoes')
        bads=[('not JSON','stop'),('{}','stop'),
              (json.dumps(dict(answer='x'*1601,selection=None)),'stop'),
              (json.dumps(dict(answer='Bad ref',selection=dict(top='W999',bottom=None,shoes=None))),'stop'),
              (json.dumps(dict(answer='Wrong slot',selection=dict(top=shoe,bottom=None,shoes=None))),'stop'),
              ('{"answer":','length')]
        for raw,finish in bads:
            with self.subTest(raw=raw[:30]):
                client=MagicMock();call=NS(id='s',function=NS(name='search_wardrobe',arguments='{"query":"white shirt blue jeans sneakers"}'))
                valid='{"answer":"No suitable formal outfit was selected.","selection":{"top":null,"bottom":null,"shoes":null,"layer":null}}'
                client.chat.completions.create.side_effect=[
                    NS(choices=[NS(message=NS(tool_calls=[call]),finish_reason='tool_calls')]),
                    NS(choices=[NS(message=NS(content=raw),finish_reason=finish)]),
                    NS(choices=[NS(message=NS(content=valid),finish_reason='stop')])]
                result,_,_,traces=respond(client,'local','Interview',self.path,Path(self.tmp.name),weather=False)
                self.assertEqual(result,valid);self.assertEqual(len(traces),1)
                self.assertEqual(client.chat.completions.create.call_count,3)
                self.assertEqual(client.chat.completions.create.call_args.kwargs['response_format']['type'],'json_schema')

    def test_repeated_invalid_output_stops_after_one_retry_and_logs_diagnostics(self):
        client=MagicMock();call=NS(id='s',function=NS(name='search_wardrobe',arguments='{}'))
        bad=NS(choices=[NS(message=NS(content='{}'),finish_reason='stop')])
        client.chat.completions.create.side_effect=[NS(choices=[NS(message=NS(tool_calls=[call]),finish_reason='tool_calls')]),bad,bad]
        with self.assertRaisesRegex(ValueError,'after one automatic retry'):
            respond(client,'local','Private prompt',self.path,Path(self.tmp.name),weather=False)
        self.assertEqual(client.chat.completions.create.call_count,3)
        log=(Path(self.tmp.name)/'wardrobe-answers.jsonl').read_text()
        entries=[json.loads(line) for line in log.splitlines()]
        self.assertEqual([e['status'] for e in entries],['invalid','invalid'])
        self.assertTrue(entries[0]['validation_errors']);self.assertNotIn('Private prompt',log)
