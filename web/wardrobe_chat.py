"""Weather -> native wardrobe search -> checked item selection. Bounded to 3 turns."""
import json
import time
from datetime import datetime,timezone
from wardrobe_tool import TOOL,SYSTEM,execute_search
from weather_tool import TOOL as WEATHER_TOOL,execute_weather_call


def tool_message(call,result):
    return [{'role':'assistant','content':None,'tool_calls':[{'id':call.id,'type':'function','function':{'name':call.function.name,'arguments':call.function.arguments}}]},
            {'role':'tool','tool_call_id':call.id,'content':json.dumps(result,separators=(',',':'))}]


def respond(client,model,text,db_path,log_dir,weather=True):
    started=time.perf_counter();traces=[];weather_messages=[]
    if weather:
        reply=client.chat.completions.create(model=model,temperature=0,max_tokens=150,tools=[WEATHER_TOOL],tool_choice='auto',parallel_tool_calls=False,
            messages=[{'role':'system','content':'Decide whether live weather is needed. For an outing or clothing request mentioning a place, call get_weather. Preserve Bay Area as Bay Area. Use today unless another date is requested. Never infer an unstated location. Otherwise reply SKIP. Current UTC date: '+datetime.now(timezone.utc).date().isoformat()}, {'role':'user','content':text}])
        choice=reply.choices[0];calls=choice.message.tool_calls or []
        if len(calls)>1 or choice.finish_reason=='length':raise ValueError('Please ask about one destination at a time.')
        if calls:
            call=calls[0];trace=execute_weather_call(call.function.name,call.function.arguments,log_dir/'weather-tools.jsonl');traces.append(trace)
            r=trace['result']
            compact={k:r[k] for k in ('status','location','when','error') if k in r}
            if r.get('status')=='ok':
                if r.get('when')=='today':
                    compact['current']=r['current']
                    compact['rain_chance_percent']=r['forecast']['rain_chance_percent']
                else:
                    compact['forecast']=r['forecast']
            weather_messages=tool_message(call,compact)
    tools=([WEATHER_TOOL] if weather_messages else [])+[TOOL]
    messages=[{'role':'system','content':SYSTEM},{'role':'user','content':text}]+weather_messages
    reply=client.chat.completions.create(model=model,temperature=0,max_tokens=140,messages=messages,tools=tools,
        tool_choice={'type':'function','function':{'name':'search_wardrobe'}},parallel_tool_calls=False)
    choice=reply.choices[0];calls=choice.message.tool_calls or []
    if len(calls)!=1 or calls[0].function.name!='search_wardrobe' or choice.finish_reason=='length':
        raise ValueError('The model could not search your wardrobe. Please try a shorter request.')
    call=calls[0];trace=execute_search(call.function.arguments,db_path,log_dir/'wardrobe-tools.jsonl');traces.append(trace)
    r=trace['result'];compact={'status':r['status'],'items':[{'ref':i['ref'],'slot':i['slot'],'title':i['title']} for i in r.get('items',[])]}
    if r.get('error'):compact['error']=r['error']
    messages+=tool_message(call,compact)
    reply=client.chat.completions.create(model=model,temperature=0,max_tokens=400,messages=messages,tools=tools,tool_choice='none')
    choice=reply.choices[0]
    return choice.message.content or '',time.perf_counter()-started,choice.finish_reason,traces
