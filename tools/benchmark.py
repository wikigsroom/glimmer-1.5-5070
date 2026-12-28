"""Benchmark one local Smart-12GB GGUF on Windows. Loopback only. No remote inference."""
from setup_cuda import DEST
from sources import ROOT,MODEL
from pull import HASHES,REV,PREFIX,dig
from load_client import wave,stats
from pathlib import Path
import subprocess as sp
import socket, time, os, argparse, json, statistics, csv, re, sys, threading
from http.client import HTTPConnection
from contextlib import contextmanager

# Fresh runs are separate from the immutable evidence tree.
(ROOT/'runs').mkdir(exist_ok=True)


def say(*args):print(time.strftime('%H:%M:%S'),*args,flush=True)

def dump(path,x):
    path.write_text(json.dumps(x,ensure_ascii=False,indent=2),encoding='utf-8')

def gpu():
    out=sp.check_output(['nvidia-smi.exe','--id=0','--query-gpu=memory.used,memory.free,utilization.gpu,temperature.gpu,power.draw,clocks.current.sm','--format=csv,noheader,nounits'],timeout=10)
    vals=[float(v) for v in out.decode().strip().split(',')]
    return dict(zip(('used_mib','free_mib','util_pct','temp_c','watts','clock_mhz'),vals,strict=True))


def get(port,path):
    conn=HTTPConnection('127.0.0.1',port,timeout=4)
    try:
        conn.request('GET',path); r=conn.getresponse(); data=r.read(2**20)
        if r.status!=200:return None
        return json.loads(data)
    finally:conn.close()


def monitor(event,frames,stage):
    while not event.is_set():
        try:frames.append(dict(unix_time=time.time(),stage=stage[0],**gpu()))
        except Exception as e:say('telemetry skipped:',str(e)[:100])
        event.wait(.65)


def telemetry(frames):
    if not frames:return {}
    return dict(samples=len(frames),peak_vram_mib=max(f['used_mib'] for f in frames),min_free_mib=min(f['free_mib'] for f in frames),
                avg_gpu_pct=statistics.mean(f['util_pct'] for f in frames),peak_watts=max(f['watts'] for f in frames),max_temp_c=max(f['temp_c'] for f in frames))


def close_proc(proc):
    if proc.poll() is None:
        proc.terminate()
        try:proc.wait(timeout=12)
        except sp.TimeoutExpired:proc.kill();proc.wait(timeout=10)


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1',0)); return s.getsockname()[1]


def local_env():
    env=dict(os.environ)
    for folder in ('gpu-cache','llama-cache','hf-cache'):(ROOT/'runtime'/folder).mkdir(exist_ok=True,parents=True)
    for key in tuple(env):
        if key.startswith(('LLAMA_ARG_','HF_TOKEN','GGML_')):env.pop(key)
    env.update(HF_HUB_OFFLINE='1',CUDA_VISIBLE_DEVICES='0',CUDA_CACHE_PATH=str(ROOT/'runtime'/'gpu-cache'),LLAMA_CACHE=str(ROOT/'runtime'/'llama-cache'),NO_PROXY='localhost,127.0.0.1',HF_HOME=str(ROOT/'runtime'/'hf-cache'))
    return env


def command(file, port, cfg):
    return [str(DEST/'llama-server.exe'),'-m',str(file),'-a','muse-local','--offline','--host','127.0.0.1','--port',str(port),'--no-ui',
            '--device','CUDA0','--load-mode',cfg.load_mode,'-lv','4','-ngl',str(cfg.layers),'-fit','off','-t','6','-np',str(cfg.slots),'-c',str(cfg.ctx),'-b',str(cfg.batch),'-ub',str(cfg.ubatch),
            '-fa','on','-ctk','q8_0','-ctv','q8_0','--jinja','--reasoning-effort','low','--cont-batching','--no-cache-prompt','--cache-ram','0','--no-context-shift','--metrics','--slots','--perf',
            '--kv-unified' if cfg.unified else '--no-kv-unified']


@contextmanager
def service(cmd,port,dir):
    with (dir/'server.log').open('xb') as lg:
        t0=time.monotonic(); proc=sp.Popen(cmd,cwd=ROOT,env=local_env(),stdout=lg,stderr=sp.STDOUT,stdin=sp.DEVNULL)
        say('llama-server pid',proc.pid,'on 127.0.0.1:',port)
        try:
            while time.monotonic()-t0<1200:
                if proc.poll() is not None:raise RuntimeError(f'server exited {proc.returncode}, see server.log')
                try:
                    health=get(port,'/health')
                    if health and health.get('status')=='ok':break
                except (OSError,ValueError):pass
                time.sleep(1.0)
            else:raise RuntimeError('server readiness deadline')
            if proc.poll() is not None:raise RuntimeError('server stopped at startup')
            slots=get(port,'/slots')
            if not isinstance(slots,list):raise RuntimeError('could not confirm available server slots')
            info={'load_s':time.monotonic()-t0,'pid':proc.pid,'slot_count':len(slots),'slot_ctx':[s.get('n_ctx') for s in slots],'gpu':gpu()}
            say('ready',info); dump(dir/'ready.json',info)
            yield info
        finally:
            close_proc(proc);say('server closed, exit',proc.returncode)


def bench(file,dir,cfg):
    cmd=[str(DEST/'llama-bench.exe'),'-m',str(file),'--offline','-ngl',str(cfg.layers),'--load-mode',cfg.load_mode,'-p','512','-n','128','-r','3','-fa','on','-t','6','-ctk','q8_0','-ctv','q8_0','-b','512','-ub','256','-o','json']
    dump(dir/'micro_cmd.json',cmd)
    with (dir/'micro_out.json').open('xb') as out, (dir/'micro.log').open('xb') as err:
        p=sp.run(cmd,stdout=out,stderr=err,env=local_env(),cwd=ROOT,timeout=1200,stdin=sp.DEVNULL)
    if p.returncode:raise RuntimeError(f'llama-bench exit {p.returncode}')
    rows=json.loads((dir/'micro_out.json').read_bytes())
    for row in rows:say('micro',row.get('n_prompt'),row.get('n_gen'),row.get('avg_ts'),'t/s')
    return rows


def run(cfg):
    file=MODEL/f'{PREFIX}-{cfg.model}.gguf'
    if not file.is_file():raise FileNotFoundError(file)
    if cfg.verify and dig(file)!=HASHES[cfg.model]:raise ValueError('Weight hash mismatch')
    name=time.strftime('%Y%m%d-%H%M%S')+'-'+cfg.model+'-'+cfg.label
    folder=ROOT/'runs'/name; folder.mkdir(exist_ok=False)
    say('output',folder)
    port=free_port(); cmd=command(file,port,cfg)
    initial=gpu(); say('GPU before',initial)
    manifest={'model':cfg.model,'revision':REV,'weight_sha256':HASHES[cfg.model],'initial_gpu':initial,'timestamp':time.strftime('%Y-%m-%dT%H:%M:%S%z'),
              'config':vars(cfg),'server_cmd':cmd,'version':'b13581, 50283ac0e, Windows CUDA 13.5','stage':'started'}
    dump(folder/'manifest.json',manifest)
    stop=threading.Event(); frames=[]; stage=['init']; thread=threading.Thread(target=monitor,args=(stop,frames,stage),daemon=True)
    thread.start(); summary=[]
    try:
        if cfg.micro:
            stage[0]='micro'
            try:bench(file,folder,cfg)
            except Exception as ex:
                say('micro failed:',ex);manifest['micro_error']=str(ex)
                if cfg.micro_only:raise
        if not cfg.micro_only:
            stage[0]='load'
            with service(cmd,port,folder) as ready:
                if ready['slot_count']!=cfg.slots:raise RuntimeError('unexpected slot count')
                stage[0]='warmup'; w=wave(port,1,'warmup',32,90); dump(folder/'warmup.json',w)
                if w['success']!=1:raise RuntimeError(f'warmup error: {w["requests"][0].get("error")}')
                say('warmup TPS',round(w['tps'],2),'first',round(w['median_ttft_s'],3))
                if w['tps']<cfg.min_warm:
                    raise RuntimeError('slow warmup: '+str(w['tps']))
                for n in cfg.levels:
                    rows=[]; stage[0]=f'c{n}'
                    for repeat in range(1,cfg.repeats+1):
                        label=f'c{n:02}-r{repeat:02}'
                        w=wave(port,n,label,cfg.tokens,cfg.timeout);dump(folder/(label+'.json'),w);rows.append(w)
                        say(cfg.model,label,f"{w['success']}/{n} {w['total_output']} tokens in {w['elapsed_s']:.3f}s -> {w['tps']:.2f} TPS; first {w.get('median_ttft_s',-1):.3f}s; answer {w.get('answer_count',0)}/{n}")
                        if w['success']!=n:raise RuntimeError('incomplete wave, see '+label+'.json')
                        if w['tps']<cfg.min_tps:raise RuntimeError('low TPS stop; inspect placement and logs')
                        if frames and frames[-1]['temp_c']>=86:raise RuntimeError('GPU thermal safety stop')
                    m=stats(rows);m.update(telemetry([f for f in frames if f['stage']==stage[0]]));summary.append(m)
                    dump(folder/'summary.json',summary)
                    say('aggregate',n,round(m['pooled_tps'],2),'TPS; mean user',round(m['mean_user_tps'],2),'TPS; peak VRAM',m.get('peak_vram_mib'))
        manifest['stage']='complete'
    except BaseException as e:
        manifest['stage']='failed'; manifest['error']=str(e); raise
    finally:
        stop.set();thread.join(timeout=12);dump(folder/'gpu.json',frames)
        manifest['telemetry']=telemetry(frames);manifest['finish']=time.strftime('%Y-%m-%dT%H:%M:%S%z');dump(folder/'manifest.json',manifest)
        log=folder/'server.log'
        if log.exists():
            lines=log.read_bytes().decode('utf-8','replace').splitlines()
            for s in [s for s in lines if re.search(r'offloaded \d+/|CUDA0 model buffer|CUDA0 .*buffer size|CPU_Mapped model buffer|cudaMalloc failed|out of memory|error loading model',s,re.I)][:14]:say(s.strip()[:220])
        say('stage',manifest['stage'],'results',folder.name)
    return folder


def parse():
    p=argparse.ArgumentParser();p.add_argument('model',choices=['Fit','MaxQ']);p.add_argument('--label',default='test')
    p.add_argument('--slots',type=int,default=8);p.add_argument('--ctx',type=int,default=8192);p.add_argument('--batch',type=int,default=512);p.add_argument('--ubatch',type=int,default=128)
    p.add_argument('--levels',type=int,nargs='+',default=[1,2,4,8]);p.add_argument('--repeats',type=int,default=3);p.add_argument('--tokens',type=int,default=128)
    p.add_argument('--timeout',type=int,default=120);p.add_argument('--min-warm',type=float,default=0);p.add_argument('--min-tps',type=float,default=0)
    p.add_argument('--layers',type=int,default=99);p.add_argument('--micro',action='store_true');p.add_argument('--micro-only',action='store_true')
    p.add_argument('--unified',action='store_true');p.add_argument('--verify',action='store_true')
    p.add_argument('--load-mode',choices=['mmap','none','auto'],default='mmap')
    a=p.parse_args()
    if a.micro_only:a.micro=True
    if not re.fullmatch('[a-zA-Z0-9-]+',a.label) or not 1<=min(a.levels)<=max(a.levels)<=a.slots<=64 or not 1<=a.repeats<=10 or not 1<=a.tokens<=2048 or a.ctx//a.slots < (a.tokens+160):p.error('check benchmark sizing/label')
    return a

if __name__=='__main__':run(parse())
