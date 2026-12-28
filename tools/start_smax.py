"""Start one 256K Muse slot on loopback. Never silently change layout, model, vision, KV or effort."""
import argparse,sys,os,socket,subprocess,time
from pathlib import Path
from benchmark import local_env,close_proc,get
from mm256 import verify_template,available
from solo_max import ROOT,CTX,config
from setup_cuda import DEST

BASE=dict(device='ramkv',t=4,tb=6,ub=256,poll=100,draft=8)
MODES={'max':(dict(device='ramkv',t=6,tb=6,ub=128,poll=50,draft=4),True),
       'stock':(BASE,False),'long':(dict(device='reserve',ub=64,draft=4),False)}

def launch_plan(profile,port):
    opts,bound=MODES[profile]
    args=config(port,**opts);env=local_env();env.pop('MTMD_BACKEND_DEVICE',None);env.pop('MUSE_GPU_GLOBALS',None)
    env.pop('MUSE_BOUND_KV',None)
    if bound:
        args[0]=str(ROOT/'runtime'/'muse-max1-b13581'/'llama-server.exe')
        env['PATH']=str(DEST)+os.pathsep+env['PATH'];env['MUSE_BOUND_KV']='1'
    if not Path(args[0]).is_file():raise FileNotFoundError(args[0])
    return args,env


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('profile',nargs='?',choices=tuple(MODES),default='max');parser.add_argument('--port',type=int,default=18080);parser.add_argument('--check',action='store_true');a=parser.parse_args()
    if not 1024<=a.port<=65535:parser.error('Invalid port')
    cmd,env=launch_plan(a.profile,a.port)
    print('MUSE SOLO MAX | 256K | XHigh | Q8 KV | vision | '+a.profile,flush=True)
    print('MUSE_BOUND_KV='+env.get('MUSE_BOUND_KV','off'),flush=True);print(subprocess.list2cmdline(cmd),flush=True)
    if a.profile=='max':print('For GPU fast path: explicit max_tokens and tokenized input + output limit <= 32256. Otherwise full 256K.',flush=True)
    if a.check:return 0
    state=available()
    if state['free_ram_mib']<11500 or state['free_commit_mib']<22000 or state['gpu']['temp_c']>=85:parser.error('Not enough RAM/commit or high GPU temperature. No other profile was started.')
    try:
        with socket.socket() as s:s.bind(('127.0.0.1',a.port))
    except OSError:parser.error('Port busy: close the existing service or choose --port.')
    print('Loading local weights, usually several minutes. Press Ctrl+C to close.',flush=True)
    proc=subprocess.Popen(cmd,cwd=ROOT,env=env,stdin=subprocess.DEVNULL)
    try:
        start=time.monotonic()
        while time.monotonic()-start<1800:
            if proc.poll() is not None:raise RuntimeError('Engine exited before readiness: '+str(proc.returncode))
            try:ready=(get(a.port,'/health') or {}).get('status')=='ok'
            except (OSError,ValueError):ready=False
            if ready:break
            time.sleep(1)
        else:raise RuntimeError('Readiness deadline exceeded')
        if [x['n_ctx'] for x in get(a.port,'/slots')]!=[CTX] or not get(a.port,'/props')['modalities']['vision']:raise RuntimeError('Context / vision validation failed')
        marks=verify_template(a.port)
        if [marks[k]['strength'] for k in ('default','high','xhigh')]!=[512,256,512]:raise RuntimeError('Template validation failed')
        print(f'READY: http://127.0.0.1:{a.port}/v1 | muse-local | one slot | 262144 | Ctrl+C to stop',flush=True)
        return proc.wait()
    except KeyboardInterrupt:return 130
    finally:close_proc(proc)
if __name__=='__main__':sys.exit(main())
