"""Download only the pinned Q8 projector from the Muse 1.5 upstream via the project's range client."""
from sources import ROOT,HF,get_json
import json,pull
R='ggml-org/Muse-Glimmer-1.5-30B-GGUF'
V='4d7120d7c9272fb8b6a99856c30d1a551dcbc2aa'
NAME='mmproj-Muse-Glimmer-1.5-30B-Q8_0.gguf'
SIZE=2055298080
SHA='c4710bf65bd1434e801932207a8912944b0b00153c748949fd76b266f7e5eb48'
PROJ=ROOT/'vision'/NAME
RECEIPT=ROOT/'downloads'/'muse-vision-q8.json'

def main():
    entry=next(x for x in get_json(f'{HF}api/models/{R}/tree/{V}') if x['path']==NAME)
    if entry['lfs']['oid']!=SHA or entry['size']!=SIZE or entry['lfs']['size']!=SIZE:raise ValueError('unexpected projector revision')
    PROJ.parent.mkdir(exist_ok=True)
    if PROJ.is_symlink() or PROJ.parent.resolve().parent!=ROOT:raise ValueError('invalid location')
    (ROOT/'downloads').mkdir(exist_ok=True)
    pull.MODEL=PROJ.parent;pull.REPO=R;pull.REV=V
    pull.pull(NAME,SIZE,SHA,5)
    record=dict(repo=R,revision=V,name=NAME,size=SIZE,sha256=SHA,verified=True)
    if RECEIPT.exists():assert json.loads(RECEIPT.read_bytes())==record
    else:
        with RECEIPT.open('x',encoding='utf8') as f:json.dump(record,f,indent=2)
    print('projector verified:',PROJ)
if __name__=='__main__':main()
