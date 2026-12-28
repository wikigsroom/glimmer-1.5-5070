"""Windows native setup; never run a network operation during the offline audit."""
from argparse import ArgumentParser
from pathlib import Path
import os
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def main():
    ap = ArgumentParser(description=__doc__)
    ap.add_argument('--build', action='store_true', help='Also build patched MAX, using the matching official CUDA plugin')
    ap.add_argument('--maxq', action='store_true', help='Also download MaxQ for comparisons')
    ap.add_argument('--dflash', action='store_true', help='Also download the optional Q4_0 drafter')
    args = ap.parse_args()
    if os.name != 'nt' or sys.version_info < (3, 11) or not __debug__:
        ap.error('Requires Windows and Python 3.11+ without -O.')
    for name in ('downloads', 'runs', 'runtime', 'vision'):
        (ROOT / name).mkdir(exist_ok=True)

    def run(script,*opts):
        cmd = [sys.executable, '-B', str(ROOT/'tools'/(script+'.py')), *opts]
        subprocess.run(cmd, check=True, cwd=ROOT)

    run('setup_cuda')
    run('pull','--model','both' if args.maxq else 'Fit')
    run('get_mm256')
    if args.dflash:
        run('draft_muse','fetch')
    if args.build:
        run('prepare_smax','src','llvm','cmake','ninja')
        run('apply_smax')
        run('build_smax','config','compile','stage')
    run('start_smax','max' if args.build else 'stock','--check')
    print('Ready for local launch; no model service was started.')


if __name__ == '__main__':
    main()
