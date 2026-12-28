"""Non-full-window, fixed-slot client test; no persistence nor alteration of default model settings."""
import argparse,sys,time,json,threading,statistics
from types import SimpleNamespace
from benchmark import ROOT,MODEL,PREFIX,command,service,free_port,gpu,telemetry,dump,say
from ctx256 import wddm,memory
from load_client import wave,stats


def overlap(w):
    rr=w['requests']; complete=all(r['ok'] for r in rr)
    if not complete:return 0,0
    last=min(r['end_offset_s'] for r in rr)
    text=last-max(r['start_offset_s']+r['answer_s'] for r in rr) if all(r['answer_s'] is not None for r in rr) else 0
    return round(max(0,last-max(r['start_offset_s']+r['ttft_s'] for r in rr)),3),round(max(0,text),3)


def test(model,n,args):
    name=time.strftime('%Y%m%d-%H%M%S')+f'-{model}-32k-{args.kv}-{args.head}-{n}way'
    folder=ROOT/'runs'/name;folder.mkdir(); port=free_port()
    cfg=SimpleNamespace(load_mode='mmap',layers=99,ctx=n*32768,slots=n,batch=512,ubatch=args.ub,unified=False)
    cmd=command(MODEL/f'{PREFIX}-{model}.gguf',port,cfg)+['--cors-origins','localhost','--ctx-checkpoints','0']
    if args.head=='cpu':cmd+=['-ot',r'^output\.weight$=CPU']
    for k in ('-ctk','-ctv'):cmd[cmd.index(k)+1]=args.kv
    initial=gpu();phys,commit=memory()
    say(name,'initial',initial['free_mib'],'MiB GPU, commit',commit,'RAM',phys)
    if initial['free_mib']<9600 or initial['util_pct']>55 or min(phys,commit)<10500:raise RuntimeError('not enough free resources')
    meta={'name':name,'command':cmd,'initial':initial,'free_ram':phys,'free_commit':commit,'config':vars(cfg),'kv':args.kv,'head':args.head,'stage':'loading'}
    dump(folder/'data.json',meta); stage=['load'];stop=threading.Event();frames=[];waves=[]; t0=time.monotonic()
    def monitor():
        while not stop.is_set():
            try:
                a,b=memory();frame=dict(gpu(),stage=stage[0],elapsed=time.monotonic()-t0,physical_free=a,commit_free=b);frames.append(frame)
            except Exception:pass
            stop.wait(1)
    thread=threading.Thread(target=monitor,daemon=True);thread.start()
    def safe():
        a,b=memory();return a>=4096 and b>=1280 and (not frames or frames[-1]['temp_c']<86)
    try:
        with service(cmd,port,folder) as ready:
            if ready['slot_ctx']!=[32768]*n:raise RuntimeError('slot size mismatch')
            stage[0]='warm'; meta['wddm']=wddm(ready['pid']);say('WDDM',meta['wddm'])
            if not safe():meta['stage']='resource_margin';return
            warm=wave(port,1,'warmup',32,60);dump(folder/'warm.json',warm)
            if warm['success']!=1:raise RuntimeError('warmup error')
            say('warm decode',round(warm['requests'][0]['timings']['predicted_per_second'],2))
            if not safe():meta['stage']='resource_margin';return
            if warm['requests'][0]['timings']['predicted_per_second']<7:
                stage[0]='check';w=wave(port,n,'check',48,100);dump(folder/'check.json',w);meta['screen_tps']=w['tps'];say('short screen total',w['tps'])
                if w['success']!=n or w['mean_user_tps']<5:
                    meta['stage']='screened_slow';return
            stage[0]='measure'
            for rep in range(1,args.repeats+1):
                if not safe():meta['stage']='resource_margin';return
                label=f'c{n:02}-r{rep:02}';w=wave(port,n,label,512,160);dump(folder/(label+'.json'),w)
                if w['success']!=n:raise RuntimeError(f'incomplete {label}')
                waves.append(w);say(label,'total TPS',round(w['tps'],2),'mean',round(w['mean_user_tps'],2),'text',w['answer_count'],'overlap',overlap(w))
                if w['mean_user_tps']<7:break
            meta['stage']='done'
    except Exception as e:meta['stage']='failed';meta['error']=str(e)[:350];say('error',meta['error'])
    finally:
        stop.set();thread.join(12);dump(folder/'gpu.json',frames)
        if waves:
            m=stats(waves); m['overlap_s']=[overlap(w) for w in waves];m['min_lane_tps']=min(r['e2e_tps'] for w in waves for r in w['requests'])
            m['cache_n']=sum(r['timings']['cache_n'] for w in waves for r in w['requests'])
            m['usable']=m['cache_n']==0 and all(e[0]>0 for e in m['overlap_s']) and m['with_visible_answer']==m['submitted'] and m['mean_user_tps']>=10 and m['rounds']==args.repeats
            meta['metrics']=m;say(name,m)
        meta['telemetry']=telemetry(frames);meta['status_at_stop']=memory();dump(folder/'data.json',meta);say('stage',meta['stage'])

if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf-8',errors='replace')
    p=argparse.ArgumentParser();p.add_argument('model',choices=['Fit','MaxQ']);p.add_argument('slots',nargs='+',type=int,choices=range(1,17));p.add_argument('--kv',choices=['q8_0'],default='q8_0');p.add_argument('--head',choices=['cpu','gpu'],default='cpu');p.add_argument('--ub',type=int,choices=[64,128,256],default=64);p.add_argument('--repeats',type=int,choices=[1,2,3],default=2)
    args=p.parse_args()
    for n in args.slots:test(args.model,n,args)
