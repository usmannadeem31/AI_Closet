"""Weather contracts and native function-call flow, without network/GPU."""
from datetime import datetime,timedelta,timezone
import copy
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch,MagicMock
import weather_tool as weather
from weather_chat import respond

class WeatherTests(unittest.TestCase):
    def setUp(self):
        now=datetime.now(timezone.utc)
        self.places={'results':[{'name':'San Francisco','admin1':'California','country':'United States','latitude':37.77,'longitude':-122.42}]}
        self.data={'utc_offset_seconds':0,'timezone':'UTC','current_units':{'temperature_2m':'°C','apparent_temperature':'°C','wind_speed_10m':'km/h','precipitation':'mm'},
            'current':{'time':now.isoformat(),'temperature_2m':12.,'apparent_temperature':9.,'precipitation':.1,'weather_code':3,'wind_speed_10m':22.},
            'daily_units':{**dict.fromkeys(['temperature_2m_min','temperature_2m_max','apparent_temperature_min','apparent_temperature_max'],'°C'),'wind_speed_10m_max':'km/h','precipitation_probability_max':'%'},
            'daily':{'time':[now.date().isoformat(),(now+timedelta(days=1)).date().isoformat()], 'temperature_2m_min':[8.,10.],'temperature_2m_max':[14.,16.],
                'apparent_temperature_min':[5.,8.],'apparent_temperature_max':[11.,13.],'precipitation_probability_max':[70,30],'wind_speed_10m_max':[25.,20.],'weather_code':[3,2]}}

    def test_bay_area_assumption_and_tomorrow_are_explicit(self):
        with patch.object(weather,'request_json',side_effect=[self.places,self.data]) as request:
            r=weather.get_weather('Bay Area','tomorrow')
        self.assertIn('San+Francisco',request.call_args_list[0].args[0])
        self.assertIn('countryCode=US',request.call_args_list[0].args[0])
        self.assertEqual(r['forecast']['date'],self.data['daily']['time'][1])
        self.assertEqual(r['forecast']['high_c'],16.)
        self.assertIn('broad region',r['assumption'])
        self.assertEqual(r['current']['feels_like_c'],9.)

    def test_bad_units_null_measurements_and_stale_weather_rejected(self):
        for change in ('units','missing','stale'):
            data=copy.deepcopy(self.data)
            if change=='units':data['current_units']['temperature_2m']='°F'
            if change=='missing':data['current']['temperature_2m']=None
            if change=='stale':data['current']['time']='2020-01-01T00:00'
            with patch.object(weather,'request_json',side_effect=[self.places,data]):
                with self.assertRaises(weather.WeatherError):weather.get_weather('San Francisco')

    def test_unavailable_date_and_missing_location_do_not_invent_weather(self):
        with patch.object(weather,'request_json',return_value={'results':[]}):
            with self.assertRaises(weather.WeatherError):weather.get_weather('unknown')
        with patch.object(weather,'request_json',side_effect=[self.places,self.data]):
            with self.assertRaises(weather.WeatherError):weather.get_weather('San Francisco','2035-01-01')

    def test_invalid_or_unknown_calls_never_access_network(self):
        with patch.object(weather,'request_json') as request:
            for name,args in [('get_weather','bad json'),('shell','{}'),('get_weather','{"location":"SF","url":"https://example.com"}')]:
                self.assertEqual(weather.execute_weather_call(name,args)['result']['status'],'error')
            request.assert_not_called()

    def test_tool_failure_is_logged_as_failure(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(weather,'get_weather',side_effect=weather.WeatherError('Network unavailable')):
            path=Path(tmp)/'tools.jsonl'
            trace=weather.execute_weather_call('get_weather','{"location":"San Francisco","when":"today"}',path)
            self.assertEqual(trace['result']['status'],'error')
            saved=json.loads(path.read_text())
            self.assertEqual(saved['result']['error'],'Network unavailable')
            self.assertEqual(saved['arguments']['location'],'San Francisco')

    def test_native_tool_result_is_returned_to_model_before_answer(self):
        client=MagicMock()
        call=NS(id='call_1',function=NS(name='get_weather',arguments='{"location":"Bay Area","when":"today"}'))
        client.chat.completions.create.side_effect=[NS(choices=[NS(message=NS(content=None,tool_calls=[call]),finish_reason='tool_calls')]),NS(choices=[NS(message=NS(content='Wear layers.',tool_calls=[]),finish_reason='stop')])]
        trace={'name':'get_weather','arguments':{'location':'Bay Area'},'result':{'status':'ok','current':{'temperature_c':12}},'seconds':.2}
        with patch('weather_chat.execute_weather_call',return_value=trace):
            answer,_,_,traces=respond(client,'local','Beach in Bay Area','Be helpful',None)
        self.assertEqual(answer,'Wear layers.')
        self.assertEqual(traces,[trace])
        first,second=client.chat.completions.create.call_args_list
        self.assertEqual(first.kwargs['tool_choice']['function']['name'],'get_weather')
        self.assertEqual(second.kwargs['tool_choice'],'none')
        last=second.kwargs['messages'][-1]
        self.assertEqual(last['role'],'tool')
        self.assertEqual(last['tool_call_id'],'call_1')
        self.assertEqual(json.loads(last['content'])['current']['temperature_c'],12)

    def test_ordinary_answer_does_not_execute_weather(self):
        client=MagicMock()
        call=NS(id='none',function=NS(name='get_weather',arguments='{"location":null,"when":"today"}'))
        client.chat.completions.create.side_effect=[
            NS(choices=[NS(message=NS(content=None,tool_calls=[call]),finish_reason='tool_calls')]),
            NS(choices=[NS(message=NS(content='Hello',tool_calls=[]),finish_reason='stop')])]
        with patch('weather_chat.execute_weather_call') as execute:
            result=respond(client,'local','Hello','Be helpful',None)
        self.assertEqual(result[0],'Hello');self.assertEqual(result[3],[])
        execute.assert_not_called()

    def test_interview_destination_triggers_lookup_without_word_weather(self):
        from weather_chat import weather_turn
        client=MagicMock()
        call=NS(id='chicago',function=NS(name='get_weather',arguments='{"location":"Chicago","when":"tomorrow"}'))
        client.chat.completions.create.return_value=NS(choices=[NS(message=NS(tool_calls=[call]),finish_reason='tool_calls')])
        prompt='A law firm interview in Chicago tomorrow at 9 AM. Pick an outfit.'
        with patch('weather_tool.get_weather',return_value={'status':'ok'}) as get:
            _,trace=weather_turn(client,'local',prompt,None)
        get.assert_called_once_with(location='Chicago',when='tomorrow')
        self.assertEqual(trace['result']['status'],'ok')
        self.assertEqual(client.chat.completions.create.call_args.kwargs['tool_choice']['function']['name'],'get_weather')

    def test_unmentioned_and_partial_locations_never_reach_provider(self):
        for location,prompt in [('Chicago','Pick an interview outfit'),('York','A walk in Yorkshire'),('San Francisco','Beach in Bay Area')]:
            with self.subTest(location=location),patch.object(weather,'get_weather') as get:
                trace=weather.execute_weather_call('get_weather',json.dumps({'location':location,'when':'today'}),request_text=prompt)
                self.assertEqual(trace['result']['status'],'error');get.assert_not_called()
        with patch.object(weather,'get_weather',return_value={'status':'ok'}) as get:
            trace=weather.execute_weather_call('get_weather','{"location":"San Francisco","when":"tomorrow"}',request_text='Wedding in SAN   FRANCISCO tomorrow.')
            self.assertEqual(trace['result']['status'],'ok');get.assert_called_once()

    def test_explicit_null_location_does_not_lookup_or_claim_weather(self):
        from weather_chat import weather_turn
        client=MagicMock()
        call=NS(id='none',function=NS(name='get_weather',arguments='{"location":null,"when":"today"}'))
        client.chat.completions.create.return_value=NS(choices=[NS(message=NS(tool_calls=[call]),finish_reason='tool_calls')])
        with patch('weather_chat.execute_weather_call') as execute:
            self.assertEqual(weather_turn(client,'local','What should I wear?',None),(None,None))
            execute.assert_not_called()

    def test_silent_skip_is_an_explicit_routing_failure(self):
        from weather_chat import weather_turn
        client=MagicMock()
        client.chat.completions.create.return_value=NS(choices=[NS(message=NS(tool_calls=[]),finish_reason='stop')])
        with self.assertRaisesRegex(ValueError,'destination could not be read'):
            weather_turn(client,'local','Chicago tomorrow',None)

if __name__=='__main__':unittest.main()
