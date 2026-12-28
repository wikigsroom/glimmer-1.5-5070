"""MUSE single-service Windows launcher; no model downloads or settings changes."""
from argparse import ArgumentParser
from pathlib import Path
import subprocess as sp
import socket
from types import SimpleNamespace
from benchmark import command, ROOT, MODEL, PREFIX, local_env, gpu
from ctx256 import memory


def build(slots, port):
    if slots not in (1, 4, 8) or not 1024 <= port <= 65535:
        raise ValueError('Use 1, 4, or 8 slots and a non-privileged TCP port.')
    cfg = SimpleNamespace(load_mode='mmap', layers=99, ctx=131072, slots=slots,
                          batch=512, ubatch=128, unified=(slots != 8))
    cmd = command(MODEL / f'{PREFIX}-Fit.gguf', port, cfg)
    cmd[cmd.index('--no-cache-prompt')] = '--cache-prompt'
    if cfg.unified:
        cmd.extend(['--kv-unified-per-slot', '131072'])
    cmd.extend(['--cors-origins', 'localhost', '--timeout', '1800', '--ctx-checkpoints', '2', '--no-cache-idle-slots'])
    if slots == 8:
        cmd.extend(['-ot', r'^output\.weight$=CPU'])
    cmd.extend(['--spec-type', 'none'])
    return cmd


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument('slots', choices=(1, 4, 8), type=int, default=4, nargs='?')
    p.add_argument('--port', type=int, default=18080)
    p.add_argument('--check', action='store_true', help='Check local files and show settings; do not start inference')
    args = p.parse_args()
    cmd = build(args.slots, args.port)
    if not Path(cmd[0]).is_file() or not Path(cmd[cmd.index('-m')+1]).is_file():
        p.error('The b13581 runtime and Fit GGUF must be present under MUSE.')
    print(sp.list2cmdline(cmd), flush=True)
    if args.check:
        return 0
    with socket.socket() as s:
        try:
            s.bind(('127.0.0.1',args.port))
        except OSError:
            p.error('This port is not available. Stop the other instance or choose --port.')
    ram, commit = memory()
    g = gpu()
    need = {1: 11000, 4: 11150, 8: 10500}[args.slots]
    if ram < 9000 or commit < 12300 or g['free_mib'] < need or g['temp_c'] >= 85 or g['util_pct'] > 55:
        p.error(f'Insufficient headroom or GPU busy: free RAM {ram} MiB, commit {commit} MiB, GPU {g}. Close other workloads first.')
    print(f'Local only: http://127.0.0.1:{args.port}/v1   model=muse-local   Ctrl+C to stop',flush=True)
    try:
        return sp.run(cmd,cwd=ROOT,env=local_env()).returncode
    except KeyboardInterrupt:
        return 130


if __name__=='__main__':
    raise SystemExit(main())
