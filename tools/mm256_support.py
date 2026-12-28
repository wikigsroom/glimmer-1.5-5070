"""Inspect embedded Jinja, the local build and pinned HF projector metadata. No model loaded."""
from sources import ROOT, MODEL, HF, get_json, grab
from setup_cuda import DEST,TAG
from pull import PREFIX
import sys,subprocess,re,hashlib,json,struct
sys.stdout.reconfigure(encoding='utf8',errors='replace')
BASE='ggml-org/Muse-Glimmer-1.5-30B-GGUF'
SOURCE='AtomicChat/Muse-Glimmer-1.5-30B-Uncensored-GGUF'

def template():
    with (MODEL/f'{PREFIX}-Fit.gguf').open('rb') as f:b=f.read(32*1024**2)
    k=b'tokenizer.chat_template'; pos=b.index(k)+len(k);typ,n=struct.unpack_from('<IQ',b,pos);assert typ==8 and 100<n<1500000
    return b[pos+12:pos+12+n].decode('utf8')

def local():
    text=template();print('Embedded Jinja',len(text),hashlib.sha256(text.encode()).hexdigest())
    for i,l in enumerate(text.splitlines()):
        if re.search('xhigh|reasoning_effort|thinking_level|image|<\\|vision|effort|reasoning_budget',l,re.I):print(i+1,l.strip()[:300])
    help=subprocess.run([str(DEST/'llama-server.exe'),'--help'],cwd=DEST,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,check=True,timeout=30).stdout.decode(errors='replace').splitlines()
    for idx,line in enumerate(help):
        if line.startswith('-') and re.search(r'mmproj|image-min|image-max|reasoning|chat-template-kwargs|--ctx-checkpoints|--swa-full|mm-.*batch',line):
            end=idx+1
            while end<len(help) and not help[end].startswith('-'):end+=1
            print(' '.join(i.strip() for i in help[idx:end])[:490])

def projectors(repo):
    rev=get_json(HF+'api/models/'+repo)['sha'];assert re.fullmatch('[a-f0-9]{40}',rev)
    tree=get_json(HF+'api/models/'+repo+'/tree/'+rev+'?recursive=true')
    rows=[x for x in tree if re.search('mmproj|vision|projector|chat_template',x['path'],re.I)]
    print(repo,rev,[(x['path'],x.get('size'),x.get('lfs',{}).get('oid')) for x in rows]);return rev,rows

def catalog():
    for repo in [SOURCE,BASE,'meta-models/Muse-Glimmer-1.5-30B']:
        try:
            rev,rows=projectors(repo)
            body=grab(HF+repo+'/raw/'+rev+'/README.md','--max-filesize','1000000',timeout=20).decode('utf8','replace')
            for i,l in enumerate(body.splitlines()):
                if re.search(r'mmproj|xhigh|reasoning.effort|vision projector',l,re.I):print(i+1,l[:360])
        except Exception as e:print('no data',repo,str(e)[:160])

if __name__=='__main__':
    for arg in sys.argv[1:]:{'local':local,'catalog':catalog}[arg]()
