"""Fetch the compatible Q4_0 *weights* for a DFlash-2 trial. KV is separately set to q8_0."""
import json,re,sys,subprocess
from sources import ROOT,HF,get_json
import pull
from setup_cuda import DEST
NAME='dflash-Muse-Glimmer-1.5-30B-Q4_0.gguf'
BASE='ggml-org/Muse-Glimmer-1.5-30B-GGUF'
OTHER='AtomicChat/Muse-Glimmer-1.5-30B-Uncensored-GGUF'
DRAFT=ROOT/'draft'/NAME
INFO=ROOT/'downloads'/'muse-dflash.json'

def check(repo):
    sha=get_json(HF+'api/models/'+repo)['sha']
    if not re.fullmatch('[0-9a-f]{40}',sha):raise ValueError('bad revision')
    meta=next(v for v in get_json(f'{HF}api/models/{repo}/tree/{sha}') if v['path']==NAME)
    if not (meta['type']=='file' and meta['lfs']['size']==meta['size']==1573620736 and re.fullmatch('[0-9a-f]{64}',meta['lfs']['oid'])):raise ValueError('unexpected metadata')
    return {'repo':repo,'revision':sha,'name':NAME,'size':meta['size'],'sha256':meta['lfs']['oid']}

def fetch():
    info={'repo': 'ggml-org/Muse-Glimmer-1.5-30B-GGUF', 'revision': '4d7120d7c9272fb8b6a99856c30d1a551dcbc2aa', 'name': 'dflash-Muse-Glimmer-1.5-30B-Q4_0.gguf', 'size': 1573620736, 'sha256': 'ade49be1cfe1eb9c697431ebd0c86533529207ce19bebc8b98d1ecabe755611a'}
    alternate={'repo': 'AtomicChat/Muse-Glimmer-1.5-30B-Uncensored-GGUF', 'revision': 'e7a89419e5ef0e888720dd2eca9c7e76fdbfb9a2', 'name': 'dflash-Muse-Glimmer-1.5-30B-Q4_0.gguf', 'size': 1573620736, 'sha256': 'ade49be1cfe1eb9c697431ebd0c86533529207ce19bebc8b98d1ecabe755611a'}
    if info['sha256']!=alternate['sha256']:raise ValueError('draft repos disagree')
    DRAFT.parent.mkdir(exist_ok=True)
    if DRAFT.parent.resolve().parent!=ROOT or DRAFT.is_symlink():raise ValueError('unsafe path')
    (ROOT/'downloads').mkdir(exist_ok=True)
    pull.MODEL=DRAFT.parent;pull.REPO=BASE;pull.REV=info['revision']
    pull.pull(NAME,info['size'],info['sha256'],6)
    with DRAFT.open('rb') as fp:
        if fp.read(4)!=b'GGUF':raise ValueError('bad magic')
    record={'source':info,'also_published':alternate,'verified':True}
    if INFO.exists() and json.loads(INFO.read_bytes())!=record:raise ValueError('not replacing old metadata')
    if not INFO.exists():INFO.write_text(json.dumps(record,indent=2))
    print('DRAFT VERIFIED',DRAFT)

def flags():
    out=subprocess.run([str(DEST/'llama-server.exe'),'--help'],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,check=True,timeout=30,cwd=DEST)
    text=out.stdout.decode('utf-8','replace').splitlines()
    for i,s in enumerate(text):
        if s.startswith('-') and any(x in s for x in ['--spec-type','--spec-ngram-mod','--spec-draft-model','--spec-draft-n-','--spec-draft-ngl','--spec-draft-type','--spec-draft-ctx','--spec-draft-device','--spec-draft-p-','--spec-draft-threads','--spec-draft-load','--spec-draft-backend','--spec-draft-dflash','--no-kv-offload']):
            j=i+1
            while j<len(text) and not text[j].startswith('-'):j+=1
            print('\n'.join(text[i:j]))

if __name__=='__main__':
    if sys.argv[1]=='flags':flags()
    elif sys.argv[1]=='fetch':fetch()
