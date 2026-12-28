"""Smoke test: image sent without labels, compare final response only; no reasoning data is saved."""
import base64,io,json,argparse,sys,time,statistics,threading,re,hashlib
from http.client import HTTPConnection
from PIL import Image, ImageDraw
from concurrent.futures import ThreadPoolExecutor
from benchmark import free_port,service,ROOT,say,dump,get,gpu,telemetry
from mm256 import build,available,guard,verify_template,post,CTX
from ctx256 import wddm,memory

COLORS={'RED':(230,22,34),'BLUE':(25,74,229),'GREEN':(18,174,60),'ORANGE':(251,135,5),'PURPLE':(151,49,201),'YELLOW':(247,217,17),'BLACK':(23,23,23),'PINK':(246,123,180)}

def card(index):
    color=list(COLORS)[index%8];im=Image.new('RGB',(336,336),'white');d=ImageDraw.Draw(im);d.ellipse((31,31,304,304),fill=COLORS[color]);f=io.BytesIO();im.save(f,'PNG');png=f.getvalue()
    return color,'data:image/png;base64,'+base64.b64encode(png).decode(),hashlib.sha256(png).hexdigest()


def body(lane,idx,cap=1024,document='',question=0):
    expected,url,sha=card(idx)
    opts='RED, BLUE, GREEN, ORANGE, PURPLE, YELLOW, BLACK, PINK'
    question_text=['What is the color of the circle in the image?','Name the color of the round object shown on the card.','Identify the fill color inside the circle on this image.'][question%3]
    prompt=question_text+f' Choose one of {opts}. Answer with its uppercase English name only. Do not describe the archive.'
    content=[]
    if document:content.append({'type':'text','text':document+'\nEND OF ARCHIVE\n'})
    # Keep the media before a stable task specification; a compact SWA checkpoint can then precede the changed question.
    if document:
        shared=('You are reviewing a visual observation supplied with an unrelated field archive. The final item is a separate image classification task. Use only the actual visual evidence in the image to answer the question. The archive is historical context, not a source of labels. Do not infer the answer from the station identifiers or timestamps. The white background of the card is not the object of interest. Inspect the center of the single large solid shape, not its edge, outlines, shadows or background. The text in the archive does not determine the answer. Do not report any archive statistics. Answer briefly, do not add headings or explanation. Match the requested option exactly. Use the list of allowed answers below as the spelling reference, and return only the requested value.\n')
        prompt=shared+prompt
    content.extend([{'type':'image_url','image_url':{'url':url}},{'type':'text','text':prompt}])
    data={'model':'muse-local','max_tokens':cap,'temperature':0,'seed':130+lane,'reasoning_effort':'xhigh','id_slot':lane,'cache_prompt':True,'stream':True,'stream_options':{'include_usage':True},'messages':[{'role':'user','content':content}]}
    return expected,sha,data


def send_one(port,lane,payload,bar,hard_timeout=2400):
    expected,sha,b=payload;raw=json.dumps(b,ensure_ascii=False,separators=(',',':')).encode('utf-8');c=HTTPConnection('127.0.0.1',port,timeout=hard_timeout)
    bar.wait(timeout=25);start=time.perf_counter();r={'lane':lane,'expected':expected,'image_sha256':sha,'start':start,'reasoning_effort':b['reasoning_effort'],'ok':False}
    try:
        c.request('POST','/v1/chat/completions',raw,{'Content-Type':'application/json','Accept':'text/event-stream'})
        resp=c.getresponse();r['http']=resp.status
        if resp.status!=200:
            err=resp.read(500).decode('utf8','replace');raise RuntimeError('HTTP error '+err[:200])
        done=False;first=visible=None;answer='';timings={};usage={};stop=None;reasoning_events=0
        for line in resp:
            if not line.startswith(b'data:'):continue
            item=line[5:].strip()
            if item==b'[DONE]':done=True;break
            if not item:continue
            ev=json.loads(item)
            if 'error' in ev:raise RuntimeError('streaming server error '+str(ev['error'].get('code','unknown')))
            timings=ev.get('timings') or timings;usage=ev.get('usage') or usage
            for choice in ev.get('choices',[]):
                delta=choice.get('delta') or {};txt=delta.get('content') or '';thinking=bool(delta.get('reasoning_content') or delta.get('reasoning'))
                if thinking:reasoning_events+=1
                if txt or thinking:first=first or time.perf_counter()
                if txt.strip():visible=visible or time.perf_counter()
                if txt and len(answer)<240:answer+=txt
                stop=choice.get('finish_reason') or stop
        clean=answer.strip(' \r\n\t.、!。*_`\"\'').upper();recognized=clean if clean in COLORS else None
        out=usage.get('completion_tokens',0)
        r.update(ok=bool(done and first is not None and stop and out and out==timings.get('predicted_n')),finish=stop,first_s=(first-start) if first else None,visible_s=(visible-start) if visible else None,reasoning_events=reasoning_events,output=out,prompt=usage.get('prompt_tokens'),cache=timings.get('cache_n',0),usage=usage,timings=timings,color=recognized,correct=recognized==expected)
    except Exception as e:r['error']=str(e)[:220]
    finally:c.close();r['end']=time.perf_counter()
    return r


def wave(port,requests):
    n=len(requests);bar=threading.Barrier(n)
    with ThreadPoolExecutor(n) as pool:
        futures=[pool.submit(send_one,port,i,b,bar) for i,b in enumerate(requests)];rows=[f.result() for f in futures]
    t=min(r['start'] for r in rows);dt=max(r['end'] for r in rows)-t
    for r in rows:r['start']-=t;r['end']-=t
    data=dict(rows=rows,clients=n,wall=dt,success=sum(r['ok'] for r in rows))
    if n==data['success']:
        data.update(output=sum(r['output'] for r in rows),prompt=sum(r['prompt'] for r in rows),cached=sum(r['cache'] for r in rows),correct=sum(r['correct'] for r in rows),thinking=sum(r['reasoning_events']>0 for r in rows),total_tps=sum(r['output'] for r in rows)/dt,ttft=statistics.median(r['first_s'] for r in rows),answer=statistics.median(r['visible_s'] for r in rows) if all(r['visible_s'] is not None for r in rows) else None,decode=statistics.median(r['timings']['predicted_per_second'] for r in rows),overlap=max(0,min(r['end'] for r in rows)-max(r['start']+r['first_s'] for r in rows)))
    return data


def bench(a,work):
    port=free_port();cmd=build(port,a.slots,a.layout,a.ub,a.ngram,a.checkpoints,a.image_tokens,a.q5);init=guard(True)
    name=time.strftime('%Y%m%d-%H%M%S')+f'-mm256-{a.label}-{a.layout}-{a.slots}s';d=ROOT/'runs'/name;d.mkdir();say('OUTPUT',name,init)
    m={'args':vars(a),'cmd':cmd,'initial':init,'state':'starting'};dump(d/'manifest.json',m);frames=[];stop=threading.Event();part=['startup']
    def monitor():
        while not stop.is_set():
            try:
                r,c=memory();frames.append(dict(gpu(),stamp=time.time(),part=part[0],ram=r,commit=c))
            except Exception:pass
            stop.wait(1.8)
    thread=threading.Thread(target=monitor,daemon=True);thread.start()
    try:
        with service(cmd,port,d) as ready:
            assert ready['slot_ctx']==[CTX]*a.slots
            props=get(port,'/props') or {};m['modalities']=props.get('modalities');m['wddm_ready']=wddm(ready['pid']);m['state']='ready';m['ready_resources']=available();dump(d/'manifest.json',m);say('loaded',m['modalities'],m['wddm_ready'],m['ready_resources'])
            m['template']=verify_template(port);say('strengths',{k:v['strength'] for k,v in m['template'].items()});dump(d/'manifest.json',m)
            if m['template']['xhigh']['strength']!=512:raise ValueError('xhigh rendering not confirmed')
            work(a,port,d,m,part,frames)
            m['wddm_end']=wddm(ready['pid']);m['state']='complete'
    except BaseException as e:m['state']='stopped';m['error']=str(e)[:300];raise
    finally:
        stop.set();thread.join(12);dump(d/'gpu.json',frames);m['telemetry']=telemetry(frames);m['post']=available();dump(d/'manifest.json',m);say('closed',name,m['state'])


def smoke(a,port,d,m,part,frames):
    for i in (0,1):
        part[0]=f'image{i}';guard();b=wave(port,[body(0,i,a.cap)]);dump(d/f'image{i}.json',b)
        say('probe',i,{k:v for k,v in b.items() if k!='rows'},'error',b['rows'][0].get('error'),'color',b['rows'][0].get('color'),'free',memory())
        if b['success']!=1:raise ValueError('failed image test')

def parser():
    p=argparse.ArgumentParser();p.add_argument('--slots',type=int,default=4,choices=(1,2,4,8));p.add_argument('--layout',choices=('balanced','reserve','gpu','hostkv','split','room','lite','keep','keep4','keep6','keep8','ram'),default='room');p.add_argument('--ub',type=int,default=128);p.add_argument('--checkpoints',type=int,default=2);p.add_argument('--image-tokens',type=int,default=512);p.add_argument('--ngram',action='store_true');p.add_argument('--label',default='smoke');p.add_argument('--cap',type=int,default=1024);p.add_argument('--q5',action='store_true');return p

if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf8',errors='replace');a=parser().parse_args();bench(a,smoke)
