"""Image + long-text /v1/chat/completions trials, fresh material and same-slot follow-ups.
Only counters, image hashes and closed-set candidate labels are persisted. No generated reasoning strings.
"""
import sys,time,hashlib,statistics,math,random,json,re
from mm256_pilot import parser,bench,body,wave,guard,say,dump,telemetry,post,available,CTX
from ctx256 import tokens,memory


def document(port,seed,lane,n):
    if not n:return ''
    rng=random.Random(7993*seed+lane);sites=['island','lake','ridge','shelter','garden','bridge','cliff','valley','town','trail','river','station']
    parts=[f'Archive {seed:04d} ref {lane:02d}. Background records. Use the separate image for the final question.\n']
    for j in range(n//18+10):
        parts.append(f'{j:05d} {rng.choice(sites)}: air temperature {rng.randrange(6,35)} C, humidity {rng.randrange(40,92)}%, wind speed {rng.randrange(2,26)} km/h.\n')
    ids=tokens(port,''.join(parts));assert len(ids)>=n
    return post(port,'/detokenize',{'tokens':ids[:n]})['content']


def counts(target,n,mixed):
    if not mixed or n==1:return [target//n]*n
    w=[n-1]+[1]*(n-1);v=[target*i//sum(w) for i in w];v[0]+=target-sum(v);return v


def run(a,port,d,m,part,frames):
    summary=[]
    for ni,n in enumerate(a.levels):
        sizes=counts(a.doc_tokens,n,a.mixed)
        if max(sizes)+a.cap+2048>=CTX or sum(sizes)+(a.cap+2048)*n>CTX-4096:raise ValueError('insufficient dynamic headroom')
        for rep in range(a.reps):
            seed=100+17*n+rep;part[0]='prepare';guard();docs=[document(port,seed,i,size) for i,size in enumerate(sizes)]
            hashes=[hashlib.sha256(doc.encode()).hexdigest() for doc in docs]
            if a.doc_tokens:assert len(set(hashes))==n
            for h in range(a.followups+1):
                before=guard();name=f'n{n}-r{rep}-q{h}';part[0]=name
                imgs=[(i+rep*3+int(a.swap and h>0)*h)%8 for i in range(n)]
                payload=[body(i,imgs[i],a.cap,docs[i],h) for i in range(n)]
                say('start',name,'documents',sizes,'free',memory())
                b=wave(port,payload);b.update(name=name,rep=rep,question=h,doc_ids=hashes,lengths=sizes,initial=before)
                sample=[f for f in frames if f['part']==name];b['resources']=telemetry(sample)
                if sample:b['resources'].update(min_ram=min(f['ram'] for f in sample),min_commit=min(f['commit'] for f in sample))
                dump(d/(name+'.json'),b)
                if b['success']!=n:raise RuntimeError('incomplete streams: '+str([r.get('error','incomplete') for r in b['rows'] if not r['ok']])[:300])
                for i,row in enumerate(b['rows']):
                    if row['prompt']!=row['timings']['prompt_n']+row['cache'] or row['prompt']<sizes[i]:raise ValueError('prompt count mismatch')
                item={k:v for k,v in b.items() if k not in ('rows','doc_ids','initial')};item['hit_rate']=item['cached']/item['prompt'];item['pmax']=max(r['prompt'] for r in b['rows']);item['stop']=sum(r['finish']=='stop' for r in b['rows'])
                item['max_answer']=max(r['visible_s'] or 0 for r in b['rows']);item['min_lane']=min(r['output']/(r['end']-r['start']) for r in b['rows'])
                summary.append(item);dump(d/'summary.json',summary)
                say(name,'in',item['prompt'],'hit %.2f%%'%(100*item['hit_rate']),'out',item['output'],'ok',item['correct'],'of',n,'think',item['thinking'],'wall %.2f TPS %.2f first %.2f'%(item['wall'],item['total_tps'],item['ttft']),'answer',item['answer'],'overlap %.2f'%item['overlap'],'free',memory())
                if item['wall']>1300:raise RuntimeError('performance safety cutoff')
                if item['correct']<n and not item['answer']:raise ValueError('visible answers missing')

if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf8',errors='replace');p=parser();p.add_argument('--levels',type=int,nargs='+',default=[1,4]);p.add_argument('--doc-tokens',type=int,default=131072);p.add_argument('--reps',type=int,default=1);p.add_argument('--followups',type=int,default=2);p.add_argument('--mixed',action='store_true');p.add_argument('--swap',action='store_true');a=p.parse_args()
    assert min(a.levels)>0 and max(a.levels)<=a.slots and len(set(a.levels))==len(a.levels) and 1<=a.reps<=4 and 0<=a.followups<=4 and re.fullmatch('[a-z0-9-]+',a.label) and 0<=a.doc_tokens<=160*1024 and 128<=a.cap<=4096
    bench(a,run)
