"""Isolated, loopback-only MUSE speculative decoding comparisons under identical inputs. No persistent model settings."""
import argparse, sys, json, time, threading, re, statistics, subprocess, hashlib
from types import SimpleNamespace
from unittest.mock import patch
from http.client import HTTPConnection
from benchmark import ROOT,MODEL,PREFIX,command,service,free_port,gpu,dump,say,telemetry
from ctx256 import memory,wddm
from load_client import request_body,wave,stats
from window32 import overlap
from draft_muse import DRAFT,INFO

TRIALS={
    'short':[('prose',1),('code',1),('prose',4)],
    'scale':[('prose',1),('code',1),('prose',4),('prose',16),('prose',40)],
    'top':[('prose',16),('prose',40)],
    'low':[('prose',1),('code',1)],
    'check':[('prose',1),('code',1),('prose',2)]}


def code_body(label,lane,limit):
    b=request_body(label,lane,limit)
    b['messages'][0]['content']=f'{label}-{lane:02d}. Write a complete, runnable, strictly typed Python module for tracking a personal library. Include dataclasses for Author, Book, Loan and Member, plus a Library class with add, remove, borrow, return, search and overdue methods. Add docstrings and at least six unittest tests. Respond with Python source, no introductory prose.'
    return b


def draft_counters(port):
    c=HTTPConnection('127.0.0.1',port,timeout=5)
    try:
        c.request('GET','/metrics');r=c.getresponse();text=r.read(2**20).decode('utf8','replace')
        result={}
        for line in text.splitlines():
            if line.startswith('#') or not re.search('speculat|draft|tokens_predicted|tokens_generated|prompt_tokens',line,re.I):continue
            parts=line.split()
            if len(parts)==2:
                try:result[parts[0]]=float(parts[1])
                except ValueError:pass
        return result
    except Exception as e:
        say('No metrics from server',str(e)[:125]);return {}
    finally:c.close()


def make_cmd(args,port):
    cfg=SimpleNamespace(load_mode=args.load,layers=99,ctx=args.ctx,slots=args.slots,batch=512,ubatch=args.ub,unified=True)
    cmd=command(MODEL/f'{PREFIX}-Fit.gguf',port,cfg)+['--kv-unified-per-slot',str(args.ctx),'--cors-origins','localhost','--ctx-checkpoints','0']
    if args.cpu_head:cmd+=['-ot',r'^output\.weight$=CPU']
    if args.ffn:cmd+=['--n-cpu-ffn',str(args.ffn)]
    if args.mode=='ngram':
        cmd+=['--spec-type','ngram-mod','--spec-ngram-mod-n-match','8','--spec-ngram-mod-n-min','3','--spec-ngram-mod-n-max','8']
    elif args.mode=='ngram-default':
        cmd+=['--spec-type','ngram-mod']
    elif args.mode=='ngram-bound':
        cmd+=['--spec-type','ngram-mod','--spec-ngram-mod-n-match','24','--spec-ngram-mod-n-min','3','--spec-ngram-mod-n-max','8']
    elif args.mode=='dflash':
        rec=json.loads(INFO.read_bytes());src=rec['source']
        if not rec['verified'] or not DRAFT.is_file() or DRAFT.stat().st_size!=src['size']:raise ValueError('Expected the verified Muse drafter')
        cmd+=['--spec-type','draft-dflash2','-md',str(DRAFT),'--spec-draft-n-max',str(args.width),'-ctkd','q8_0','-ctvd','q8_0','-ngld',str(args.ngld),'--spec-draft-n-ubatch',str(args.dub)]
        if args.ngld==0:cmd+=['--spec-draft-device','none']
    else:cmd+=['--spec-type','none']
    return cmd


def schedule(args):
    tasks=TRIALS[args.plan]
    if args.slots<max(n for _,n in tasks) or args.slots*(args.tokens+245)>args.ctx:raise ValueError('inadequate capacity')
    start_gpu=gpu();ram,commit=memory()
    if start_gpu['free_mib']<9800 or start_gpu['util_pct']>55 or ram<10240 or commit<(13700 if args.load=='none' else 12400):raise RuntimeError('not enough free memory at start')
    port=free_port();cmd=make_cmd(args,port)
    folder=ROOT/'runs'/(time.strftime('%Y%m%d-%H%M%S')+f'-spec-{args.plan}-{args.mode}-{args.slots}s')
    folder.mkdir();say('directory',folder.name,'RAM/commit',ram,commit,'GPU',start_gpu['free_mib'])
    meta={'config':vars(args),'server_cmd':cmd,'initial':{'gpu':start_gpu,'ram':ram,'commit':commit},'stage':'starting','start':time.strftime('%Y-%m-%dT%H:%M:%S%z')}
    dump(folder/'manifest.json',meta);stop=threading.Event();frames=[];phase=['load'];batches=[];table=[]
    def watch():
        while not stop.is_set():
            try:
                a,b=memory();frames.append(dict(gpu(),stage=phase[0],time=time.time(),free_ram=a,free_commit=b))
            except Exception:pass
            stop.wait(.8)
    def check():
        a,b=memory()
        if a<4096 or b<1280 or (frames and frames[-1]['temp_c']>=86): raise RuntimeError(f'safety stop before next batch: RAM {a}, commit {b}')
    t=threading.Thread(target=watch,daemon=True);t.start()
    try:
        with service(cmd,port,folder) as ready:
            if ready['slot_ctx']!=[args.ctx]*args.slots:raise RuntimeError('runtime slot layout mismatch')
            meta['wddm_loaded']=wddm(ready['pid']);say('WDDM',meta['wddm_loaded'],'free',memory());check()
            phase[0]='warmup';w=wave(port,1,'warmup',48,90);dump(folder/'warmup.json',w)
            if w['success']!=1:raise RuntimeError('warmup failed '+str(w['requests'][0].get('error')))
            warm_tps=w['requests'][0]['timings'].get('predicted_per_second',w['tps']);say('warmup decode',round(warm_tps,2),'TPS',draft_counters(port));check()
            meta['wddm_warm']=wddm(ready['pid']);meta['stage']='measuring';dump(folder/'manifest.json',meta)
            if warm_tps<args.warm_cutoff:raise RuntimeError('warmup too slow, preserving warmup only')
            for task,n in tasks:
                phase[0]=f'{task}-{n}';col=[]
                for rep in range(1,args.repeats+1):
                    check();label=('c' if task=='prose' else 'py')+f'{n:02}-r{rep:02}'
                    pre=draft_counters(port);ofs=(folder/'server.log').stat().st_size
                    with patch('load_client.request_body',code_body if task=='code' else request_body):
                        w=wave(port,n,label,args.tokens,180)
                    post=draft_counters(port);end=(folder/'server.log').stat().st_size
                    w.update(case=task,metric_before=pre,metric_after=post,log_offsets=[ofs,end]);dump(folder/(label+'.json'),w)
                    if w['success']!=n:raise RuntimeError('stream failed '+label+': '+str([r.get('error') for r in w['requests'] if not r['ok']][:2]))
                    if not all(r['usage']['completion_tokens']==r['output_tokens']==r['timings']['predicted_n'] for r in w['requests']):raise RuntimeError('server count mismatch')
                    col.append(w);batches.append(w)
                    say(label,'tokens',w['total_output'],'TPS',round(w['tps'],2),'visible',w['answer_count'],'of',n,'delta', {k:round(post[k]-v,3) for k,v in pre.items() if k in post and 'draft' in k})
                    if w['tps']<5 and args.mode=='dflash':break
                m=stats(col);m.update(case=task,round_tps=[w['tps'] for w in col],common_text_s=min(overlap(w)[1] for w in col),cached=sum(r['timings'].get('cache_n',0) for w in col for r in w['requests']))
                m.update(telemetry([v for v in frames if v['stage']==phase[0]]));table.append(m);dump(folder/'summary.json',table)
                say(task,n,'=> total',round(m['pooled_tps'],2),'user',round(m['mean_user_tps'],2),'median decode',m['median_server_decode_tps'],'free',memory())
                if m['pooled_tps']<5:raise RuntimeError('stop after slow batch')
            meta['wddm_end']=wddm(ready['pid']);meta['stage']='complete'
    except Exception as exc:
        meta['stage']='stopped';meta['error']=str(exc)[:400];raise
    finally:
        stop.set();t.join(timeout=12);dump(folder/'gpu.json',frames)
        meta.update(end=time.strftime('%Y-%m-%dT%H:%M:%S%z'),samples=telemetry(frames),gpu_after=gpu());dump(folder/'manifest.json',meta)
        say('done',folder.name,meta['stage'],meta.get('error',''))
    return folder

if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf8',errors='replace')
    p=argparse.ArgumentParser();p.add_argument('mode',choices=['off','ngram','ngram-default','ngram-bound','dflash']);p.add_argument('--plan',choices=list(TRIALS),default='short');p.add_argument('--slots',type=int,default=4);p.add_argument('--ctx',type=int,default=4096);p.add_argument('--ub',type=int,default=128);p.add_argument('--dub',type=int,default=64);p.add_argument('--load',choices=['mmap','none'],default='mmap');p.add_argument('--width',type=int,default=7);p.add_argument('--ngld',type=int,default=99);p.add_argument('--ffn',type=int,default=0);p.add_argument('--cpu-head',action='store_true');p.add_argument('--repeats',type=int,default=2);p.add_argument('--tokens',type=int,default=512);p.add_argument('--warm-cutoff',type=float,default=0)
    a=p.parse_args();assert 1<=a.slots<=40 and 2048<=a.ctx<=32768 and 1<=a.width<=15 and 0<=a.ffn<=6 and 1<=a.repeats<=3 and 128<=a.tokens<=512
    schedule(a)
