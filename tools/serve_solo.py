"""Windows, one lane. Keep per-generation KV only, no prompt or idle-slot caches."""
import argparse, subprocess, sys, socket, time
from pathlib import Path
from benchmark import get,local_env,close_proc
from solo256 import ROOT,command_for
from mm256 import verify_template,available
MODES={'solo':('ramkv',4,128,262144),'long':('reserve',4,64,262144),'short32':('full',4,128,32768)}

def main():
    p=argparse.ArgumentParser();p.add_argument('mode',nargs='?',default='solo',choices=tuple(MODES));p.add_argument('--check',action='store_true');p.add_argument('--port',type=int,default=18080);a=p.parse_args()
    cmd=command_for(a.port,*MODES[a.mode]);assert Path(cmd[0]).is_file()
    print(subprocess.list2cmdline(cmd),flush=True)
    if a.check:return 0
    state=available()
    if state['free_ram_mib']<11500 or state['free_commit_mib']<22000 or state['gpu']['temp_c']>=85:p.error('Insufficient RAM/commit or high GPU temperature; close other workloads first.')
    with socket.socket() as s:s.bind(('127.0.0.1',a.port))
    env=local_env();env.pop('MTMD_BACKEND_DEVICE',None)
    proc=subprocess.Popen(cmd,cwd=ROOT,env=env,stdin=subprocess.DEVNULL)
    try:
        start=time.monotonic()
        while time.monotonic()-start<1800:
            if proc.poll() is not None:raise RuntimeError('Server failed to start')
            try:ready=(get(a.port,'/health') or {}).get('status')=='ok'
            except (OSError,ValueError):ready=False
            if ready:break
            time.sleep(1)
        else:raise RuntimeError('Readiness timeout')
        if [x['n_ctx'] for x in get(a.port,'/slots')]!=[MODES[a.mode][-1]] or not get(a.port,'/props')['modalities']['vision'] or verify_template(a.port)['default']['strength']!=512:raise RuntimeError('Profile verification failed')
        print(f'READY: http://127.0.0.1:{a.port}/v1 | muse-local | one slot | {a.mode} | XHigh | Ctrl+C stops server',flush=True)
        return proc.wait()
    except KeyboardInterrupt:return 130
    finally:close_proc(proc)
if __name__=='__main__':sys.exit(main())
