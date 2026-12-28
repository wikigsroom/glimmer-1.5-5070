"""Local 256K multimodal Muse launch and runtime verification. All prompt processing is loopback-only."""
import json,os,sys,subprocess,hashlib,socket,time,re
from types import SimpleNamespace
from http.client import HTTPConnection
from pathlib import Path
from benchmark import ROOT,MODEL,PREFIX,command,local_env,gpu
from ctx256 import memory
from get_mm256 import PROJ,RECEIPT,SIZE,SHA
from mm256_projector import P5,META5
CTX=262144
MODELFILE=MODEL/f'{PREFIX}-Fit.gguf'


def build(port, slots=4, layout='balanced', ub=128, ng=False, checkpoints=2, image_tokens=512, q5=False):
    if not (1024<=port<=65535 and slots in (1,2,4,8) and layout in ('balanced','reserve','gpu','hostkv','split','room','lite','keep','keep8','keep6','keep4','ram') and ub in (64,128,256,512)):raise ValueError('invalid test profile')
    chosen=P5 if q5 else PROJ
    if q5:
        info=json.loads(META5.read_bytes())
        if info['source_sha256']!=SHA or info['mode']!='Q5_K_M' or chosen.stat().st_size!=info['size']:raise ValueError('invalid local projector')
    if not (chosen.is_file() and (q5 or chosen.stat().st_size==SIZE) and MODELFILE.is_file() and MODELFILE.stat().st_size==11621442240):raise ValueError('model or projector missing/incomplete')
    receipt=json.loads(RECEIPT.read_bytes())
    if not receipt['verified'] or receipt['sha256']!=SHA:raise ValueError('unverified projector')
    layers={'balanced':51,'reserve':99,'gpu':99,'hostkv':99,'split':45,'room':49,'lite':47,'keep':46,'keep8':99,'keep6':99,'keep4':99,'ram':99}[layout]
    cfg=SimpleNamespace(load_mode='mmap',layers=layers,ctx=CTX,slots=slots,batch=512,ubatch=ub,unified=True)
    cmd=command(MODELFILE,port,cfg);cmd[cmd.index('--no-cache-prompt')]='--cache-prompt';cmd[cmd.index('--reasoning-effort')+1]='xhigh'
    cmd+=['--reasoning','on','--reasoning-budget','-1','--mmproj',str(chosen),'--no-mmproj-offload','--image-max-tokens',str(image_tokens),'--kv-unified-per-slot',str(CTX),'--no-cache-idle-slots','--ctx-checkpoints',str(checkpoints),'--timeout','2400','--cors-origins','localhost']
    if layout in ('balanced','reserve','room','keep','keep8','keep6','keep4','ram','split'):cmd+=['-ot',r'^output\.weight$=CPU']
    if layout in ('hostkv','ram'):cmd+=['--no-kv-offload']
    if layout in ('keep4','keep6','keep8'):cmd+=['--n-cpu-ffn',layout[-1]]
    if ng:cmd+=['--spec-type','ngram-mod','--spec-ngram-mod-n-match','24','--spec-ngram-mod-n-min','3','--spec-ngram-mod-n-max','8']
    else:cmd+=['--spec-type','none']
    return cmd


def post(port,ep,obj):
    c=HTTPConnection('127.0.0.1',port,timeout=80)
    try:
        c.request('POST',ep,json.dumps(obj,ensure_ascii=False).encode(),{'Content-Type':'application/json'})
        r=c.getresponse();data=r.read(12*1024**2)
        if r.status!=200:raise RuntimeError(f'HTTP {r.status} {ep}: '+data[:190].decode('utf8','replace'))
        return json.loads(data)
    finally:c.close()


def verify_template(port):
    values={}
    for level in ['default','high','xhigh']:
        data={'messages':[{'role':'user','content':'Return the sum of 1 and 2.'}]}
        if level!='default':data['reasoning_effort']=level
        obj=post(port,'/apply-template',data);render=obj.get('prompt','')
        hit=re.search(r'Reasoning strength: (\d+)\.',render)
        values[level]={'strength':int(hit[1]) if hit else None,'prompt_sha256':hashlib.sha256(render.encode()).hexdigest()}
    return values


def available():
    r,c=memory();g=gpu();return {'free_ram_mib':r,'free_commit_mib':c,'gpu':g}

def guard(before=False):
    s=available();g=s['gpu']
    if s['free_ram_mib']<(13000 if before else 4096) or s['free_commit_mib']<(13200 if before else 1280) or g['temp_c']>=85 or (before and (g['free_mib']<10350 or g['util_pct']>60)):raise RuntimeError(f'resource guard: {s}')
    return s
