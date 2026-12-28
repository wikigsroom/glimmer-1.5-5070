"""MUSE public, HTTPS-only sources. Set MUSE_PROXY to override the process proxy."""
from pathlib import Path
import json, subprocess, re, os

ROOT = Path(__file__).resolve().parents[1]
REPO = 'ahpah/Muse-Glimmer-1.5-30B-Uncensored-Smart-12GB-GGUF'
MODEL = ROOT / REPO.split('/')[-1]
PROXY = os.environ.get('MUSE_PROXY') or os.environ.get('HTTPS_PROXY') or os.environ.get('HTTP_PROXY') or ''
HF = 'https://huggingface.co/'
GIT = 'https://api.github.com/repos/ggml-org/llama.cpp/releases/'
CURL = ['curl.exe', '-q','--silent','--show-error','--fail','--location','--max-redirs','6','--proto','=https','--proto-redir','=https',*(['--noproxy','','--proxy',PROXY] if PROXY else []),'--connect-timeout','15','--speed-limit','1024','--speed-time','40','--user-agent','muse-local-inference/1.0']

def grab(url, *extra, timeout=60):
    r = subprocess.run([*CURL, '--max-time',str(timeout),*extra,url],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout+10)
    if r.returncode:
        err=re.sub(r'https?://[^\s]+','[URL]',r.stderr.decode('utf-8','replace')[:300])
        raise RuntimeError(f'curl {r.returncode}: {err}')
    return r.stdout

def get_json(url):
    return json.loads(grab(url, '--max-filesize','8388608','--retry','2'))

def release(tag='latest'):
    obj=get_json(GIT+('latest' if tag=='latest' else 'tags/'+tag))
    print(obj['tag_name'],obj['published_at'],obj['html_url'])
    candidates=[v for v in obj['assets'] if 'win' in v['name'] and 'cuda' in v['name'] and 'x64' in v['name'] and v['name'].endswith('.zip')]
    for a in candidates: print(a['name'],a['size'],a.get('digest'))
    return obj['tag_name'], candidates

if __name__=='__main__':
    import sys
    if sys.argv[1]=='release':
        release(*sys.argv[2:])
    else:
        model=get_json(HF+'api/models/'+REPO)
        print(model['id'],model['sha'])
        name=next(x['rfilename'] for x in model['siblings'] if x['rfilename'].endswith('Fit.gguf'))
        url=HF+REPO+'/resolve/'+model['sha']+'/'+name
        print(grab(url,'--range','0-1048575','--max-filesize','1048576','--output',os.devnull,'--write-out','%{http_code} %{size_download} %{speed_download} %header{content-range} remote:%{remote_ip}').decode())
