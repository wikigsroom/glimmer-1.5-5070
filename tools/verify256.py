"""Optional functional test of an already running MUSE-256K instance. Only sends two generated color cards to loopback. Uses one slot."""
import argparse
from benchmark import get
from serve256 import inspect_service
from mm256_pilot import body, wave


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--port',type=int,default=18080)
    a=p.parse_args()
    slots=get(a.port,'/slots') or []
    if len(slots) not in (4,8) or any(s.get('is_processing') for s in slots):
        p.error('Wait for READY and run on an idle instance only.')
    models=get(a.port,'/v1/models') or {}
    if 'muse-local' not in [m.get('id') for m in models.get('data',[])]:
        p.error('muse-local not found')
    inspect_service(a.port,len(slots))
    for i in [0,1]:
        x=wave(a.port,[body(0,i,1536)])['rows'][0]
        print('Card:',x['expected'],'received:',x.get('color'),'reasoning events:',x.get('reasoning_events'),'visible seconds:',x.get('visible_s'))
        if not x['ok'] or not x['correct'] or x['finish']!='stop' or not x['reasoning_events']:
            raise RuntimeError('The card smoke test did not pass.')
    print('PASS: two image cards, 256K slots and XHigh template.')

if __name__=='__main__':main()
