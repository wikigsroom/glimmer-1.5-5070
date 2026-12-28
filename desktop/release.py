"""Build in a fresh directory, extract, then test before publishing the ZIP and digest."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import zipfile

import build
from verify import check_launcher

ROOT, BASE = build.root, build.base
APP = 'MUSE Desktop'
TOOLS = '''bootstrap setup_cuda release_assets sources pull get_mm256 draft_muse prepare_smax
apply_smax build_smax start_smax benchmark load_client ctx256 mm256 mm256_projector solo256
solo_machine solo_max perf256 serve128 serve256 serve_perf256 serve_solo'''.split()
INPUTS = ['patches/muse-max1.patch', 'freeze/patched-files.json', 'freeze/release.json',
          'freeze/toolchain/src.json', *(f'tools/{name}.py' for name in TOOLS)]


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def stage(folder):
    # No whole-checkout or previous-installation copy. Only tracked runtime inputs,
    # licences, a new desktop build, and the two user-facing entry files.
    tracked = set(subprocess.check_output(['git', 'ls-files', '-z'], cwd=ROOT).decode('utf-8').split('\0'))
    sources = {p: p for p in INPUTS}
    sources.update({p: p for p in tracked if p.startswith('notices/')})
    sources.update({p: 'desktop/' + p for p in ('Setup-MUSE.cmd', '使用说明.txt')})
    if 'notices/LICENSE' not in sources:
        raise ValueError('Missing licence')
    for target, name in sources.items():
        source = ROOT / name
        if name not in tracked or not source.is_file() or source.resolve() != source:
            raise ValueError(f'Not a tracked regular input: {name}')
        (folder / target).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, folder / target)
    build.build(destination=folder / APP)
    check_launcher(folder / APP)
    resources = folder / APP / 'resources/app'
    allowed = {Path(p).name for p in tracked if p.startswith('desktop/app/')} | {'muse.png', 'muse.ico'}
    if {p.name for p in resources.iterdir()} != allowed:
        raise ValueError('Missing or extra desktop resources')
    for name in ('LICENSE', 'LICENSES.chromium.html', 'python/LICENSE.txt', 'python/python.exe',
                 'resources/app/package.json', 'resources/app/main.js', 'resources/app/muse.ico'):
        if not (folder / APP / name).is_file():
            raise ValueError(f'Missing input: {name}')


def pack(folder, archive):
    records = {}
    with zipfile.ZipFile(archive, 'x', compression=zipfile.ZIP_DEFLATED) as z:
        for p in sorted(folder.rglob('*')):
            path = p.relative_to(folder)
            if p.resolve() != p or any(x.startswith('.') or x in ('site-packages', '__pycache__',
                    'desktop-data', 'runs', 'runtime', 'downloads') for x in path.parts):
                raise ValueError(f'Unexpected release path: {path}')
            if p.is_dir():
                continue
            if not p.is_file() or p.suffix.lower() in ('.gguf', '.pyc', '.pem', '.key', '.log', '.pdb'):
                raise ValueError(f'Unexpected release file: {path}')
            # Do not include local times, owners or ACLs in the portable distribution.
            entry = zipfile.ZipInfo(path.as_posix())
            entry.compress_type = zipfile.ZIP_DEFLATED
            with p.open('rb') as f, z.open(entry, 'w') as target:
                shutil.copyfileobj(f, target, length=1024 * 1024)
            records[path] = digest(p)
    return records


def test(archive, records, folder):
    with zipfile.ZipFile(archive) as z:
        if z.namelist() != [p.as_posix() for p in records]:
            raise ValueError('Archive membership mismatch')
        z.extractall(folder)
    for path, expected in records.items():
        if digest(folder / path) != expected:
            raise ValueError(f'Extraction mismatch: {path}')
    home = folder / APP
    check_launcher(home)
    py = [home / 'python/python.exe', '-B', '-X', 'utf8', '-u']

    def run(args, message='', expected=0):
        result = subprocess.run(args, cwd=folder, input=message.encode(), capture_output=True, timeout=45)
        if result.returncode != expected:
            raise RuntimeError(f'{args[0]} returned {result.returncode}: '
                               + (result.stdout + result.stderr).decode('utf8', 'replace')[-2000:])
        return result.stdout.decode('utf8', 'replace')

    cmd = Path(os.environ['SystemRoot']) / 'System32/cmd.exe'
    if '已取消' not in run([cmd, '/d', '/c', 'Setup-MUSE.cmd'], '0\n\n'):
        raise RuntimeError('Setup cancellation failed')
    if '--build' not in run([*py, 'tools/bootstrap.py', '--help']):
        raise RuntimeError('Missing bootstrap build option')
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        port = str(s.getsockname()[1])
    run([*py, home / 'engine.py', port], '{"action":"shutdown"}\n')
    error = run([*py, home / 'engine.py', '--worker', 'max', port], 'go\n', expected=1)
    if 'Setup-MUSE.cmd' not in json.loads(error)['error']:
        raise RuntimeError('Missing first-run guidance')
    meter = json.loads(run([*py, home / 'telemetry.py'], '\n'))
    if not {'commit', 'free'} <= meter['ram'].keys():
        raise RuntimeError('Missing memory sample')
    # This final probe creates empty runtime folders and mocks every network/build command.
    result = run([*py, BASE / 'check_package.py'])
    if not result.splitlines()[-1].startswith('PASS:'):
        raise RuntimeError('Setup probe failed')
    print(result.splitlines()[-1])
    print(f'PASS: {len(records)} extracted files, setup cancellation, bundled workers, first-run guidance')


def main():
    if not __debug__ or sys.platform != 'win32' or sys.maxsize <= 2**32 or sys.version_info[:2] != (3, 12):
        raise RuntimeError('Use Windows x64 Python 3.12 without -O')
    version = json.loads((BASE / 'app/package.json').read_bytes())['version']
    if not re.fullmatch(r'\d+\.\d+\.\d+', version):
        raise ValueError('Bad desktop version')
    name = f'MUSE-Desktop-{version}-win-x64.zip'
    if name not in (BASE / 'RELEASE.md').read_text(encoding='utf8'):
        raise ValueError('Update release notes first')
    out = build.cache / 'release'
    out.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=build.cache, prefix='dist-') as tmp:
        folder = Path(tmp) / 'stage'
        stage(folder)
        archive = Path(tmp) / name
        records = pack(folder, archive)
        test(archive, records, Path(tmp) / '解压测试 clean')
        checksum = digest(archive)
        sidecar = archive.with_suffix('.zip.sha256')
        sidecar.write_bytes(f'{checksum}  {name}\n'.encode('ascii'))
        for p in (archive, sidecar):
            print(f'{p.name}  {p.stat().st_size} bytes  sha256:{digest(p)}', flush=True)
            # Fresh output in the destination directory inherits normal access rules.
            shutil.copyfile(p, out / p.name)
            if digest(out / p.name) != digest(p):
                raise RuntimeError('Release copy mismatch')


if __name__ == '__main__':
    main()
