"""Read-only Open-Meteo weather tool with bounded, validated network requests."""
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
import threading
import time
from urllib.parse import urlencode
import requests
from pydantic import BaseModel, ConfigDict, Field

class WeatherRequest(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    location: str=Field(min_length=2,max_length=120)
    when: str=Field(default='today',pattern=r'^(today|tomorrow|\d{4}-\d{2}-\d{2})$')

TOOL={'type':'function','function':{'name':'get_weather','description':'Get live weather and a daily forecast for a city mentioned by the user, to choose clothing. Bay Area means San Francisco with an explicit assumption. Do not infer the user location.','parameters':{'type':'object','properties':{'location':{'type':'string','description':'City or place from the user, with state/country if supplied. Preserve Bay Area as Bay Area.'},'when':{'type':'string','description':'today (default), tomorrow, or a YYYY-MM-DD date requested by the user.'}},'required':['location','when'],'additionalProperties':False}}}

class WeatherError(ValueError):pass


def request_json(url):
    # URLs are assembled by this module, never taken from model arguments.
    try:
        with requests.get(url,timeout=(4,10),allow_redirects=False,stream=True) as response:
            if response.status_code!=200:raise WeatherError('Weather provider is unavailable. Please try again later.')
            raw=bytearray()
            for chunk in response.iter_content(8192):
                raw.extend(chunk)
                if len(raw)>150000:raise WeatherError('Weather provider returned too much data.')
            return json.loads(raw)
    except (requests.RequestException, ValueError) as exc:
        if isinstance(exc,WeatherError):raise
        raise WeatherError('Live weather could not be retrieved. Check the internet connection and try again.') from exc


def number(value,low,high):
    if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or not low<=value<=high:
        raise WeatherError('Weather provider returned missing or invalid measurements.')
    return round(value,1)


def conditions(code):
    number(code,0,99)
    names={0:'Clear',1:'Mostly clear',2:'Partly cloudy',3:'Overcast',45:'Fog',48:'Freezing fog',51:'Light drizzle',53:'Drizzle',55:'Heavy drizzle',56:'Freezing drizzle',57:'Freezing drizzle',61:'Light rain',63:'Rain',65:'Heavy rain',66:'Freezing rain',67:'Freezing rain',71:'Light snow',73:'Snow',75:'Heavy snow',77:'Snow grains',80:'Light rain showers',81:'Rain showers',82:'Heavy showers',85:'Snow showers',86:'Heavy snow showers',95:'Thunderstorm',96:'Thunderstorm with hail',99:'Thunderstorm with hail'}
    return names.get(code,'Weather code '+str(code))


def get_weather(location,when='today',fetch=None):
    fetch = fetch or request_json
    args=WeatherRequest(location=location,when=when)
    query=args.location
    assumption=''
    bay=re.search(r'\bbay area\b',query,re.I)
    if bay:
        query='San Francisco'
        assumption='Bay Area is a broad region; using San Francisco, California. Coastal and inland conditions can differ.'
    params={'name':query,'count':3,'language':'en','format':'json'}
    if bay:params['countryCode']='US'
    places=fetch('https://geocoding-api.open-meteo.com/v1/search?'+urlencode(params)).get('results',[])
    if not places:raise WeatherError('Location not found. Please give a city and state or country.')
    place=places[0]
    if len(places)>1 and not assumption:
        assumption='Using the first city match. Check the location below; add a state or country if needed.'
    lat=number(place.get('latitude'),-90,90);lon=number(place.get('longitude'),-180,180)
    # Preserve coordinate precision for the provider; number() above only validates.
    lat=place['latitude'];lon=place['longitude']
    params=dict(latitude=lat,longitude=lon,timezone='auto',forecast_days=16,
        temperature_unit='celsius',wind_speed_unit='kmh',precipitation_unit='mm',
        current='temperature_2m,apparent_temperature,precipitation,weather_code,wind_speed_10m',
        daily='temperature_2m_max,temperature_2m_min,apparent_temperature_max,apparent_temperature_min,precipitation_probability_max,wind_speed_10m_max,weather_code')
    url='https://api.open-meteo.com/v1/forecast?'+urlencode(params)
    data=fetch(url)
    current=data.get('current',{});daily=data.get('daily',{});units=data.get('current_units',{})
    if (units.get('temperature_2m')!='°C' or units.get('apparent_temperature')!='°C') or units.get('wind_speed_10m')!='km/h' or units.get('precipitation')!='mm':
        raise WeatherError('Weather provider returned unexpected measurement units.')
    daily_units=data.get('daily_units',{})
    for key in ('temperature_2m_max','temperature_2m_min','apparent_temperature_max','apparent_temperature_min'):
        if daily_units.get(key)!='°C':raise WeatherError('Forecast temperature units were invalid.')
    if daily_units.get('wind_speed_10m_max')!='km/h' or daily_units.get('precipitation_probability_max')!='%':
        raise WeatherError('Forecast units were invalid.')
    try:
        offset=number(data.get('utc_offset_seconds'),-50400,50400)
        stamp=datetime.fromisoformat(current['time']).replace(tzinfo=timezone.utc).timestamp()-offset
        age=datetime.now(timezone.utc).timestamp()-stamp
        if not -3600<=age<=10800:raise WeatherError('The weather response is stale. No live-weather claim will be made.')
        dates=daily['time']
        target=dates[0] if when=='today' else dates[1] if when=='tomorrow' else when
        i=dates.index(target)
        code=daily['weather_code'][i]
        forecast=dict(date=target,low_c=number(daily['temperature_2m_min'][i],-100,65),high_c=number(daily['temperature_2m_max'][i],-100,65),
            feels_low_c=number(daily['apparent_temperature_min'][i],-120,80),feels_high_c=number(daily['apparent_temperature_max'][i],-120,80),
            rain_chance_percent=number(daily['precipitation_probability_max'][i],0,100),max_wind_kmh=number(daily['wind_speed_10m_max'][i],0,400),condition=conditions(code))
        now=dict(time=current['time'],temperature_c=number(current['temperature_2m'],-100,65),feels_like_c=number(current['apparent_temperature'],-120,80),
            wind_kmh=number(current['wind_speed_10m'],0,400),precipitation_mm=number(current['precipitation'],0,1000),condition=conditions(current['weather_code']))
    except (KeyError,IndexError,TypeError,ValueError) as exc:
        if isinstance(exc,WeatherError):raise
        raise WeatherError('That date is unavailable or the forecast is incomplete. Use today, tomorrow, or a date within the next 15 days.') from exc
    label=', '.join(str(place[k]) for k in ('name','admin1','country') if place.get(k))
    return dict(status='ok',location=label,requested_location=location,when=when,assumption=assumption,current=now,forecast=forecast,
        timezone=data.get('timezone',''),fetched_at=datetime.now(timezone.utc).isoformat(),source='Open-Meteo',source_url=url)


LOG_LOCK=threading.Lock()
def execute_weather_call(name,arguments,log_path=None,request_text=None):
    started=time.perf_counter()
    safe_args=None
    try:
        if name!='get_weather':raise WeatherError('The requested tool is not supported.')
        safe_args=WeatherRequest.model_validate_json(arguments).model_dump()
        if request_text is not None:
            normalize=lambda value:' '.join(value.casefold().split())
            location=normalize(safe_args['location'])
            if not re.search(r'(?<!\w)'+re.escape(location)+r'(?!\w)',normalize(request_text)):
                raise WeatherError('The weather location was not found in your request. Please give a city and date explicitly.')
        result=get_weather(**safe_args)
    except (ValueError,TypeError,KeyError,IndexError,AttributeError) as exc:
        result={'status':'error','error':str(exc) if isinstance(exc,WeatherError) else 'Weather tool arguments were invalid. Please specify a city and date.'}
    trace=dict(name='get_weather',arguments=safe_args,result=result,seconds=round(time.perf_counter()-started,2))
    if log_path:
        path=Path(log_path)
        try:
            with LOG_LOCK:
                path.parent.mkdir(parents=True,exist_ok=True)
                with path.open('a') as stream:stream.write(json.dumps(dict(at=datetime.now(timezone.utc).isoformat(),**trace))+'\n')
        except OSError:pass # A log failure must not erase a valid weather result.
    return trace
