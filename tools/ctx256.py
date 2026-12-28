"""MUSE 256K tests on loopback; exact token counts, not a quality or chat benchmark."""
import argparse, time, json, threading, statistics, ctypes, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from types import SimpleNamespace
from benchmark import ROOT, MODEL, PREFIX, command, free_port, gpu, dump, say, service, telemetry, get

CTX=262144

def memory():
    class Mem(ctypes.Structure):
        _fields_=[('length',ctypes.c_ulong),('load',ctypes.c_ulong)]+[(k,ctypes.c_uint64) for k in ['physical','available','pagefile','avail_pagefile','virtual','avail_virtual','extended']]
    m=Mem();m.length=ctypes.sizeof(m)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):raise ctypes.WinError()
    return int(m.available/1048576), int(m.avail_pagefile/1048576)

def wddm(pid):
    cmd=("$ErrorActionPreference='Stop'; Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUProcessMemory | "
         f"Where-Object {{$_.Name -like 'pid_{int(pid)}_*'}} | Select-Object DedicatedUsage,SharedUsage,TotalCommitted | ConvertTo-Json -Compress")
    try:
        r=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',cmd],capture_output=True,timeout=12)
        if r.returncode or not r.stdout:return None
        d=json.loads(r.stdout); d=d[0] if isinstance(d,list) else d
        return {k:round(v/1048576,1) for k,v in d.items()}
    except Exception:return None

def tokens(port, text):
    c=HTTPConnection('127.0.0.1',port,timeout=20)
    try:
        c.request('POST','/tokenize',body=json.dumps({'content':text,'add_special':False}).encode(),headers={'Content-Type':'application/json'})
        r=c.getresponse(); data=json.loads(r.read()); return data['tokens']
    finally:c.close()


def make_payload(port, lane, length, count):
    # Raw token IDs avoid relying on estimates of encoded lengths. Unique prefix per lane.
    prefix=tokens(port,f'Archive {lane:03d}. Read the following observations and continue the numbered list.\n')
    base=tokens(port,''.join(f'{i+lane*1000:04d}: report on {("rivers", "birds", "forests", "clouds", "fields")[i%5]} in region {(i*73+lane)%201}, sample {(i*133+125)%8790}.\n' for i in range(131)))
    suffix=tokens(port,'\nPlease write a list of 100 observations in the same style.\n1.')
    left=length-len(prefix)-len(suffix)
    if left<0 or not base: raise ValueError('insufficient prompt size')
    prompt=prefix+(base*(1+left//len(base)))[:left]+suffix
    assert len(prompt)==length
    return json.dumps({'prompt':prompt,'n_predict':count,'temperature':0,'stream':True,'ignore_eos':True,'cache_prompt':False,'return_progress':True,'seed':137+lane,'id_slot':lane},separators=(',',':')).encode()


def send(port,lane,payload,bar,deadline):
    info={'lane':lane}; c=HTTPConnection('127.0.0.1',port,timeout=deadline)
    bar.wait(timeout=20); start=time.monotonic();info['start']=start
    first=None; visible=0; final=None; latest=0
    try:
        c.request('POST','/completion',body=payload,headers={'Content-Type':'application/json','Accept':'text/event-stream'})
        r=c.getresponse();info['http']=r.status
        if r.status!=200: raise ValueError('HTTP '+str(r.status)+' '+r.read(320).decode('utf-8','replace'))
        for line in r:
            if not line.startswith(b'data:'):continue
            raw=line[5:].strip()
            if raw==b'[DONE]':break
            ev=json.loads(raw)
            if ev.get('error'):raise ValueError(str(ev['error'])[:250])
            dt=time.monotonic()-start
            if ev.get('content'):
                if first is None:first=dt
                visible+=len(ev['content'])
            if lane==0 and ev.get('progress') and dt-latest>=90:
                say('prefill lane 0',round(dt,1),str(ev['progress'])[:100]);latest=dt
            if ev.get('stop'):
                final=ev;break
        if not final:raise ValueError('missing stop event')
        t=final.get('timings',{})
        info.update(first_content_s=first,chars=visible,timings=t,slot=final.get('id_slot'),prompt_n=t.get('prompt_n'),cache_n=t.get('cache_n'),output_n=t.get('predicted_n'),truncated=final.get('truncated'),stop_type=final.get('stop_type'))
    except Exception as e:info['error']=str(e)[:420]
    finally:c.close();info['end']=time.monotonic()
    return info


def batch(port,n,size,count,deadline):
    payloads=[make_payload(port,lane,size,count) for lane in range(n)]
    bar=threading.Barrier(n)
    with ThreadPoolExecutor(n) as pool:
        fs=[pool.submit(send,port,lane,payloads[lane],bar,deadline) for lane in range(n)]
        rows=[f.result() for f in fs]
    start=min(v['start'] for v in rows); end=max(v['end'] for v in rows)
    for v in rows:
        v['start']-=start;v['end']-=start
        v['ok']=(v.get('http')==200 and v.get('prompt_n')==size and not v.get('cache_n') and v.get('output_n')==count and not v.get('truncated') and v.get('chars',0)>0)
    ok=[v for v in rows if v['ok']];duration=end-start
    result={'requested':n,'prompt_each':size,'output_each':count,'validated':len(ok),'distinct_slots':len({v.get('slot') for v in ok}),'elapsed_s':duration,'start_skew_s':max(v['start'] for v in rows),'tps_wall':count*len(ok)/duration,'requests':rows}
    if ok:
        result.update(first_content_median_s=statistics.median(v['first_content_s'] for v in ok),decode_per_lane_median=statistics.median(v['timings'].get('predicted_per_second',0) for v in ok),all_streams_overlap=max(v['first_content_s']+v['start'] for v in ok)<min(v['end'] for v in ok))
    return result


def main():
    ap=argparse.ArgumentParser();ap.add_argument('variant',choices=['Fit','MaxQ']);ap.add_argument('lanes',type=int,choices=(1,2,4,8,16,32));ap.add_argument('--pool',action='store_true');ap.add_argument('--probe-only',action='store_true');ap.add_argument('--budget',type=int,default=1800);ap.add_argument('--out',type=int,default=64);ap.add_argument('--margin',type=int,default=1)
    ap.add_argument('--load',choices=['mmap','none'],default='none');ap.add_argument('--ubatch',type=int,choices=[64,128,256,512],default=256)
    ap.add_argument('--cpu-head',action='store_true'); ap.add_argument('--kv',choices=['q8_0'],default='q8_0')
    ap.add_argument('--no-checkpoints',action='store_true')
    ap.add_argument('--probe-gen',type=int,default=32);args=ap.parse_args()
    if not args.probe_only:ap.error('This snapshot only includes the non-saturating probe. Use bench128.py or tune_solo.py for the recorded workloads.')
    n=args.lanes; total=CTX if args.pool else CTX*n; window=total//n
    assert total<=1048576 and 8<=args.out<=512 and 0<=args.margin<1024
    f=MODEL/f'{PREFIX}-{args.variant}.gguf';port=free_port()
    cfg=SimpleNamespace(load_mode=args.load,layers=99,ctx=total,slots=n,batch=512,ubatch=args.ubatch,unified=False)
    cmd=command(f,port,cfg)+['--cors-origins','localhost','--timeout',str(args.budget+120)]
    if args.cpu_head:cmd+=['-ot','^output\\.weight$=CPU']
    for which in ['-ctk','-ctv']:cmd[cmd.index(which)+1]=args.kv
    if args.no_checkpoints:cmd.extend(['--ctx-checkpoints','0'])
    name=time.strftime('%Y%m%d-%H%M%S')+f'-{args.variant}-256k-'+('pool' if args.pool else 'each')+str(n)
    d=ROOT/'runs'/name;d.mkdir();say('run',d.name)
    before=gpu(); ram,commit=memory();stage=['loading']; samples=[];done=threading.Event();guard={'pid':None,'deadline':None}; tick=[time.monotonic()]
    out={'settings':vars(args),'command':cmd,'window':window,'total':total,'initial_gpu':before,'available_mib':ram,'commit_available_mib':commit,'status':'starting'}
    dump(d/'status.json',out)
    theoretical=(13*total+39*n*min(window,((2048+cfg.ubatch+255)//256)*256))*(544 if args.kv=='q8_0' else 288)/1048576
    say('memory',ram,'commit',commit,'GPU',before,'KV estimate MiB',theoretical)
    if min(ram,commit)<8192 or before['free_mib']<9000 or before['util_pct']>55:raise RuntimeError('insufficient headroom for safe trial')
    def watch():
        while not done.is_set():
            try:
                v=gpu();a,b=memory();v.update(phase=stage[0],t=round(time.monotonic()-tick[0],2),free_ram=a,free_commit=b);samples.append(v)
                if guard['pid'] and (a<4096 or b<1280 or v['temp_c']>=86 or time.monotonic()>guard['deadline']):
                    why='test deadline' if time.monotonic()>guard['deadline'] else 'resource guard'
                    say(why,'stopping own server',guard['pid'],'RAM & commit',a,b);out['guard_stop']=why
                    # Only the server spawned by service() can have this PID while serving this port.
                    import os,signal
                    if guard['pid'] is not None:os.kill(guard['pid'],signal.SIGTERM)
                    break
            except Exception as exc:say('sampling',str(exc)[:90])
            done.wait(1.0)
    thread=threading.Thread(target=watch,daemon=True);thread.start()
    try:
        with service(cmd,port,d) as ready:
            guard.update(pid=ready['pid'],deadline=time.monotonic()+args.budget)
            out['ready']=ready;out['memory_ready_mib']=wddm(ready['pid']);say('WDDM MiB',out['memory_ready_mib'])
            if ready['slot_ctx']!=[window]*n:raise ValueError('unexpected window size')
            if out.get('guard_stop'):raise RuntimeError('insufficient resource margin')
            for label,k,inp,gen in [('probe',n,192,args.probe_gen),('filled',n,window-args.out-args.margin,args.out)]:
                if args.probe_only and label=='filled':break
                stage[0]=label;out['status']=label;dump(d/'status.json',out);say(label,k,inp,gen)
                b=batch(port,k,inp,gen,args.budget+20);dump(d/(label+'.json'),b)
                out[label]={key:value for key,value in b.items() if key!='requests'};say(out[label]);say('sample counts',[(r.get('slot'),r.get('prompt_n'),r.get('output_n'),r.get('error')) for r in b['requests'][:2]])
                out['memory_'+label+'_mib']=wddm(ready['pid']);dump(d/'status.json',out)
                if b['validated']!=n:raise RuntimeError('count, cache, response or truncation mismatch: '+label)
            guard['pid']=None
            out['status']='done'
    except Exception as e:
        out['status']='failed';out['error']=str(e)[:500];say('FAILED:',out['error']);raise
    finally:
        guard['pid']=None;done.set();thread.join(12);dump(d/'gpu.json',samples)
        out['gpu']={s:telemetry([v for v in samples if v['phase']==s]) for s in ('loading','probe','filled')};out['after']=gpu();dump(d/'status.json',out);say('finished',name,out['status'],out['gpu'])

if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf-8',errors='replace')
    main()
