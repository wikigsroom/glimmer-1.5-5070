"""Single-slot, no prompt reuse, XHigh/vision/Q8, Windows. No answer or reasoning strings saved."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from http.client import HTTPConnection
import base64, time, sys, json, statistics, hashlib, threading, re
from benchmark import free_port, service, dump, telemetry, gpu, get, say
from ctx256 import memory,wddm
from mm256 import verify_template, available
from mm256_load import document
from mm256_pilot import body
from solo256 import ROOT,CTX,command_for


def make(label,port):
    if label=='long':
        doc=document(port,117,0,131072)
        exp,sha,b=body(0,0,3072,doc,0)
        del b['id_slot']
    else:
        prompts={
        'fixed':('请写一篇至少一千五百字的中文散文，主题是黄昏时的河岸。用气味、声音与人物行动呈现场景，不要提纲，直接写正文。',512,None),
        'math':('A trail is 92 km long. We have covered 35 km and then 17 km. How many km remain? Only return the integer.',2048,'40'),
        'prose':('请直接写一段约两百字的中文短文，场景是清晨的菜市场，突出具体的动作和声音。不要标题和解释。',4096,None),
        'code':('Write one Python function called stable_unique(items) that deduplicates a sequence of hashable values without changing order. Include docstring, type annotations and three short assert examples (empty, duplicates, unique). Return Python only.',4096,None),
        'fixed2':('Explain with examples how a railway station handles the timetable and platform changes. Write a detailed article of at least 900 words. Use plain English.',512,None),
        'fixed3':('请从头开始创作一篇至少一千五百字的中文故事，主角在修理一台旧收音机，要求包含对话，不要提纲或创作说明。',512,None),
        'lookup':('Orders: R19=10 boxes; R28=24 boxes; R35=16 boxes. Which order has the largest quantity? Return its ID only.',2048,'R28')}
        text,cap,exp=prompts[label];sha=None
        b={'model':'muse-local','messages':[{'role':'user','content':text}],'temperature':0,'max_tokens':cap,'stream':True,'stream_options':{'include_usage':True},'seed':1234}
    b['reasoning_effort']='xhigh';b['cache_prompt']=False
    return b,exp,sha


def request(port,label,b,expected,img):
    content=json.dumps(b,ensure_ascii=False,separators=(',',':')).encode('utf-8');c=HTTPConnection('127.0.0.1',port,timeout=2000)
    sent=time.perf_counter();first=None;visible=None;chars=0;reason=0;final='';usage={};tm={};finish=None;done=False
    try:
        c.request('POST','/v1/chat/completions',content,{'Content-Type':'application/json','Accept':'text/event-stream'});r=c.getresponse()
        if r.status!=200:raise RuntimeError(f'{label}: HTTP {r.status}')
        for line in r:
            if not line.startswith(b'data:'):continue
            raw=line[5:].strip()
            if raw==b'[DONE]':done=True;break
            if not raw:continue
            ev=json.loads(raw);now=time.perf_counter()
            if 'error' in ev:raise RuntimeError('SSE error')
            usage=ev.get('usage') or usage;tm=ev.get('timings') or tm
            for ch in ev.get('choices',[]):
                delta=ch.get('delta') or {};s=delta.get('content') or '';thinking=bool(delta.get('reasoning_content') or delta.get('reasoning'))
                reason+=int(thinking)
                if s or thinking:first=first or now
                if s.strip():
                    visible=visible or now;chars+=len(s)
                if expected and len(final)<200:final+=s
                finish=ch.get('finish_reason') or finish
        dt=time.perf_counter()-sent
    finally:c.close()
    assert done and first and finish and tm['predicted_n']==usage['completion_tokens'] and tm['cache_n']==0 and usage['prompt_tokens']==tm['prompt_n']
    if label=='long':assert 131072<=tm['prompt_n']<=133120
    if label.startswith('fixed'):assert usage['completion_tokens']==512
    answer=final.strip(' .\t\r\n!`*_。').upper()
    return dict(label=label,request_sha256=hashlib.sha256(content).hexdigest(),image_sha256=img,cache_prompt=b['cache_prompt'],effort=b['reasoning_effort'],limit=b.get('max_tokens'),http=r.status,done=done,finish=finish,usage=usage,timings=tm,seconds=dt,tps=usage['completion_tokens']/dt,first_s=first-sent,answer_s=visible-sent if visible else None,visible_chars=chars,reasoning_chunks=reason,correct=(answer==expected) if expected else None)


def bench(a):
    port=free_port();cmd=command_for(port,a.layout,a.draft,a.ub,a.ctx);s=available()
    if s['free_ram_mib']<11500 or s['free_commit_mib']<22000 or s['gpu']['temp_c']>=85 or s['gpu']['util_pct']>65:raise RuntimeError(f'Other workload active or insufficient RAM: {s}')
    d=ROOT/'runs'/(time.strftime('%Y%m%d-%H%M%S')+f'-solo{a.ctx//1024}-{a.layout}-d{a.draft}-u{a.ub}');d.mkdir();say('OUTPUT',d.name,s)
    m=dict(options=vars(a),command=cmd,initial=s,state='starting');dump(d/'manifest.json',m);summary=[];frames=[];stop=threading.Event();stage=['start']
    def monitor():
        while not stop.is_set():
            try:
                r,co=memory();frames.append(dict(gpu(),stamp=time.time(),phase=stage[0],ram=r,commit=co))
            except Exception:pass
            stop.wait(1.4)
    th=threading.Thread(target=monitor,daemon=True);th.start()
    try:
        with service(cmd,port,d) as ready:
            assert ready['slot_ctx']==[a.ctx];m['ready_wddm']=wddm(ready['pid']);m['template']=verify_template(port);m['modalities']=get(port,'/props')['modalities']
            assert m['modalities']['vision'] and m['template']['xhigh']['strength']==m['template']['default']['strength']==512 and m['template']['high']['strength']==256
            m['state']='ready';dump(d/'manifest.json',m);say('WDDM',m['ready_wddm'],'free',memory())
            for label in a.cases:
                stage[0]='prepare';ra,co=memory()
                if ra<4096 or co<1280 or gpu()['temp_c']>=85:raise RuntimeError(f'pre-request safety stop RAM={ra}, commit={co}')
                b,e,img=make(label,port);stage[0]=label;say('start',label);x=request(port,label,b,e,img);stage[0]='done'
                x['samples']=telemetry([q for q in frames if q['phase']==label]);dump(d/(label+'.json'),x);summary.append(x);dump(d/'summary.json',summary)
                t=x['timings'];say(label,'tokens',t['prompt_n'],t['predicted_n'],'TPS %.2f decode %.2f first %.2f wall %.2f'%(x['tps'],t['predicted_per_second'],x['first_s'],x['seconds']),'answer',x['answer_s'],'chars',x['visible_chars'],'stop',x['finish'],'check',x['correct'],'draft',t.get('draft_n_accepted',0),t.get('draft_n',0))
                if label=='fixed' and x['tps']<4.0:m['early_stop']='unusable fixed generation speed';break
            m['end_wddm']=wddm(ready['pid']);m['state']='complete' if len(summary)==len(a.cases) else 'partial'
    except BaseException as ex:m.update(state='stopped',error=str(ex)[:240]);raise
    finally:
        stop.set();th.join(12);m['telemetry']=telemetry(frames);m['after']=available();dump(d/'manifest.json',m);dump(d/'gpu.json',frames);say('CLOSED',d.name,m['state'])
if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf-8',errors='replace');p=ArgumentParser();p.add_argument('layout');p.add_argument('--ctx',type=int,default=CTX);p.add_argument('--ub',type=int,default=128);p.add_argument('--draft',type=int,default=0);p.add_argument('--cases',nargs='+',choices=('fixed','fixed2','fixed3','math','lookup','code','prose','long'),default=['fixed','fixed2','fixed3','math','lookup','prose','code','long']);a=p.parse_args();assert len(set(a.cases))==len(a.cases) and ('long' not in a.cases or a.ctx==CTX);bench(a)
