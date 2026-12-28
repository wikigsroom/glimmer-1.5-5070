"""Loopback-only Windows launcher for the measured MUSE 256K image + XHigh profiles."""
import argparse
import socket
import subprocess
import sys
import time
from pathlib import Path

from benchmark import get, close_proc, local_env
from mm256 import ROOT, CTX, build, verify_template, available

# Name -> (parallel slots, placement, ngram, suggested free VRAM MiB before launch).
PROFILES = {'4': (4, 'room', False, 11000), 'fast': (4, 'room', True, 11340),
            '8': (8, 'split', False, 10600), 'safe': (4, 'split', False, 10400)}


def select_profile(requested, free_mib):
    if requested != 'auto':
        return requested
    return '4' if free_mib >= PROFILES['4'][3] else 'safe'


def command_for(profile, port):
    slots, layout, ng, _ = PROFILES[profile]
    cmd = build(port, slots, layout, 64 if profile == 'safe' else 128, ng, 2, 512, False)
    if not Path(cmd[0]).is_file():
        raise FileNotFoundError(cmd[0])
    return cmd


def inspect_service(port, slots):
    props = get(port, '/props') or {}
    actual = get(port, '/slots') or []
    if len(actual) != slots or any(s.get('n_ctx') != CTX for s in actual):
        raise RuntimeError('Incorrect slot count or context length')
    if not props.get('modalities', {}).get('vision'):
        raise RuntimeError('Vision disabled: refusing text-only fallback')
    marks = verify_template(port)
    if [marks[k]['strength'] for k in ('default', 'high', 'xhigh')] != [512, 256, 512]:
        raise RuntimeError('XHigh prompt rendering could not be confirmed')
    return marks


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('profile', choices=('auto', *PROFILES), nargs='?', default='auto')
    ap.add_argument('--check', action='store_true', help='Offline checks only; do not launch')
    ap.add_argument('--port', type=int, default=18080)
    args = ap.parse_args()
    if not 1024 <= args.port <= 65535:
        ap.error('Invalid port')
    state = available()
    gpu = state['gpu']
    profile = select_profile(args.profile, gpu['free_mib'])
    cmd = command_for(profile, args.port)
    slots, _, ng, headroom = PROFILES[profile]
    print(f"Mode: {profile} | currently free {gpu['free_mib']:.0f} MiB | startup threshold {headroom} MiB", flush=True)
    print(subprocess.list2cmdline(cmd), flush=True)
    if args.check:
        print('OFFLINE CHECK OK: files and parameters only; no service was started.')
        return 0
    if state['free_ram_mib'] < 15500 or state['free_commit_mib'] < 18500:
        ap.error('Insufficient RAM/commit headroom. Close other workloads and check the pagefile. '+str(state))
    if gpu['free_mib'] < headroom or gpu['temp_c'] >= 85 or gpu['util_pct'] > 60:
        ap.error(f'GPU busy or less than {headroom} MiB free. Close GPU apps before starting. {gpu}')
    try:
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',args.port))
    except OSError:
        ap.error('Port busy. Stop your existing instance or use a different --port.')
    print('Loading locally; large weights on USB may take several minutes. Ctrl+C stops this instance.',flush=True)
    env = local_env()
    env.pop('MTMD_BACKEND_DEVICE',None)
    start = time.monotonic()
    proc = subprocess.Popen(cmd, cwd=ROOT, env=env, stdin=subprocess.DEVNULL)
    try:
        while time.monotonic()-start < 1800:
            if proc.poll() is not None:
                raise RuntimeError(f'Local server exited on launch (code {proc.returncode})')
            try:
                health = get(args.port, '/health')
            except (OSError, ValueError):
                health = None
            if health and health.get('status')=='ok':
                break
            time.sleep(1.0)
        else:
            raise RuntimeError('Model readiness timeout')
        inspect_service(args.port, slots)
        print(f'READY | http://127.0.0.1:{args.port}/v1 | muse-local | {slots} slots | 262144 shared | vision | XHigh | N-gram={ng}',flush=True)
        return proc.wait()
    except KeyboardInterrupt:
        return 130
    finally:
        close_proc(proc)


if __name__=='__main__':
    sys.exit(main())
