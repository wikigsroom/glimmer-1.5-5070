"""Compare real Muse inference profiles on localhost. No raw reasoning is retained."""
import argparse, hashlib, json, re, statistics, sys, time
from unittest.mock import patch
from types import SimpleNamespace
import mm256_pilot as pilot
from mm256_pilot import bench, body, wave, guard, dump, say, telemetry, post, COLORS
from mm256_load import document, counts
from perf256 import build_perf,CTX
from ctx256 import memory


def payload(lane,expected,prompt,limit=1536,idx=None):
    if idx is not None:
        _,sha,request=body(lane,idx,limit)
        content=request['messages'][0]['content']
        content[-1]['text']=prompt
    else:
        sha='';request={'model':'muse-local','max_tokens':limit,'temperature':0,'seed':130+lane,'reasoning_effort':'xhigh','cache_prompt':True,'stream':True,'stream_options':{'include_usage':True},'messages':[{'role':'user','content':prompt}]}
    request.pop('id_slot',None)
    return expected,sha,request


def auto(p):
    p[2].pop('id_slot',None)
    return p


def tests(a,port,d,m,part,frames):
    assert m['modalities']['vision'] and [m['template'][k]['strength'] for k in ('default','high','xhigh')]==[512,256,512]
    outputs=[]
    def run(label,pl,*,min_in=0,cutoff=1400):
        part[0]='prepare';before=guard();part[0]=label
        if any(x[2]['reasoning_effort']!='xhigh' for x in pl):raise AssertionError('invalid request')
        with patch.dict(COLORS,{t[0]:None for t in pl}):b=wave(port,pl)
        sample=[x for x in frames if x['part']==label]
        b['phase']=label;b['resources']=telemetry(sample);b['input_sha']=[hashlib.sha256(json.dumps(x[2],sort_keys=True,ensure_ascii=False).encode()).hexdigest() for x in pl]
        if sample:
            b['resources'].update(ram_floor=min(x['ram'] for x in sample),commit_floor=min(x['commit'] for x in sample),avg_power=statistics.mean(x['watts'] for x in sample))
        dump(d/(label+'.json'),b)
        if b['success']!=len(pl):raise RuntimeError('HTTP/stream failure: '+str([r.get('error','unverified') for r in b['rows'] if not r['ok']])[:140])
        assert all(r['prompt']==r['cache']+r['timings']['prompt_n'] and r['output']==r['timings']['predicted_n'] for r in b['rows']) and b['prompt']>=min_in
        item={k:v for k,v in b.items() if k!='rows'};item.update(stops=sum(r['finish']=='stop' for r in b['rows']),draft=sum(r['timings'].get('draft_n',0) for r in b['rows']),accepted=sum(r['timings'].get('draft_n_accepted',0) for r in b['rows']))
        outputs.append(item);dump(d/'summary.json',outputs)
        say(label,'%d/%d correct'%(b['correct'],len(pl)),'in',b['prompt'],'cached',b['cached'],'out',b['output'],'TPS %.2f decode %.2f TTFT %.2f visible %s wall %.2f'%(b['total_tps'],b['decode'],b['ttft'],round(b['answer'],2) if b['answer'] else '-',b['wall']),'draft',item['accepted'],item['draft'],'free',memory())
        if b['wall']>cutoff:raise RuntimeError('unusable latency on '+label)
        return b
    if a.plan in ('probe','all','quality'):
        text=document(port,304,1,3072)
        # Leave a checkpoint in the shared prefix even with compact sliding attention.
        first='ALMANAC R-314. Report the final station code in the data below.\n'+text+'\nFinal station code: KESTREL-751.\n'
        def question(x):return first+x+' Respond using only the code, no punctuation or other text.'
        run('A1',[payload(0,'KESTREL-751',question('Give the final station code.'))],cutoff=150)
        run('B',[payload(0,'138','Compute 17 * 9 - 15. Reply with the number alone.')],cutoff=110)
        run('A2',[payload(0,'KESTREL-751',question('What was the station code?'))],cutoff=150)
        run('qa',[payload(0,'42','A tray has 6 columns with 9 apples each. Remove two apples from each column. How many remain? Return only the integer.'),payload(1,'13','Evaluate this Python expression: sum(i*i for i in range(2, 4)). Return only the integer.'),payload(2,'C','从规则推断：A排在B之前，B排在C之前，D排在A之前。最后一个是谁？只输出一个大写字母。'),payload(3,'BLUE','What color is the circle? Return only the English color name in uppercase.',idx=1)],cutoff=210)
        if a.plan=='probe':return
    if a.plan in ('long','all'):
        for n in a.levels:
            sizes=counts(131072,n,True);part[0]='prepare';guard();docs=[document(port,100+17*n,i,x) for i,x in enumerate(sizes)]
            for h in range(a.followups+1):
                run(f'long{n}-q{h}',[auto(body(i,i,1536,docs[i],h)) for i in range(n)],min_in=131072)
            if a.revisit:
                run(f'swap{n}',[payload(0,'18','How many minutes are there in three tenths of an hour? Reply with just the integer.')])
                run(f'back{n}',[auto(body(i,i,1536,docs[i],1)) for i in range(n)],min_in=131072)
    if a.plan in ('quality','all'):
        for j in range(2):
            pl=[]
            for i in range(4):
                x=auto(body(i,(i+3*j)%8,1536,'Station notes, an outdoor archive about a local community and a river.\n',j))
                pl.append(x)
            run(f'vision{j}',pl)
    if a.plan in ('text','all'):
        from load_client import wave as textwave
        for n in (1,4):
            part[0]='prepare';guard();name='text'+str(n);part[0]=name
            def req(label,lane,limit):
                tasks=['黄昏时的河岸','春天的菜市场','冬夜的山路','雨天的车站']
                return {'model':'muse-local','max_tokens':limit,'temperature':0,'seed':1234+lane,'reasoning_effort':'xhigh','cache_prompt':False,'stream':True,'stream_options':{'include_usage':True},'messages':[{'role':'user','content':'请写一篇至少一千五百字的中文散文，主题是'+tasks[lane]+'。用气味、声音与人物行动呈现场景，不要提纲，直接写正文。'}]}
            with patch('load_client.request_body',req):b=textwave(port,n,name,512,420)
            dump(d/(name+'.json'),b);assert b['success']==n and b['total_output']==n*512
            say(name,'512 fixed tokens total TPS',round(b['tps'],2),'visible',b['answer_count'],'of',n)


def main():
    p=argparse.ArgumentParser();p.add_argument('layout');p.add_argument('--plan',choices=['all','probe','quality','text','long'],default='probe');p.add_argument('--ngram',action='store_true');p.add_argument('--load',default='mmap',choices=['mmap','none']);p.add_argument('--ub',type=int,default=128);p.add_argument('--draft',type=int,choices=[4,8],default=8);p.add_argument('--cram',type=int,default=4096);p.add_argument('--levels',type=int,choices=[1,2,4],nargs='+',default=[4]);p.add_argument('--followups',type=int,choices=[1,2,3],default=2);p.add_argument('--revisit',action='store_true')
    a=p.parse_args();a.label='perf-'+a.plan+('-ng' if a.ngram else '-plain');a.slots=4;a.checkpoints=2;a.image_tokens=512;a.q5=False
    def cmd(port,*unused):return build_perf(port,layout=a.layout,ub=a.ub,ng=a.ngram,cache=a.cram,load=a.load,draft=a.draft)
    with patch('mm256_pilot.build',cmd):bench(a,tests)
if __name__=='__main__':main()
