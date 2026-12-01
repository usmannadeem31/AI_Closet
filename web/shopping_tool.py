"""Bounded US shopping search. Provider facts stay separate from model text."""
import ipaddress
import json
import math
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode, urlsplit
import requests
from pydantic import BaseModel, ConfigDict, Field
from weather_tool import LOG_LOCK

class ShoppingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    query: str = Field(min_length=2, max_length=180)
    max_price_usd: float | None = Field(default=None, gt=0, le=10000, allow_inf_nan=False)

TOOL = {"type":"function", "function":{"name":"search_shopping", "description":"Search US clothing listings. Use a short garment query; preserve requested gender, size, color and brand. Budget is per item in USD, not an outfit total. Do not invent a budget.", "parameters":{"type":"object","properties":{"query":{"type":"string"},"max_price_usd":{"type":["number","null"]}},"required":["query"],"additionalProperties":False}}}


def api_key(root):
    key=os.environ.get("SERPAPI_API_KEY", "").strip()
    if not key:
        try: key=(Path(root)/'data'/'serpapi-key.txt').read_text().strip()
        except OSError: pass
    return key


def safe_url(value):
    if not isinstance(value,str) or len(value)>4000 or any(c.isspace() or ord(c)<32 for c in value) or "\\" in value: return None
    try:
        u=urlsplit(value); host=(u.hostname or '').lower()
        if u.scheme!='https' or u.username or u.password or u.port not in (None,443): return None
        if not host or '.' not in host or host.rsplit('.',1)[-1].isdigit() or host.endswith(('.local','.localhost','.internal','.test')): return None
        try:
            if not ipaddress.ip_address(host).is_global:return None
        except ValueError: pass
        if host=='serpapi.com' and ('api_key=' in u.query or u.path.startswith('/search')):return None
        return value
    except ValueError:return None


def search_links(request):
    q=request.query+(f" under ${request.max_price_usd:g}" if request.max_price_usd else '')
    return [{'title':'Google Shopping','url':'https://www.google.com/search?'+urlencode({'q':q,'udm':28})},
            {'title':'eBay','url':'https://www.ebay.com/sch/i.html?'+urlencode({'_nkw':request.query,**({'_udhi':f'{request.max_price_usd:g}'} if request.max_price_usd else {})})}]


def fetch_results(request,key):
    # Fixed endpoint; no model-supplied URL, redirects, or exception URLs in logs.
    params={'engine':'google_shopping','q':request.query,'gl':'us','hl':'en','api_key':key}
    if request.max_price_usd:params['q']+=f' under ${request.max_price_usd:g}'
    try:
        with requests.get('https://serpapi.com/search.json',params=params,timeout=(4,20),allow_redirects=False,stream=True) as response:
            if response.status_code!=200:raise ValueError('Shopping provider unavailable. Check your API key or search quota.')
            parts=[];size=0
            for chunk in response.iter_content(16384):
                size+=len(chunk)
                if size>2_000_000:raise ValueError('Shopping response exceeded the size limit.')
                parts.append(chunk)
            data=json.loads(b''.join(parts))
        if not isinstance(data,dict) or data.get('error'):raise ValueError('Shopping provider could not complete this search. Check its dashboard.')
        if not isinstance(data.get('shopping_results',[]),list):raise ValueError('Shopping provider returned an invalid result.')
        return data.get('shopping_results',[])
    except (requests.RequestException,json.JSONDecodeError,UnicodeDecodeError):
        raise ValueError('Shopping search could not connect or returned unreadable data.') from None


def normalize(rows,budget):
    products=[];seen=set()
    for row in rows[:100]:
        if not isinstance(row,dict):continue
        title=row.get('title');link=safe_url(row.get('product_link')) or safe_url(row.get('link'))
        if not isinstance(title,str) or not title.strip() or not link or link in seen:continue
        display=row.get('price','');amount=row.get('extracted_price')
        # Reject installment, range, foreign-currency and contradictory prices.
        match=re.fullmatch(r'(?:US)?\$([0-9,]+(?:\.[0-9]{1,2})?)',display.strip()) if isinstance(display,str) else None
        valid=match and type(amount) in (int,float) and math.isfinite(amount) and amount>0 and not row.get('installment')
        valid=valid and abs(float(match.group(1).replace(',',''))-amount)<.005
        price=round(amount,2) if valid else None
        if budget is not None and (price is None or price>budget):continue
        seen.add(link)
        products.append({'ref':f'P{len(products)+1}','title':title.strip()[:180], 'store':str(row.get('source') or 'Store not specified')[:100],
                         'price_usd':price,'url':link,'image_url':safe_url(row.get('thumbnail'))})
        if len(products)==6:break
    return products


def execute_search(arguments,root):
    started=time.perf_counter();args={}
    try:
        request=ShoppingRequest.model_validate_json(arguments);args=request.model_dump()
        key=api_key(root)
        result={'status':'links_only','query':request.query,'max_price_usd':request.max_price_usd,'products':[],
                'links':search_links(request),'source':'SerpApi / Google Shopping','checked_at':datetime.now(timezone.utc).isoformat()}
        if not key:
            result['message']='Live product search is not connected. These links open searches; no products, prices or availability have been verified.'
        else:
            result['products']=normalize(fetch_results(request,key),request.max_price_usd)
            result['status']='ok'
            result['message']='Listed prices are search-provider reports, not checkout quotes. Tax, shipping, size availability and fit are not verified.'
            if not result['products']:result['message']='No usable listings matched this search and budget. Try a broader query or higher budget.'
    except ValueError:
        # Never expose provider exception text or credentials.
        result={'status':'error','products':[],'message':'Shopping search could not complete. Check the query, API key, quota or connection.'}
    trace={'name':'search_shopping','arguments':args,'result':result,'seconds':round(time.perf_counter()-started,3)}
    try:
        path=Path(root)/'logs'/'shopping-tools.jsonl';path.parent.mkdir(parents=True,exist_ok=True)
        with LOG_LOCK,path.open('a') as out:out.write(json.dumps(trace)+'\n')
    except OSError:pass
    return trace
