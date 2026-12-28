"""Windows-local MUSE memory placement trial. Existing model and default configuration remain unchanged."""
import sys, argparse, time, threading, statistics, json
from types import SimpleNamespace
from unittest.mock import patch
from benchmark import ROOT,MODEL,PREFIX,command,service,free_port,gpu,dump,say,telemetry
from ctx256 import memory,wddm
from load_client import request_body,wave,stats
from window32 import overlap


def probe_request(label,lane,limit):
    # Repeat A after an unrelated B. No slot is forced. A cache hit must be proven in the server log.
    b=request_body('idle',lane,limit)
    tag='Atlas' if label in ('first-A','return-A') else 'Brook'
    notes='\n'.join(f'{tag} record {i}: the daily temperature in region {(i*19)%31} was {i%15+7} degrees.' for i in range(70))
    b['messages'][0]['content']=notes+'\nSummarize these readings for a weather bulletin.'
    b['cache_prompt']=True
    return b


def main(a):
    cap=a.ctx; slots=a.slots
    assert 1<=max(a.levels)<=slots<=40 and (max(a.levels)*(a.tokens+230))<=cap and a.tokens in (256,384,512) and cap<=32768
    if a.mode=='cold':assert 0<a.cold_mib<=512
    d=ROOT/'runs'/(time.strftime('%Y%m%d-%H%M%S')+f'-mem-{a.mode}-{cap}-{slots}s');d.mkdir();print('OUTPUT',d.name,flush=True)
    cfg=SimpleNamespace(load_mode=a.load,layers=99,ctx=cap,slots=slots,batch=512,ubatch=256,unified=True)
    port=free_port();cmd=command(MODEL/f'{PREFIX}-Fit.gguf',port,cfg)+['--kv-unified-per-slot',str(cap),'--cors-origins','localhost','--ctx-checkpoints','0','--spec-type','none']
    if a.mode=='host':cmd+=['--no-kv-offload']
    if a.swa_full:cmd+=['--swa-full']
    if a.ngram:
        if slots*9>512:raise ValueError('insufficient batch for ngram proposals')
        cmd[cmd.index('--spec-type')+1]='ngram-mod'
        cmd+=['--spec-ngram-mod-n-match','24','--spec-ngram-mod-n-min','3','--spec-ngram-mod-n-max','8']
    if a.mode=='cold':
        cmd[cmd.index('--cache-ram')+1]=str(a.cold_mib);cmd[cmd.index('--no-cache-prompt')]='--cache-prompt';cmd+=['--cache-idle-slots']
    init=gpu();ra,co=memory();say('pre-flight',init,'available RAM and commit',ra,co)
    if init['free_mib']<9900 or init['util_pct']>50 or ra<10500 or co<(13700 if a.load=='none' else 12400):raise RuntimeError('Not enough headroom before launch')
    meta={'config':vars(a),'initial':init,'initial_ram':ra,'initial_commit':co,'server_cmd':cmd,'state':'start'}; dump(d/'manifest.json',meta)
    frames=[];part=['load'];stop=threading.Event();summary=[]
    def monitor():
        while not stop.is_set():
            try:
                r,c=memory();frames.append(dict(gpu(),stage=part[0],t=time.time(),free_ram=r,free_commit=c))
            except Exception as e:say('sample skipped',str(e)[:120])
            stop.wait(1)
    def check():
        r,c=memory()
        if r<4096 or c<1280 or (frames and frames[-1]['temp_c']>=86):raise RuntimeError(f'safety stop: free RAM {r}, free commit {c}')
    thread=threading.Thread(target=monitor,daemon=True);thread.start()
    try:
        with service(cmd,port,d) as ready:
            assert ready['slot_ctx']==[cap]*slots
            check();meta['resident']=wddm(ready['pid']);say('resident',meta['resident'],'available',memory());dump(d/'manifest.json',meta)
            part[0]='warmup';warm=wave(port,1,'warmup',48,90);dump(d/'warm.json',warm)
            if not warm['success']:raise RuntimeError('failed warmup')
            say('warm decode',round(warm['requests'][0]['timings']['predicted_per_second'],2),'GPU',gpu()['free_mib'])
            for n in a.levels:
                part[0]=f'c{n}';samples=[]
                for rep in range(1, (a.reps if n>=8 else a.low_reps)+1):
                    check();label=f'c{n:02}-r{rep:02}';w=wave(port,n,label,a.tokens,160);dump(d/(label+'.json'),w)
                    if not w['success']==n:raise ValueError('incomplete '+label)
                    assert all(r['timings']['predicted_n']==r['usage']['completion_tokens']==a.tokens for r in w['requests'])
                    samples.append(w);say(label,'TPS',round(w['tps'],2),'per req',round(w['mean_user_tps'],2),'text',w.get('answer_count'), 'elapsed',round(w['elapsed_s'],2),'free',memory())
                    if w['elapsed_s']>110 or (n>=8 and w['mean_user_tps']<4):break
                m=stats(samples);m['wave_tps']=[w['tps'] for w in samples];m['min_user_tps']=min(r['e2e_tps'] for w in samples for r in w['requests']);m['cached']=sum(r['timings']['cache_n'] for w in samples for r in w['requests']);m['overlap']=[overlap(w) for w in samples]
                seen=[v for v in frames if v['stage']==part[0]];m.update(telemetry(seen));m['min_commit_mib']=min((v['free_commit'] for v in seen),default=None);m['min_ram_mib']=min((v['free_ram'] for v in seen),default=None)
                summary.append(m);dump(d/'summary.json',summary);say('MEASURED',n,round(m['pooled_tps'],2),'peak',m.get('peak_vram_mib'),'commit',m['min_commit_mib'],'cached',m['cached'])
                if m['pooled_tps']<5 or m['median_duration_s']>110:meta['early_stop']='slow tier';break
            if a.mode=='cold':
                part[0]='idle';check()
                with patch('load_client.request_body',probe_request):
                    for lab in ['first-A','other-B','return-A']:
                        check();w=wave(port,1,lab,64,90);dump(d/(lab+'.json'),w);assert w['success']==1
                        r=w['requests'][0];say(lab,'in',r['prompt_tokens'],'cached',r['timings']['cache_n'],'pp_ms',r['timings']['prompt_ms'],'ttft',r['ttft_s'])
            meta['end_wddm']=wddm(ready['pid']);meta['state']='complete'
    except BaseException as e:meta['state']='stopped';meta['error']=repr(e)[:320];raise
    finally:
        stop.set();thread.join(12);dump(d/'gpu.json',frames);meta['telemetry']=telemetry(frames);meta['after']=gpu();dump(d/'manifest.json',meta);say('finished',d.name,meta['state'])

if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf-8',errors='replace');p=argparse.ArgumentParser();p.add_argument('mode',choices=('gpu','host','cold'));p.add_argument('--ctx',type=int,default=32768);p.add_argument('--slots',type=int,default=32);p.add_argument('--levels',type=int,nargs='+',default=[1,4,24]);p.add_argument('--tokens',type=int,default=512);p.add_argument('--reps',type=int,default=3);p.add_argument('--low-reps',type=int,default=1);p.add_argument('--load',choices=['none','mmap'],default='none');p.add_argument('--cold-mib',type=int,default=256);p.add_argument('--swa-full',action='store_true');p.add_argument('--ngram',action='store_true');main(p.parse_args())
