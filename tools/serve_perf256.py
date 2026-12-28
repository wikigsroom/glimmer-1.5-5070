"""Native MUSE performance client. No VRAM-based mode switching; no network downloads."""
from argparse import ArgumentParser
from pathlib import Path
import socket
import subprocess
import sys
import time
from benchmark import ROOT, local_env, service, free_port, close_proc, get, dump
from perf256 import available, build_perf
from serve256 import inspect_service

# Every profile has a matching 256K image + text benchmark; no silent fallback.
PROFILES = {
    'perf': ('base', True, 4),
    'repeat': ('base', True, 8),
    'reason': ('base', False, 8),
    'gpu': ('ffn16', True, 8),
}


def command_for(profile, port):
    layout, ng, draft = PROFILES[profile]
    cmd = build_perf(port, layout=layout, ub=128, ng=ng, slots=4,
                     cache=4096, load='none', draft=draft)
    if not Path(cmd[0]).is_file():
        raise FileNotFoundError(cmd[0])
    return cmd


def verify_live(port):
    marks = inspect_service(port, 4)
    return {k:v['strength'] for k,v in marks.items()}


def smoke(cmd, port, profile):
    from mm256_pilot import body, wave
    name = time.strftime('%Y%m%d-%H%M%S')+'-perf256-live-'+profile
    d=ROOT/'runs'/name
    d.mkdir()
    meta={'profile':profile, 'command':cmd,'passed':False}
    try:
        with service(cmd,port,d) as ready:
            meta['strengths']=verify_live(port)
            meta['slot_ctx']=ready['slot_ctx']
            for idx in (0,1):
                request=body(0,idx,2048)
                request[2].pop('id_slot',None)
                b=wave(port,[request])
                dump(d/f'card{idx}.json',b)
                row=b['rows'][0]
                print('image',idx,'correct',row.get('correct'),'finish',row.get('finish'),'time',round(b['wall'],2),flush=True)
                if not (row['ok'] and row.get('correct') and row['finish']=='stop' and row.get('reasoning_events')):
                    raise RuntimeError('Image verification failed')
        meta['passed']=True
        print('PASS: local image swap + XHigh; temporary service closed.',name,flush=True)
    finally:
        dump(d/'verification.json',meta)
    return 0


def main():
    p=ArgumentParser(description=__doc__)
    p.add_argument('profile',choices=tuple(PROFILES),nargs='?',default='perf')
    p.add_argument('--port',type=int,default=18080)
    group=p.add_mutually_exclusive_group()
    group.add_argument('--check',action='store_true',help='Show the command without loading weights')
    group.add_argument('--smoke',action='store_true',help='Run two image checks on a temporary port, then close')
    args=p.parse_args()
    if not 1024<=args.port<=65535:p.error('Invalid port')
    port=free_port() if args.smoke else args.port
    cmd=command_for(args.profile,port)
    print(subprocess.list2cmdline(cmd),flush=True)
    if args.check:
        print('OFFLINE CHECK OK. No service started.')
        return 0
    state=available()
    print('Mode:',args.profile,'| No VRAM auto-downgrade |',state,flush=True)
    if state['free_ram_mib']<13000 or state['free_commit_mib']<22528 or state['gpu']['temp_c']>=85:
        p.error('Insufficient RAM, commit or unsafe temperature. No alternate profile selected.')
    if state['gpu']['free_mib']<10600:
        print('Warning: other GPU usage may cause slowdowns or allocation failure. Keeping selected profile.',flush=True)
    try:
        with socket.socket() as s:s.bind(('127.0.0.1',port))
    except OSError:p.error('Port unavailable. Stop the existing local service or choose another port.')
    if args.smoke:return smoke(cmd,port,args.profile)
    env=local_env();env.pop('MTMD_BACKEND_DEVICE',None)
    proc=subprocess.Popen(cmd,env=env,cwd=ROOT,stdin=subprocess.DEVNULL)
    try:
        start=time.monotonic()
        while time.monotonic()-start<1800:
            if proc.poll() is not None:raise RuntimeError(f'Engine stopped before readiness: {proc.returncode}')
            try:ok=(get(port,'/health') or {}).get('status')=='ok'
            except (OSError,ValueError):ok=False
            if ok:break
            time.sleep(1)
        else:raise RuntimeError('Model readiness timeout')
        verify_live(port)
        print(f'READY | {args.profile} | http://127.0.0.1:{port}/v1 | muse-local | XHigh | vision | Q8 KV | 4 slots | shared 262144 | 4096 MiB idle cache | Ctrl+C to stop',flush=True)
        return proc.wait()
    except KeyboardInterrupt:return 130
    finally:close_proc(proc)

if __name__=='__main__':sys.exit(main())
