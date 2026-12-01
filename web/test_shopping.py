"""Shopping boundary tests; provider fixtures are not real shopping evidence."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch, MagicMock
import shopping_tool as shop
from shopping_chat import respond

class ShoppingTests(unittest.TestCase):
    def row(self,**kwargs):
        return {'title':'Example jacket','source':'Example store','price':'$45.00','extracted_price':45,
                'product_link':'https://example.com/jacket','thumbnail':'https://example.com/jacket.jpg',**kwargs}

    def test_budget_uses_known_full_usd_prices_only(self):
        rows=[self.row(),self.row(price='$80.00',extracted_price=80,product_link='https://example.com/expensive'),
              self.row(price='€20',extracted_price=20,product_link='https://example.com/euro'),
              self.row(price='$10/mo',extracted_price=10,installment={},product_link='https://example.com/installment'),
              self.row(price='$10–$100',extracted_price=10,product_link='https://example.com/range'),
              self.row(price='$45.00',extracted_price=5,product_link='https://example.com/mismatch'),
              self.row(price='$NaN',extracted_price=float('nan'),product_link='https://example.com/nan')]
        products=shop.normalize(rows,60)
        self.assertEqual(len(products),1);self.assertEqual(products[0]['price_usd'],45)
        self.assertIsNone(shop.normalize([rows[2]],None)[0]['price_usd'])

    def test_unsafe_urls_duplicates_and_cap(self):
        for value in ['javascript:alert(1)','http://example.com','https://127.0.0.1/a','https://127.1/a','https://2130706433/a','https://localhost/a','https://example.local/a','https://a:b@example.com','https://example.com:8000/a','https://serpapi.com/search?api_key=secret']:
            self.assertIsNone(shop.safe_url(value),value)
        self.assertEqual(len(shop.normalize([self.row(),self.row()],None)),1)
        rows=[self.row(product_link='https://example.com/'+str(i)) for i in range(20)]
        self.assertEqual(len(shop.normalize(rows,None)),6)

    def test_no_key_returns_links_not_products_and_logs(self):
        with TemporaryDirectory() as tmp,patch.object(shop,'api_key',return_value=''),patch.object(shop,'fetch_results') as fetch:
            r=shop.execute_search('{"query":"men white sneakers","max_price_usd":60}',Path(tmp))
            self.assertEqual(r['result']['status'],'links_only');self.assertEqual(r['result']['products'],[])
            self.assertIn('no products',r['result']['message']);fetch.assert_not_called()
            self.assertIn('_udhi=60',r['result']['links'][1]['url'])
            self.assertEqual(json.loads((Path(tmp)/'logs/shopping-tools.jsonl').read_text())['name'],'search_shopping')

    def test_invalid_args_never_make_request(self):
        with TemporaryDirectory() as tmp,patch.object(shop,'fetch_results') as fetch:
            for args in ['bad json','{"query":"x"}','{"query":"shirt","max_price_usd":-1}','{"query":"shirt","url":"https://evil.com"}']:
                self.assertEqual(shop.execute_search(args,Path(tmp))['result']['status'],'error')
            fetch.assert_not_called()

    def test_provider_failure_does_not_leak_key(self):
        with TemporaryDirectory() as tmp,patch.object(shop,'api_key',return_value='secret'),patch.object(shop,'fetch_results',side_effect=ValueError('https://provider?api_key=secret')):
            r=shop.execute_search('{"query":"shirt"}',Path(tmp))
            self.assertEqual(r['result']['status'],'error')
            self.assertNotIn('secret',json.dumps(r)+(Path(tmp)/'logs/shopping-tools.jsonl').read_text())

    def test_real_provider_adapter_result_is_normalized(self):
        with TemporaryDirectory() as tmp,patch.object(shop,'api_key',return_value='test'),patch.object(shop,'fetch_results',return_value=[self.row()]):
            r=shop.execute_search('{"query":"jacket","max_price_usd":60}',Path(tmp))['result']
            self.assertEqual(r['status'],'ok');self.assertEqual(r['products'][0]['title'],'Example jacket')

    def test_native_call_and_deterministic_output(self):
        client=MagicMock();call=NS(id='c1',function=NS(name='search_shopping',arguments='{"query":"white sneakers"}'))
        client.chat.completions.create.return_value=NS(choices=[NS(message=NS(tool_calls=[call]),finish_reason='tool_calls')])
        trace={'name':'search_shopping','result':{'status':'ok','query':'white sneakers','products':[self.row()],'max_price_usd':60}}
        with patch('shopping_chat.execute_search',return_value=trace) as execute:
            answer,_,_,traces=respond(client,'local','Find sneakers',Path('none'),Path('/tmp'))
        self.assertIn('Found 1 shopping',answer);self.assertEqual(traces,[trace]);execute.assert_called_once()
        self.assertEqual(client.chat.completions.create.call_count,1)

    def test_multiple_or_unknown_calls_never_execute(self):
        for calls in ([NS(function=NS(name='shell'))],[NS(),NS()]):
            client=MagicMock();client.chat.completions.create.return_value=NS(choices=[NS(message=NS(tool_calls=calls),finish_reason='tool_calls')])
            with patch('shopping_chat.execute_search') as execute:
                with self.assertRaises(ValueError):respond(client,'local','Find clothes',Path('none'),Path('/tmp'))
                execute.assert_not_called()

if __name__=='__main__':unittest.main()
