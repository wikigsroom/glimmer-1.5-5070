"""Isolated native tools: fetch ZIPs over user's explicit proxy, verify before use. No global installation."""
from pathlib import Path,PurePosixPath
from sources import ROOT,CURL,get_json
from setup_cuda import digest,TAG
from concurrent.futures import ThreadPoolExecutor
import json,os,sys,hashlib,subprocess,zipfile,shutil,re
BASE=ROOT/'native-max'
LL='llvm-mingw-20261215-ucrt-x86_64';CM='cmake-3.31.10-windows-x86_64'
FILES={'llvm':('https://github.com/mstorsjo/llvm-mingw/releases/download/20261215/'+LL+'.zip','3a8a99a53ba23f48e8f9c41214e3170a97aeb1b0b7d9dd2eb4e2c514669a2797'),
       'cmake':('https://github.com/Kitware/CMake/releases/download/v3.31.10/'+CM+'.zip','13d1a463d7130df5339baedd63d8ae990aaf385062b2f42f372796143ae94086'),
       'src':('https://codeload.github.com/ggml-org/llama.cpp/zip/refs/tags/'+TAG,'486c1ff837ce7f85f118ad550fbfb7efdea8a2e413879b475daf33d8effedf57')}

def get(name):
    if name=='ninja':
        url,sha=('https://files.pythonhosted.org/packages/29/45/c0adfbfb0b5895aa18cec400c535b4f7ff3e52536e0403602fc1a23f7de9/ninja-1.13.0-py3-none-win_amd64.whl', 'fb8ee8719f8af47fed145cced4a85f0755dd55d45b2bddaf7431fa89803c5f3e')
    else:url,sha=FILES[name]
    base=BASE/name;out=BASE/(name+'.zip');receipt=BASE/(name+'.json');tmp=BASE/(name+'.part')
    if receipt.is_file():
        rec=json.loads(receipt.read_text());assert rec['sha256']==sha and base.is_dir();assert not out.exists() or digest(out)==sha;print(name,'already staged');return
    if not out.exists():
        p=subprocess.run([*CURL,'--max-time','520','--retry','2','--max-filesize','260000000','-o',str(tmp),url],capture_output=True,timeout=700)
        if p.returncode:raise RuntimeError((name,p.returncode,p.stderr[:220]))
        if sha is not None and digest(tmp)!=sha:raise ValueError('invalid digest '+name)
        tmp.rename(out)
    digest1=digest(out)
    if not sha or digest1!=sha:raise RuntimeError('unexpected archive digest')
    with zipfile.ZipFile(out) as z:
        comment=z.comment.decode('ascii','replace');assert name!='src' or re.fullmatch('50283ac0e[0-9a-f]{31}',comment),comment
        assert sum(x.file_size for x in z.infolist())<2_000_000_000
        count=0;base.mkdir(exist_ok=True)
        for x in z.infolist():
            if x.is_dir():continue
            if name=='ninja' and not x.filename.endswith('/ninja.exe'):continue
            a=PurePosixPath(x.filename);assert not a.is_absolute() and not any(p in ('..','.') or p.endswith(('.', ' ')) or ':' in p or '\\' in p for p in a.parts)
            if name=='src' and a.parts[0]!='llama.cpp-'+TAG:raise ValueError('invalid root')
            if name=='cmake' and a.parts[1] not in ('bin','share','doc'):continue
            path=base/Path(*a.parts[1:]) if name!='ninja' else base/'ninja.exe'
            assert path.resolve().is_relative_to(base) and not path.is_symlink()
            path.parent.mkdir(exist_ok=True,parents=True)
            if path.exists():
                with z.open(x) as stream:assert hashlib.file_digest(stream,'sha256').hexdigest()==digest(path)
            else:
                with path.open('xb') as dest,z.open(x) as src:shutil.copyfileobj(src,dest,1024*1024)
            count+=1
        assert count
        receipt.write_text(json.dumps(dict(url=url,sha256=digest1,origin_commit=comment if name=='src' else None,count=count),indent=2))
        print(name,count,digest1,comment[:40] if name=='src' else '',flush=True)
if __name__=='__main__':
    BASE.mkdir(exist_ok=True)
    if shutil.disk_usage(BASE).free<6*1024**3:raise RuntimeError('not enough space')
    with ThreadPoolExecutor(2) as pool:
        work=[pool.submit(get,x) for x in sys.argv[1:]]
    for future in work:future.result()
