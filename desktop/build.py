"""Build a directory distribution from pinned Electron on native Windows x64."""
import os,sys,hashlib,zipfile,shutil,urllib.request
from pathlib import Path
from PIL import Image,ImageDraw
base=Path(__file__).resolve().parent
root=base.parent
out=root/'MUSE Desktop'
name='electron-v45.6.0-win32-x64.zip'
digest='db3d574a51ccedc5b113002b364a9f5d89def2764dc42f9c3bbcf4fb49759ce9'
exe=out/'MUSE Desktop.exe'
if '--refresh' not in sys.argv:
    cache=Path(os.environ['LOCALAPPDATA'])/'electron/Cache'
    archive=next(cache.glob('*/'+name),base/name)
    if not archive.exists():urllib.request.urlretrieve('https://github.com/electron/electron/releases/download/v45.6.0/'+name,archive)
    with archive.open('rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!=digest:
            raise ValueError('Bad Electron checksum')
    out.mkdir(exist_ok=True)
    with zipfile.ZipFile(archive) as z:z.extractall(out)
    (out/'electron.exe').replace(exe)
    (out/'resources/default_app.asar').unlink(missing_ok=True)
    py=out/'python';py.mkdir(exist_ok=True)
    prefix=Path(sys.base_prefix)
    for pattern in ['python.exe','python3*.dll','vcruntime*.dll','LICENSE.txt']:
        for p in prefix.glob(pattern):shutil.copy2(p,py)
    for folder in ['Lib','DLLs']:
        shutil.copytree(prefix/folder,py/folder,dirs_exist_ok=True,ignore=shutil.ignore_patterns('site-packages','__pycache__','test','tests','idlelib','ensurepip','tkinter','tcl*','tk86*','_tkinter*','*.pdb'))
    (py/'python._pth').write_text('Lib\nDLLs\n.\n',encoding='ascii')
    # The packaged supervisor uses only the standard library.
app=out/'resources/app';app.mkdir(exist_ok=True)
for p in (base/'app').iterdir():
    if p.is_file():shutil.copy2(p,app)
for p in ['engine.py','telemetry.py']:
    if (base/p).exists():shutil.copy2(base/p,out/p)
img=Image.new('RGBA',(256,256));draw=ImageDraw.Draw(img)
draw.polygon([(4,206),(35,48),(128,103),(221,48),(252,206),(192,184),(184,132),(128,171),(72,132),(64,184)],'#79ffd1')
draw.polygon([(35,48),(128,103),(128,171)],'#2ec998');draw.polygon([(221,48),(184,132),(128,171)],'#41dbae')
img.save(app/'muse.png');img.save(app/'muse.ico',sizes=[(16,16),(32,32),(48,48),(64,64),(256,256)])
print(exe,flush=True)
