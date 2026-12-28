"""MUSE Fit: dynamic 32K Q8 pool, short chat waves plus one moderate input, localhost only."""
import argparse, sys, time, threading
from types import SimpleNamespace
from unittest.mock import patch
from benchmark import ROOT, MODEL, PREFIX, command, free_port, gpu, service, dump, say, monitor, telemetry
from ctx256 import memory, wddm
from load_client import wave, stats, request_body
from window32 import overlap

POOL=32768
CAP=512


def mixed(label,lane,limit):
    body=request_body(label,lane,limit)
    if lane==0:
        records='\n'.join(f'Note {i:03d}: Observers counted {i*17%97} birds at the river near station {i*71%91}, then recorded the local weather.' for i in range(170))
        body['messages'][0]['content']=f'{label}-00\n'+records+'\n请从以上观测中取材，写一篇至少一千字的中文自然散文。直接从正文开始，不要列提纲。'
    return body


def collect(port,n,case,rep):
    label=f'c{n:02}-r{rep:02}' if case=='short' else f'mix{n:02}-r{rep:02}'
    if case=='short':return wave(port,n,label,CAP,180)
    with patch('load_client.request_body', mixed):return wave(port,n,label,CAP,180)


def safety():
    ram,commit=memory(); device=gpu()
    say('free MiB: RAM',ram,'commit',commit,'GPU',device['free_mib'],'temp',device['temp_c'])
    if ram<4096 or commit<1280 or device['temp_c']>=86:raise RuntimeError('new requests stopped to protect resource margin')
    return [ram,commit,device]


def evaluate(rows):
    m=stats(rows);rr=[r for w in rows for r in w['requests']]
    m['min_user_tps']=min(r['e2e_tps'] for r in rr)
    m['min_common_text_s']=min(overlap(w)[1] for w in rows)
    m['min_common_stream_s']=min(overlap(w)[0] for w in rows)
    m['prompt_range']=[min(r['prompt_tokens'] for r in rr),max(r['prompt_tokens'] for r in rr)]
    m['peak_prompt_plus_output']=max(sum(r['prompt_tokens']+r['output_tokens'] for r in w['requests']) for w in rows)
    m['cached_tokens']=sum(r['timings'].get('cache_n',0) for r in rr)
    m['round_tps']=[w['tps'] for w in rows]
    m['pass']=m['rounds']>=2 and m['submitted']==m['success']==m['with_visible_answer'] and m['min_common_stream_s']>0 and m['mean_user_tps']>=10
    return m


def run(args):
    cfg=SimpleNamespace(load_mode=args.load_mode,layers=99,ctx=POOL,slots=args.slots,batch=512,ubatch=256,unified=True)
    port=free_port();f=MODEL/f'{PREFIX}-Fit.gguf'
    cmd=command(f,port,cfg)+['--kv-unified-per-slot',str(POOL),'--cors-origins','localhost']
    if not args.checkpoints:cmd+=['--ctx-checkpoints','0']
    baseline=safety()
    if baseline[0]<10500 or baseline[1]<13600 or baseline[2]['free_mib']<10000 or baseline[2]['util_pct']>50:raise RuntimeError('not enough available memory to test')
    folder=ROOT/'runs'/(time.strftime('%Y%m%d-%H%M%S')+f'-Fit-shared32k-q8-{args.slots}slots');folder.mkdir()
    say(folder.name)
    manifest={'version':'b13581','config':vars(cfg),'start':time.strftime('%Y-%m-%dT%H:%M:%S%z'),'initial':baseline,'server_cmd':cmd,'args':vars(args),'stage':'starting'}
    dump(folder/'manifest.json',manifest)
    frames=[];phase=['loading'];halt=threading.Event();thread=threading.Thread(target=monitor,args=(halt,frames,phase),daemon=True);thread.start()
    table=[]
    try:
        with service(cmd,port,folder) as ready:
            if ready['slot_count']!=args.slots or ready['slot_ctx']!=[POOL]*args.slots:raise RuntimeError('per-slot cap not confirmed by /slots')
            manifest['wddm_mib']=wddm(ready['pid']);say(manifest['wddm_mib']);safety();phase[0]='warmup'
            warm=wave(port,1,'warmup',32,90);dump(folder/'warmup.json',warm)
            if warm['success']!=1:raise RuntimeError('failed warmup')
            for n in dict.fromkeys(args.short+args.mixed):
                for case,levels in [('short',args.short),('mixed',args.mixed)]:
                    if n not in levels:continue
                    label=case+str(n);phase[0]=label; rows=[]
                    for rep in range(1,3):
                        safety();w=collect(port,n,case,rep);dump(folder/(w['label']+'.json'),w)
                        say(w['label'],'OK',w['success'],'text',w.get('answer_count',0),'TPS',round(w['tps'],2),'overlap',overlap(w))
                        if w['success']!=n:raise RuntimeError('incomplete stream batch')
                        if not all(r['output_tokens']==r['timings'].get('predicted_n')==CAP for r in w['requests']):raise RuntimeError('output size changed')
                        if case=='mixed' and w['requests'][0]['prompt_tokens']<=1024:raise RuntimeError('mixed prompt too short')
                        rows.append(w)
                        if w['mean_user_tps']<4:break
                    agg=evaluate(rows);agg['case']=case;agg.update(telemetry([x for x in frames if x['stage']==label]));table.append(agg);dump(folder/'summary.json',table)
                    say(label,'pooled TPS',round(agg['pooled_tps'],2),'avg per user',round(agg['mean_user_tps'],2),'input range',agg['prompt_range'],'pass',agg['pass'])
                    if agg['mean_user_tps']<4:raise RuntimeError('severe slowdown; stopping further requests')
            manifest['stage']='complete'
    except Exception as exc:
        manifest['stage']='stopped';manifest['error']=str(exc)[:400];raise
    finally:
        halt.set();thread.join(12);dump(folder/'gpu.json',frames);manifest.update(end=time.strftime('%Y-%m-%dT%H:%M:%S%z'),telemetry=telemetry(frames));dump(folder/'manifest.json',manifest);say('closed',folder.name,manifest['stage'])

if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf-8',errors='replace')
    p=argparse.ArgumentParser();p.add_argument('--load-mode',choices=['none','mmap'],default='none');p.add_argument('--checkpoints',action='store_true');p.add_argument('--slots',type=int,default=32);p.add_argument('--short',type=int,nargs='*',default=[16,24,32]);p.add_argument('--mixed',type=int,nargs='*',default=[16,32]);a=p.parse_args()
    if not 1<=a.slots<=40 or not (a.short or a.mixed) or any(n<1 or n>min(a.slots,40) for n in a.short) or any(n<2 or n>min(a.slots,32) for n in a.mixed):p.error('invalid client counts')
    run(a)
