"""Read asset SHA256 digests from upstream GitHub Releases (no API token)."""
import re, sys, html
from sources import grab

URL='https://github.com/ggml-org/llama.cpp/releases/'

def assets(tag):
    if not re.fullmatch(r'(?:b\d+|v\d+\.\d+\.\d+)',tag): raise ValueError('Invalid tag')
    page=grab(URL+'expanded_assets/'+tag,'--max-filesize','4194304').decode()
    rows=[]
    for row in re.split(r'<li\b',page):
        m=re.search(r'href="/ggml-org/llama.cpp/releases/download/'+re.escape(tag)+r'/([a-zA-Z0-9._+-]+\.zip)"',row)
        if not m: continue
        name=m.group(1)
        if not ('win' in name and 'cuda' in name and 'x64' in name): continue
        digest=re.search(r'sha256:([a-f0-9]{64})',row)
        rows.append((name,digest and digest[1]))
        print(tag,name,digest and digest[1],html.unescape(re.sub(r'<[^>]+>|\s{2,}',' ',row)).split()[-4:])
    if not rows:print('No Windows CUDA zips',re.findall(r'/download/[^\"]+?\.zip',page)[:20])
    return dict(rows)

if __name__=='__main__':
    for tag in sys.argv[1:]:
        try: assets(tag)
        except RuntimeError as e: print(tag,str(e))
