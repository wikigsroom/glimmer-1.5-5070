"""Fetch a pinned public HF snapshot by range. Verify each file before publication."""
from sources import ROOT, MODEL, PROXY, REPO, HF, get_json, grab
import hashlib, json, os, time, re, shutil, threading, argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

REV='6e75f4ce8b4f46f3099f64071ebb69f49ff1dd0f'
HASHES={'Fit':'9acb8fd60021e5030784491be4fd1cf94fbbe9d5b9a1e66d7f741e4669191365', 'MaxQ':'6b0b2085daa199d3d93d54d496989af2ffb2ab0ecfc1f38f1f379b2d1a4cac0b'}
PREFIX=MODEL.name.removesuffix('-GGUF')
ALLOW={f'{PREFIX}-{k}.gguf' for k in HASHES}|{'.gitattributes','LICENSE','README.md','SHA256SUMS','recipe_smart_12gb_fit.txt','recipe_smart_12gb_maxq.txt','results.json'}
CACHE=ROOT/'downloads'
CHUNK=32*1024**2

def log(*args):
    print(time.strftime('%H:%M:%S'),*args,flush=True)

def dig(path):
    with path.open('rb') as fp: return hashlib.file_digest(fp,'sha256').hexdigest()

def snapshot():
    tree=get_json(f'{HF}api/models/{REPO}/tree/{REV}')
    if {t['path'] for t in tree} != ALLOW or len(tree)!=len(ALLOW): raise ValueError('Unexpected repo contents')
    for f in tree:
        name=f['path']; target=MODEL/name
        if f['type']!='file' or target.is_symlink(): raise ValueError('not regular file')
        if 'lfs' in f: continue
        if f['size']>1048576: raise ValueError('unexpected metadata size')
        data=target.read_bytes() if target.exists() else grab(f'{HF}{REPO}/raw/{REV}/{name}', '--max-filesize','1048576','--retry','3')
        if len(data)!=f['size'] or hashlib.sha1(f'blob {len(data)}\0'.encode()+data).hexdigest()!=f['oid']: raise ValueError('metadata mismatch '+name)
        if not target.exists(): target.write_bytes(data)
        log('verified',name)
    sums={line.split()[1]:line.split()[0] for line in (MODEL/'SHA256SUMS').read_text().splitlines() if line.strip()}
    tasks=[]
    for key,sha in HASHES.items():
        name=f'{PREFIX}-{key}.gguf'; f=next(t for t in tree if t['path']==name)
        if f['lfs']['oid']!=sha or sums[name]!=sha or f['size']!=f['lfs']['size']: raise ValueError('sha mismatch')
        tasks.append((name,f['size'],sha))
    return tree,tasks

def pull(name,size,sha,workers):
    url=f'{HF}{REPO}/resolve/{REV}/{name}'
    target=MODEL/name; part=CACHE/(name+'.partial'); status=CACHE/(name+'.ranges.json')
    if target.exists():
        if target.stat().st_size==size and dig(target)==sha:
            log('already verified',name); return
        raise ValueError('Not replacing unverified file '+name)
    if part.is_symlink() or status.is_symlink(): raise ValueError('Unsafe cache paths')
    if not part.exists():
        if shutil.disk_usage(ROOT).free < size + 3*1024**3: raise ValueError('Not enough disk space')
        with part.open('xb') as f: f.truncate(size)
        loaded={}
    else:
        if part.stat().st_size!=size: raise ValueError('Inconsistent partial size')
        loaded=json.loads(status.read_text()) if status.exists() else {}
    chunks=[(i,min(size-i,CHUNK)) for i in range(0,size,CHUNK)]
    done=set(loaded['done']) if loaded.get('sha')==sha and loaded.get('chunk')==CHUNK else set()
    start=time.perf_counter(); lock=threading.Lock(); saved=0; last=start; abort=threading.Event()
    log(name, f'{size/1e9:.3f} GB, {len(done)}/{len(chunks)} ranges already complete, workers={workers}, proxy={bool(PROXY)}')
    def task(base,length):
        nonlocal saved,last
        if abort.is_set(): return
        end=base+length-1; pos=base
        for trial in range(7):
            if abort.is_set():return
            try:
                mark=b'\n__RANGE_INFO__'
                response=grab(url,'--range',f'{pos}-{end}','--max-filesize',str(end-pos+1),'--write-out',mark.decode()+'%{http_code} %header{content-range} %{remote_ip}',timeout=420)
                body,sep,info=response.rpartition(mark)
                expected=f'206 bytes {pos}-{end}/{size}'.encode()
                if not sep or info.strip().rsplit(b' ',1)[0]!=expected or len(body)!=length: raise ValueError(f'Bad range {info[:100]!r} length={len(body)}')
                if base==0 and body[:4]!=b'GGUF':raise ValueError('Not GGUF')
                break
            except Exception as ex:
                log('retry',name.split('-')[-1],base,trial+1,str(ex)[:160])
                if trial>=6: abort.set(); raise
                abort.wait(min(20,2**trial))
        with lock:
            with part.open('r+b') as f:
                f.seek(base); f.write(body); f.flush(); os.fsync(f.fileno())
            done.add(base); saved+=length
            tmp=status.with_suffix('.tmp')
            tmp.write_text(json.dumps({'sha':sha,'chunk':CHUNK,'done':sorted(done)})); os.replace(tmp,status)
            now=time.perf_counter()
            if now-last>=25 or len(done) in (1,len(chunks)):
                total=sum(l for i,l in chunks if i in done); speed=saved/max(.01,now-start)
                log(name.split('-')[-1],f'{len(done)}/{len(chunks)} {100*total/size:.1f}% {total/1e9:.2f} GB {speed/1e6:.2f} MB/s ETA {(size-total)/speed/60:.1f}m'); last=now
    with ThreadPoolExecutor(max_workers=workers) as pool:
        jobs=[pool.submit(task,i,l) for i,l in chunks if i not in done]
        for job in as_completed(jobs):job.result()
    if len(done)!=len(chunks): raise ValueError('Incomplete ranges')
    log('computing SHA256',name)
    if dig(part)!=sha: raise ValueError('Snapshot SHA256 mismatch: '+name)
    part.rename(target); status.unlink(missing_ok=True); log('VERIFIED',name,sha)

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--workers',default=4,type=int,choices=range(1,17)); p.add_argument('--model',choices=('Fit','MaxQ','both'),default='Fit'); args=p.parse_args()
    MODEL.mkdir(exist_ok=True);CACHE.mkdir(exist_ok=True)
    tree,tasks=snapshot()
    selected=[x for x in tasks if args.model=='both' or x[0].endswith('-'+args.model+'.gguf')]
    for name,size,sha in selected:pull(name,size,sha,args.workers)
    (CACHE/'snapshot.json').write_text(json.dumps(dict(repo=REPO,sha=REV,verified=time.strftime('%Y-%m-%dT%H:%M:%S%z'),verified_weights=[x[0] for x in selected],files=tree),indent=2),encoding='utf8')
    log('Verified weights:',[x[0] for x in selected])
