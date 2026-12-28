"""MUSE long-window trial, Q8 KV, Windows, loopback only. Each run starts and closes one process.
Long prompts are synthetic station notes with different prefixes per lane. No generated text is retained.
"""
import argparse, ctypes, json, time, re, sys, threading, statistics, hashlib, math, random
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from http.client import HTTPConnection
from pathlib import Path
from benchmark import ROOT, MODEL, PREFIX, gpu, command, free_port, service, dump, say, get, telemetry
from ctx256 import memory,wddm,tokens,send

POOL=131072
TOPICS=['云层消散后湖面上的清晨','连日降雨后小镇的变化','旅人走过海边观测站','年末整理自然观察笔记','河岸旧码头的一天','湿地公园里的不同声音','夏日村庄的最后一场雨','候鸟迁徙时山谷的颜色']


def long_body(port, lane, group, size):
    # Distinct starting marker for each archive. Submit token IDs rather than estimating lengths by characters.
    seed=group*419+lane*37
    rng=random.Random(seed)
    lines=[f'档案号 {group:06d}-{lane:02d}。以下为虚构观测记录，供文章写作取材，每条包括位置、环境及简短观察。\n']
    places=['old pier','south bridge','lake shelter','east bank','forest edge','farm path','bird hide','beach','rock pool','canal','west meadow','ridge']
    events=['a heron near the reeds','a brief shower','a distant thunderstorm','a flock crossing','a break in the clouds','a muddy trail','a reflection near the bridge','sudden wind','a view of the moon','wet leaves','mist rising from the valley','a cold breeze']
    for j in range(size//24+20):
        lines.append(f'{group:04d}.{lane:02d}.{j:05d} {rng.randrange(24):02d}:{rng.randrange(60):02d} at {rng.choice(places)}: {rng.choice(events)}; {rng.randrange(6,37)} C, {rng.randrange(35,98)}% humidity, wind {rng.randrange(1,24)} km/h.\n')
    parts=tokens(port,''.join(lines))
    if len(parts)<size:raise ValueError('source text was too short')
    return parts[:size]


def payloads(port,n,group,desired,out):
    # Force the same *measured* input length but use a different final task for the second query.
    reqs=[[],[]];ident=[]
    for lane in range(n):
        stem=long_body(port,lane,group,desired-64)
        tails=[]
        for k in range(2):
            word=('A','B')[k]
            tail=tokens(port,f'\n{word}。请围绕“{TOPICS[(lane+3*k+group)%len(TOPICS)]}”，参考不同记录，写一篇至少一千字的中文散文，直接写正文，不要解释。\n')
            if len(tail)>64:raise ValueError(f'suffix too long {len(tail)}')
            fill=tokens(port,'\n'+word*4+' '+(' day' if not k else ' night')*100)
            tail=fill[:64-len(tail)]+tail
            assert len(tail)==64;tails.append(tail)
            ids=stem+tail;assert len(ids)==desired
            obj={'prompt':ids,'n_predict':out,'ignore_eos':True,'temperature':0,'seed':801+lane,'cache_prompt':True,'return_progress':True,'stream':True,'id_slot':lane}
            reqs[k].append(json.dumps(obj,separators=(',',':')).encode('ascii'))
        lcp=len(stem)+next(i for i in range(64) if tails[0][i]!=tails[1][i])
        ident.append({'lane':lane,'prefix_sha256':hashlib.sha256(json.dumps(stem).encode()).hexdigest(),'common_prefix':lcp})
    assert len({o['prefix_sha256'] for o in ident})==n
    return reqs,ident


def timed(port,payload,desired,out,timeout):
    n=len(payload);bar=threading.Barrier(n)
    with ThreadPoolExecutor(n) as pool:
        f=[pool.submit(send,port,i,p,bar,timeout) for i,p in enumerate(payload)]
        rows=[item.result() for item in f]
    t0=min(r['start'] for r in rows);dt=max(r['end'] for r in rows)-t0
    for r in rows:
        r['start']-=t0;r['end']-=t0
        r['ok']=bool(r.get('http')==200 and r.get('chars',0)>0 and r.get('slot')==r['lane'] and r.get('truncated') is False and r.get('output_n')==out and (r.get('cache_n') or 0)+(r.get('prompt_n') or 0)==desired)
    result=dict(wall_s=dt,requests=rows,success=sum(r['ok'] for r in rows),start_skew_ms=max(r['start'] for r in rows)*1000)
    if result['success']==n:
        first=[r['first_content_s'] for r in rows];lastfirst=max(r['first_content_s']+r['start'] for r in rows)
        result.update(e2e_tps=n*out/dt,avg_request_tps=statistics.mean(out/(r['end']-r['start']) for r in rows),min_request_tps=min(out/(r['end']-r['start']) for r in rows),
                      median_ttft_s=statistics.median(first),slowest_ttft_s=max(first),first_ttft_s=min(first),
                      median_server_decode=statistics.median(r['timings']['predicted_per_second'] for r in rows),
                      overlap_s=max(0,min(r['end'] for r in rows)-lastfirst),
                      cache_hit=sum(r['cache_n'] for r in rows)/(n*desired),evaluated=sum(r['prompt_n'] for r in rows),
                      accepted=sum(r['timings'].get('draft_n_accepted',0) for r in rows),draft=sum(r['timings'].get('draft_n',0) for r in rows))
    return result


def test(a,n,iteration):
    desired=a.input_total//n
    cfg=SimpleNamespace(load_mode=a.load,layers=99,ctx=POOL,slots=n,batch=512,ubatch=a.ub,unified=not a.fixed)
    port=free_port();cmd=command(MODEL/f'{PREFIX}-Fit.gguf',port,cfg)
    cmd[cmd.index('--no-cache-prompt')]='--cache-prompt'
    if cfg.unified:cmd+=['--kv-unified-per-slot',str(POOL)]
    cmd+=['--cors-origins','localhost','--timeout','1800','--ctx-checkpoints',str(a.checkpoints),'--no-cache-idle-slots']
    if a.head=='cpu':cmd+=['-ot',r'^output\.weight$=CPU']
    if a.ngram:cmd+=['--spec-type','ngram-mod','--spec-ngram-mod-n-match','24','--spec-ngram-mod-n-min','3','--spec-ngram-mod-n-max','8']
    else:cmd+=['--spec-type','none']
    ra,co=memory();initial=gpu()
    if ra<9000 or co<12300 or initial['free_mib']<9700 or initial['util_pct']>55:raise RuntimeError(f'not enough free headroom: {ra} {co} {initial}')
    name=time.strftime('%Y%m%d-%H%M%S')+f'-128k-{a.label}-n{n}-s{iteration}'
    d=ROOT/'runs'/name;d.mkdir();say('OUTPUT',name,'input per lane',desired,'GPU free',initial['free_mib'],'RAM/commit',ra,co)
    meta=dict(cmd=cmd,cfg=vars(cfg),args=vars(a),concurrency=n,iteration=iteration,input_each=desired,output_each=a.output,initial=initial,ram=ra,commit=co,started=time.strftime('%Y-%m-%dT%H:%M:%S%z'),status='starting')
    dump(d/'manifest.json',meta);stop=threading.Event();stage=['load'];frames=[];t0=time.perf_counter();summ=[]
    def monitor():
        while not stop.is_set():
            try:
                r,c=memory();frames.append(dict(gpu(),t=time.perf_counter()-t0,phase=stage[0],ram=r,commit=c))
            except Exception:pass
            stop.wait(1.5)
    def safe():
        r,c=memory();v=gpu()
        if r<4096 or c<1280 or v['temp_c']>=85:raise RuntimeError(f'Pre-wave resource limit: RAM {r}, commit {c}, temp {v["temp_c"]}')
    thread=threading.Thread(target=monitor,daemon=True);thread.start()
    try:
        with service(cmd,port,d) as ready:
            if ready['slot_ctx']!=[POOL if cfg.unified else POOL//n]*n:raise RuntimeError('unexpected slot allocation')
            meta['load_s']=ready['load_s'];meta['memory_ready']=wddm(ready['pid']);meta['status']='running';dump(d/'manifest.json',meta)
            say('WDDM',meta['memory_ready'],'RAM/commit',memory());safe()
            for j in range(a.pairs):
                group=100*iteration+j+1
                stage[0]='prepare';prep=time.perf_counter();reqs,ident=payloads(port,n,group,desired,a.output);prep_s=time.perf_counter()-prep
                dump(d/f'prefix{j}.json',ident)
                for k in [0,1]:
                    typ='hit' if k else ('cold' if not j else 'resident')
                    label=f'{j:02d}-{typ}';stage[0]=label;safe();say('sending',label,'lanes',n,'size',desired,'cap',a.output)
                    b=timed(port,reqs[k],desired,a.output,1810);b.update(kind=typ,pair=j,prepare_s=prep_s if not k else 0,elapsed_since_spawn_s=time.perf_counter()-t0)
                    sample=[v for v in frames if v['phase']==label];b.update(telemetry(sample))
                    if sample:b.update(min_commit=min(v['commit'] for v in sample),min_ram=min(v['ram'] for v in sample))
                    dump(d/f'{label}.json',b)
                    if b['success']!=n:
                        say('counts',[(r.get('cache_n'),r.get('prompt_n'),r.get('output_n'),r.get('truncated'),r.get('error')) for r in b['requests']]);raise ValueError('HTTP/length/cache/slot mismatch')
                    item={key:val for key,val in b.items() if key!='requests'}
                    if typ=='cold': item['through_startup_tps']=n*a.output/(b['wall_s']+ready['load_s'])
                    summ.append(item);dump(d/'summary.json',summ)
                    say(label,'wall %.2fs -> %.2f TPS'%(b['wall_s'],b['e2e_tps']),'median TTFT %.2fs'%b['median_ttft_s'],'cache %.3f%%'%(b['cache_hit']*100),'overlap %.2f'%b['overlap_s'],'free RAM/commit',memory())
                    if not k and b['cache_hit']>.002:raise ValueError('unexpected hit on fresh material')
                    if k and b['cache_hit']<.90:raise ValueError('hot prefix was not reused')
            meta['status']='complete';meta['memory_end']=wddm(ready['pid'])
    except BaseException as exc:
        meta.update(status='stopped',error=str(exc)[:400]);raise
    finally:
        stop.set();thread.join(12);dump(d/'gpu.json',frames)
        meta.update(finished=time.strftime('%Y-%m-%dT%H:%M:%S%z'),telemetry=telemetry(frames),gpu_after=gpu());dump(d/'manifest.json',meta);say('CLOSED',name,meta['status'])

if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf8',errors='replace')
    p=argparse.ArgumentParser();p.add_argument('lanes',type=int,choices=[1,4,8],nargs='+');p.add_argument('--input-total',type=int,default=122880);p.add_argument('--output',type=int,default=512);p.add_argument('--head',choices=['gpu','cpu'],default='gpu');p.add_argument('--load',choices=['mmap','none'],default='mmap');p.add_argument('--pairs',type=int,default=3);p.add_argument('--starts',type=int,default=1);p.add_argument('--start-id',type=int,default=1);p.add_argument('--checkpoints',type=int,default=2);p.add_argument('--ub',type=int,choices=[64,128,256],default=128);p.add_argument('--label',default='fit');p.add_argument('--ngram',action='store_true');p.add_argument('--fixed',action='store_true');a=p.parse_args()
    assert re.fullmatch('[a-zA-Z0-9_-]+',a.label) and 1<=a.pairs<=5 and 1<=a.starts<=3 and 0<=a.checkpoints<=4 and 128<=a.output<=1024 and 2048<=a.input_total<=122880 and a.input_total+max(a.lanes)*a.output<POOL
    for s in range(a.start_id,a.start_id+a.starts):
        for n in a.lanes:test(a,n,s)
