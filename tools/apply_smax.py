"""Apply the fixed b13581 patch once. Refuse unexpected baselines, partial edits and unsafe paths."""
import hashlib
import json
from pathlib import Path
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def main():
    base = ROOT / 'native-max'
    src = base / 'src'
    patch = ROOT / 'patches' / 'muse-max1.patch'
    release = json.loads((ROOT / 'freeze/release.json').read_bytes())
    expected = json.loads((ROOT / 'freeze/patched-files.json').read_bytes())
    if digest(patch) != release['engine']['patch_sha256']:
        raise ValueError('Unexpected patch checksum')
    if src.resolve() != src or not src.is_dir() or len(expected) != 7:
        raise ValueError('Missing or unexpected native-max/src tree')
    for name in expected:
        p = src / name
        if not p.resolve().is_relative_to(src) or p.resolve() != p:
            raise ValueError('Unsafe source file path: '+name)
    if all((src / k).is_file() and digest(src / k) == v for k,v in expected.items()):
        print('Already patched; all 7 source hashes match.')
        return
    archive = base / 'src.zip'
    meta = json.loads((ROOT / 'freeze/toolchain/src.json').read_bytes())
    if digest(archive) != meta['sha256']:
        raise ValueError('Unexpected source archive')
    with zipfile.ZipFile(archive) as z:
        if z.comment.decode('ascii') != release['engine']['source_commit']:
            raise ValueError('Unexpected source commit')
        for name in expected:
            p = src / name
            if name == 'src/muse-hybrid.hpp':
                if p.exists():raise ValueError('Partial prior patch; use a clean source tree')
            elif p.read_bytes() != z.read('llama.cpp-b13581/'+name):
                raise ValueError('Refusing to replace edited source: '+name)
    # Do not let Git for Windows convert the upstream LF sources outside a checkout.
    cmd = ['git', '-c', 'core.autocrlf=false', '-c', 'core.eol=lf', 'apply', '--directory=native-max/src', 'patches/muse-max1.patch']
    subprocess.run(cmd + ['--check'], cwd=ROOT, check=True)
    subprocess.run(cmd, cwd=ROOT, check=True)
    bad = [k for k,v in expected.items() if digest(src / k) != v]
    if bad:
        raise ValueError('Patch readback failed; do not compile: '+', '.join(bad))
    print('Patched b13581: 7/7 tested source hashes confirmed.')


if __name__ == '__main__':
    main()
