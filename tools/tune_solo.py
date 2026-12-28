"""Same 256K/no reuse, XHigh chat tests as SOLO, varying only the stated parameters.
One process at a time, using local CUDA llama.cpp. Each invocation makes a separate run directory.
"""
import argparse,sys,time,threading,json,statistics,hashlib,os,re
from benchmark import service,free_port,say,dump,get,gpu,telemetry
from ctx256 import memory,wddm
from bench_solo256 import make,request
from mm256 import available,verify_template
from mm256_pilot import body
from solo_max import config,ROOT,CTX


def prepare(port,case):
    if case in ('fresh_cn','fresh_code'):
        b,_,_=make('prose',port);b['max_tokens']=8192
        b['messages'][0]['content']=('用中文写一段约180字的散文，描写雨停后刚开门的书店，不要标题，不要分析，直接给正文。' if case=='fresh_cn' else 'Write Python only: implement run_lengths(text: str) returning consecutive (character, count) pairs. Include a docstring, type hints and two example assertions.')
        return b,None,None
    if case in ('back','edge','above','unlimited'):
        b,e,sha=make('math',port)
        if case=='edge':b['max_tokens']=32768-512-182
        if case=='above':b['max_tokens']=32768-512-182+1
        if case=='unlimited':b.pop('max_tokens')
        return b,e,sha
    if case in ('card','switch'):
        expected,sha,b=body(0,1 if case=='card' else 0,2048);b.pop('id_slot');b['cache_prompt']=False
        return b,expected,sha
    if case in ('fixed','fixed2','fixed3','code','prose','math','lookup','long'):return make(case,port)
    prompts={'q1':('计算 37×6 减去 19 的结果，只回答十进制整数。','203'),
             'q2':('The three labels H, K, and M are sorted by date. M is before H, and K comes after H. Which label is in the middle? Return only its letter.','H'),
             'q3':('A crate contains 84 apples. A quarter were eaten; six new apples were added. How many now? Reply with the number alone.','69'),
             'q4':('Evaluate Python: sum(x*x for x in [2,3,5]). Output the integer alone.','38'),
             'q5':('A hike starts at 09:20 and lasts 95 minutes. State the end time only in HH:MM format.','10:55'),
             'q6':('选择最大值：7.12，7.8，7.09。只返回原数字。','7.8'),
             'q7':('Which date immediately follows 2024-02-28? Return YYYY-MM-DD only.','2024-02-29'),
             'q8':('库位 C4=铅笔，K2=胶带，T9=便笺。胶带的库位？只返回库位编号。','K2')}
    b,_,_=make('math',port);msg,answer=prompts[case];b['messages'][0]['content']=msg;b['max_tokens']=3072;return b,answer,None


def run(args):
    port=free_port();cfg={k:getattr(args,k) for k in ['device','t','tb','pin','draft','ub','load','poll','no_op','match','draft_min']}
    cmd=config(port,**cfg);state=available()
    os.environ.pop('MUSE_GPU_GLOBALS',None);os.environ.pop('MUSE_BOUND_KV',None)
    if args.bound:
        if args.device!='ramkv' or args.split is not None:raise ValueError('Use --bound alone')
        os.environ['MUSE_BOUND_KV']='1';cfg['bound']=True
        os.environ['PATH']=str(ROOT/'runtime'/'llama-b13581-cuda13.5')+os.pathsep+os.environ['PATH']
        cmd[0]=str(ROOT/'runtime'/'muse-max1-b13581'/'llama-server.exe')
    if args.split is not None:
        if args.device!='ramkv' or not -1<=args.split<=13:raise ValueError('invalid hybrid plan')
        cfg['split']=args.split
        engine=ROOT/'runtime'/'muse-max1-b13581'/'llama-server.exe'
        os.environ['PATH']=str((ROOT/'runtime'/'llama-b13581-cuda13.5'))+os.pathsep+os.environ['PATH']
        if args.split>=0:os.environ['MUSE_GPU_GLOBALS']=str(args.split)
        cmd[0]=str(engine)
    if state['free_ram_mib']<11500 or state['free_commit_mib']<22000 or state['gpu']['temp_c']>=85 or state['gpu']['util_pct']>65:raise RuntimeError('Unsafe launch conditions: '+str(state))
    build_tag=args.device if args.split is None else 'split'+str(args.split)
    if args.bound:build_tag='bound'
    name=time.strftime('%Y%m%d-%H%M%S')+f'-smax-{build_tag}-t{args.t}b{args.tb}-{args.pin}-d{args.draft}-{args.plan}';d=ROOT/'runs'/name;d.mkdir();say('OUTPUT',name,'free',state)
    m={'configuration':cfg,'command':cmd,'plan':args.plan,'initial':state,'state':'starting'};dump(d/'manifest.json',m)
    stage=['boot'];frames=[];stop=threading.Event();summary=[]
    def monitor():
        while not stop.is_set():
            try:
                r,c=memory();frames.append(dict(gpu(),phase=stage[0],ram=r,commit=c,stamp=time.time()))
            except Exception:pass
            stop.wait(1.5)
    th=threading.Thread(target=monitor,daemon=True);th.start()
    try:
        with service(cmd,port,d) as ready:
            assert ready['slot_count']==1 and ready['slot_ctx']==[CTX]
            m.update(state='running',wddm=wddm(ready['pid']),template=verify_template(port),modalities=get(port,'/props')['modalities']);dump(d/'manifest.json',m)
            assert m['modalities']['vision'] and [m['template'][k]['strength'] for k in ('default','high','xhigh')]==[512,256,512]
            if args.split is not None and args.split>=0:
                logs=(d/'server.log').read_text(encoding='utf-8',errors='replace')
                seen=re.findall(r'MUSE_SPLIT il=(\d+) kind=(\w+) device=(\w+)',logs)
                assert len({i for i,k,dev in seen})==52 and len({i for i,k,dev in seen if k=='swa' and dev=='CUDA0'})==39 and len({i for i,k,dev in seen if k=='global' and dev=='CUDA0'})==args.split and len({i for i,k,dev in seen if k=='global' and dev=='CPU'})==13-args.split,seen[:4]
                say('SPLIT VERIFIED: SWA=39 CUDA, global GPU',args.split,'global CPU',13-args.split)
            fixed=['fixed','fixed2','fixed3'];complete=['math','lookup','prose','code'];checks=['q'+str(j) for j in range(1,9)]+['card','switch']
            phases={'screen':fixed,'full':fixed+complete,'verify':checks,'check':complete+checks,'all':fixed+complete+checks+['long'],'long':['long'],'valid':fixed+complete+['long'],'qa':checks+['long'],'fresh':complete+['long']}[args.plan]
            if args.bound and args.plan=='all':phases+=['back','edge','above','unlimited']
            if args.extra:phases+=['fresh_cn','fresh_code']
            for case in phases:
                stage[0]='prepare';ra,co=memory()
                if ra<4096 or co<1280 or gpu()['temp_c']>=85:raise RuntimeError(f'memory/temperature cutoff {ra} {co}')
                b,e,sha=prepare(port,case);assert b['reasoning_effort']=='xhigh' and b['cache_prompt'] is False
                stage[0]=case;row=request(port,case,b,e,sha);stage[0]='idle'
                sample=[s for s in frames if s['phase']==case];row['samples']=telemetry(sample)
                if sample:row['samples'].update(min_ram=min(x['ram'] for x in sample),min_commit=min(x['commit'] for x in sample),mean_gpu_w=statistics.mean(x['watts'] for x in sample))
                dump(d/(case+'.json'),row);summary.append(row);dump(d/'summary.json',summary);t=row['timings']
                say(case,'in/out',t['prompt_n'],t['predicted_n'],'TPS %.2f decode %.2f TTFT %.2f wall %.2f'%(row['tps'],t['predicted_per_second'],row['first_s'],row['seconds']),'visible',round(row['answer_s'],2) if row['answer_s'] else None,'chars',row['visible_chars'],row['finish'],'correct',row['correct'],'draft',t.get('draft_n_accepted',0),t.get('draft_n',0))
                if case=='fixed' and row['tps']<8:m['early_stop']='slow';break
            m['state']='complete' if len(phases)==len(summary) else 'partial';m['end_wddm']=wddm(ready['pid'])
    except Exception as exc:m.update(state='stopped',error=str(exc)[:450]);raise
    finally:
        stop.set();th.join(12);m.update(samples=telemetry(frames),after=available());dump(d/'gpu.json',frames);dump(d/'manifest.json',m);say('CLOSED',name,m['state'])

if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf8',errors='replace');p=argparse.ArgumentParser();p.add_argument('--bound',action='store_true');p.add_argument('--extra',action='store_true');p.add_argument('--split',type=int);p.add_argument('--device',default='ramkv');p.add_argument('--plan',choices=['screen','full','verify','check','all','long','valid','qa','fresh'],default='screen');p.add_argument('--pin',default='none');p.add_argument('--load',default='none');p.add_argument('--no-op',action='store_true')
    for key,num in [('t',6),('tb',6),('draft',4),('ub',128),('poll',50),('match',24),('draft-min',3)]:p.add_argument('--'+key,default=num,type=int)
    run(p.parse_args())
