"""Build the Windows x64 distribution with pinned, build-only dependencies."""
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import uuid
import zipfile

from PIL import Image, ImageDraw
import resvg_py

base = Path(__file__).resolve().parent
root = base.parent
cache = root / 'output'
out = root / 'MUSE Desktop'
name = 'electron-v45.6.0-win32-x64.zip'
electron_sha = 'db3d574a51ccedc5b113002b364a9f5d89def2764dc42f9c3bbcf4fb49759ce9'
rcedit_sha = 'a5c469283ea9d55727eef46a27a0d57a0beae58f262b697545f1491c2cf56d0b'


def fetch(path, url, expected):
    if not path.is_file():
        partial = path.with_suffix('.partial')
        urllib.request.urlretrieve(url, partial)
        partial.replace(path)
    with path.open('rb') as f:
        if hashlib.file_digest(f, 'sha256').hexdigest() != expected:
            raise ValueError(f'Bad SHA-256: {path}')
    return path


def artwork(app):
    # Simple Icons Meta (https://cdn.simpleicons.org/meta/222222). Preserve aspect ratio.
    svg = (base / 'meta.svg').read_text(encoding='utf-8')
    raw = resvg_py.svg_to_bytes(svg_string=svg, width=840, height=840, skip_system_fonts=True)
    mark = Image.open(io.BytesIO(raw)).convert('RGBA')
    image = Image.new('RGBA', (1024, 1024))
    ImageDraw.Draw(image).rounded_rectangle((0, 0, 1023, 1023), 222, fill='#c6c6c6')
    image.alpha_composite(mark, (92, 92))
    icon = image.resize((256, 256), Image.Resampling.LANCZOS)
    icon.save(app / 'muse.png')
    icon.save(app / 'muse.ico', sizes=[(n, n) for n in (16, 20, 24, 32, 40, 48, 64, 128, 256)])


def brand(archive, tools, app, exe):
    info = json.loads((app / 'package.json').read_text(encoding='utf-8'))
    version = info['version']
    with tempfile.TemporaryDirectory(dir=cache) as tmp:
        editor = Path(tmp) / 'rcedit-x64.exe'
        with tarfile.open(tools, 'r:gz') as package:
            editor.write_bytes(package.extractfile('package/bin/rcedit-x64.exe').read())
        # Patch a pristine copy every time, not the previous build or the cached archive.
        fresh = Path(tmp) / exe.name
        with archive.open('electron.exe') as src, fresh.open('wb') as dest:
            shutil.copyfileobj(src, dest)
        args = [editor, fresh, '--set-icon', app / 'muse.ico', '--set-file-version', version,
                '--set-product-version', version]
        for key, value in {'ProductName': info['productName'], 'FileDescription': info['productName'],
                           'OriginalFilename': exe.name, 'InternalName': info['name'],
                           'CompanyName': 'MUSE Desktop'}.items():
            args += ['--set-version-string', key, value]
        subprocess.run(args, check=True)
        # Moving fresh out of a private TemporaryDirectory preserves its restricted
        # Windows ACL. Create a new file in the install directory instead. Never
        # truncate an existing EXE: that would keep its old ACL on refresh.
        staged = exe.with_name(f'.muse-{uuid.uuid4().hex}.tmp')
        with fresh.open('rb') as source:
            dest = staged.open('xb')
            try:
                with dest:
                    shutil.copyfileobj(source, dest)
                staged.replace(exe)
            finally:
                staged.unlink(missing_ok=True)
    print(f'{exe}  v{version}', flush=True)


def bundle_python(out):
    py = out / 'python'
    py.mkdir(exist_ok=True)
    prefix = Path(sys.base_prefix)
    for pattern in ['python.exe', 'python3*.dll', 'vcruntime*.dll', 'LICENSE.txt']:
        for p in prefix.glob(pattern):
            shutil.copy2(p, py)
    for folder in ['Lib', 'DLLs']:
        shutil.copytree(prefix / folder, py / folder, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns('site-packages', '__pycache__', 'test', 'tests',
                                                      'idlelib', 'ensurepip', 'tkinter', 'tcl*', 'tk86*',
                                                      '_tkinter*', '*.pdb'))


def build(refresh=False, destination=out):
    app = destination / 'resources/app'
    cache.mkdir(exist_ok=True)
    cached = Path(os.environ['LOCALAPPDATA']) / 'electron/Cache'
    electron = fetch(next(cached.glob('*/' + name), cache / name),
                     'https://github.com/electron/electron/releases/download/v45.6.0/' + name, electron_sha)
    tools = fetch(cache / 'rcedit-4.0.1.tgz', 'https://registry.npmjs.org/rcedit/-/rcedit-4.0.1.tgz', rcedit_sha)
    if refresh and not (destination / 'python/python.exe').is_file():
        raise RuntimeError('Run the full build first')
    with zipfile.ZipFile(electron) as archive:
        if not refresh:
            archive.extractall(destination, [n for n in archive.namelist() if n not in ('electron.exe', 'resources/default_app.asar')])
            bundle_python(destination)
        app.mkdir(parents=True, exist_ok=True)
        for p in (base / 'app').iterdir():
            if p.is_file():
                shutil.copy2(p, app)
        # The frozen bootstrap starts fresh Python subprocesses. Keep isolated mode,
        # but make the packaged helpers importable there too, after the stdlib.
        (destination / 'python/python._pth').write_text('Lib\nDLLs\n.\n../../tools\n', encoding='ascii')
        for p in ['engine.py', 'telemetry.py', 'setup_muse.py']:
            shutil.copy2(base / p, destination)
        artwork(app)
        brand(archive, tools, app, destination / 'MUSE Desktop.exe')


if __name__ == '__main__':
    build('--refresh' in sys.argv)
