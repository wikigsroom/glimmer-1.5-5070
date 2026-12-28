"""Generate an optional, separate lighter projector. Never changes the text weights or the KV types."""
import json,subprocess,hashlib,os
from get_mm256 import PROJ,SHA,ROOT
from setup_cuda import DEST,TAG
from pull import dig
P5=PROJ.with_name('mmproj-Muse-Glimmer-1.5-30B-local-Q5_K_M.gguf')
META5=ROOT/'downloads'/'muse-vision-local-q5.json'

def main():
    temporary=P5.with_suffix('.building.gguf')
    if any(p.exists() for p in (temporary,META5,P5)):raise FileExistsError('Will not overwrite a local projector or partial export')
    if dig(PROJ)!=SHA:raise ValueError('Q8 source integrity failed')
    cmd=[str(DEST/'llama-quantize.exe'),'--allow-requantize','--max-buffer-size','128',str(PROJ),str(temporary),'Q5_K_M','6']
    p=subprocess.run(cmd,capture_output=True,cwd=ROOT,timeout=700)
    print(p.returncode, p.stderr.decode('utf-8','replace')[-450:]);p.check_returncode()
    with temporary.open('rb') as f:assert f.read(4)==b'GGUF'
    sz=temporary.stat().st_size;assert 900000000<sz<1900000000
    m=dict(engine=TAG,source=PROJ.name,source_sha256=SHA,mode='Q5_K_M',size=sz,sha256=dig(temporary),name=P5.name)
    temporary.rename(P5)
    with META5.open('x',encoding='utf8') as f:json.dump(m,f,indent=2)
    print(m)
if __name__=='__main__':main()
