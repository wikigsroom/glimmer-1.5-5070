"""Install an isolated verified llama.cpp b13581 Windows runtime, no system updates."""
from sources import ROOT,CURL,PROXY
from release_assets import URL
from concurrent.futures import ThreadPoolExecutor
import subprocess, zipfile, shutil, hashlib, json, re
from pathlib import Path

TAG='b13581'
FILES={'llama-b13581-bin-win-cuda-13.5-x64.zip':'aa26af619f0ee6e69438adec992caf51387e1fb4a6e2c74306216263ffce6324','cudart-llama-bin-win-cuda-13.5-x64.zip':'c2bf4cc202bfbaaa7a0b75f5082457c3811326947bb216059b72839d844e9cba'}
DEST=ROOT/'runtime'/('llama-'+TAG+'-cuda13.5')

def digest(file):
    with file.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()

def download(name):
    path=ROOT/'downloads'/name
    tmp=path.with_suffix('.zip.part')
    if not path.exists():
        print('Downloading',name,'proxy enabled:',bool(PROXY),flush=True)
        url=URL+'download/'+TAG+'/'+name
        if tmp.exists() and digest(tmp)==FILES[name]:tmp.rename(path)
        else:
            args=[*CURL,'--max-time','1400','--retry','4','--max-filesize','600000000','--continue-at','-','--output',str(tmp),'--write-out','%{http_code} %{speed_download} B/s %{remote_ip}',url]
            r=subprocess.run(args,capture_output=True)
            print(name, r.stdout.decode(),re.sub(r'https?://\S+','[URL]',r.stderr.decode(errors='replace'))[:320],flush=True)
            r.check_returncode()
            if digest(tmp)!=FILES[name]:raise RuntimeError('Bad digest '+name)
            tmp.rename(path)
    if digest(path)!=FILES[name]: raise RuntimeError('Bad digest '+name)
    print('Verified',name,flush=True)
    return path

if __name__=='__main__':
    (ROOT/'downloads').mkdir(exist_ok=True); (ROOT/'runtime').mkdir(exist_ok=True)
    with ThreadPoolExecutor(2) as pool:
        paths=list(pool.map(download,FILES))
    DEST.mkdir(exist_ok=True)
    for path in paths:
        with zipfile.ZipFile(path) as z:
            if sum(i.file_size for i in z.infolist())>4500000000:raise ValueError('excessive output')
            for i in z.infolist():
                if i.is_dir():continue
                name=Path(i.filename).name
                if Path(name).suffix.lower() not in ('.dll','.exe','.txt','.md'): continue
                if ':' in name or not name:raise ValueError('bad path')
                out=DEST/name
                if out.exists():
                    with z.open(i) as fp:
                        if hashlib.file_digest(fp,'sha256').hexdigest()!=digest(out):raise ValueError('conflict '+name)
                else:
                    with z.open(i) as fp,out.open('xb') as f:shutil.copyfileobj(fp,f,1024*1024)
    (ROOT/'downloads'/'runtime.json').write_text(json.dumps(dict(release=URL+'tag/'+TAG,sha256=FILES),indent=2))
    for arg in ['--version','--list-devices']:
        subprocess.run([str(DEST/'llama-server.exe'),arg],cwd=DEST,check=True,timeout=45)
