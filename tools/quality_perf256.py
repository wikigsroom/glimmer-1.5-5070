"""Held-out mixed reasoning and image regression. Scores final labels, not private reasoning text."""
import json, hashlib, statistics, time, sys, argparse
from unittest.mock import patch
import mm256_pilot as pilot
from mm256_pilot import bench, wave, guard, COLORS, say, telemetry, dump
from mm256_load import document,counts
from bench_perf256 import payload
from perf256 import build_perf,original


def quality(a,port,d,m,part,frames):
    assert m['modalities']['vision'] and [m['template'][x]['strength'] for x in ['default','high','xhigh']]==[512,256,512]
    summary=[]
    def run(tag,ps):
        guard();part[0]=tag
        with patch.dict(COLORS,{x[0]:None for x in ps}):b=wave(port,ps)
        b['phase']=tag;b['input_sha']=[hashlib.sha256(json.dumps(x[2],sort_keys=True,ensure_ascii=False).encode()).hexdigest() for x in ps]
        sample=[x for x in frames if x['part']==tag];b['resources']=telemetry(sample)
        if sample:b['resources'].update(ram_floor=min(x['ram'] for x in sample),commit_floor=min(x['commit'] for x in sample),avg_power=statistics.mean(x['watts'] for x in sample))
        dump(d/(tag+'.json'),b);assert b['success']==len(ps)
        item={k:v for k,v in b.items() if k!='rows'};item.update(stops=sum(r['finish']=='stop' for r in b['rows']),draft=sum(r['timings'].get('draft_n',0) for r in b['rows']),accepted=sum(r['timings'].get('draft_n_accepted',0) for r in b['rows']))
        summary.append(item);dump(d/'summary.json',summary);part[0]='prepare'
        say(tag,'correct',b['correct'],'of',b['clients'],'in',b['prompt'],'reuse',b['cached'],'output',b['output'],'TPS',round(b['total_tps'],2),'visible',b['answer'],'wall',round(b['wall'],2),'accepted',item['accepted'],'of',item['draft'])
    part[0]='prepare';guard()
    # Four documents with the only routing record in different interior positions. Do not disclose the answer in the question.
    keys=['LAKE','FOREST','COAST','CREEK']; codes=['FALCON-493','BIRCH-872','PANDA-615','DUNE-237'];idxs=[3,2,1,0]
    docs=[]
    for i,size in enumerate(counts(131072,4,True)):
        s=document(port,613,i,size);s=s[s.index('\n')+1:];pos=s.find('\n',int(len(s)*[.27,.49,.71,.18][i]))
        docs.append('Survey district '+str(37+i)+'. Find the unique ROUTING record for this archive.\n'+s[:pos]+'\nROUTING '+keys[i]+' destination code = '+codes[i]+'\n'+s[pos:])
    for rep in (0,1):
        requests=[]
        for i in range(4):
            target=codes[i]+'-'+list(COLORS)[idxs[i]]
            e,sha,obj=payload(i,target,'',3072,idxs[i]);parts=obj['messages'][0]['content'];parts.insert(0,{'type':'text','text':docs[i]+'\nEND OF ARCHIVE.\n'})
            parts[-1]['text']='The image is a color swatch. The text archive and the image are independent inputs. Use the destination code exactly as printed in the unique ROUTING line. The suffix is the English name of the color in the center of the solid circle, not the white margin. Choose a color from RED, BLUE, ORANGE, GREEN, BLACK, PINK, PURPLE, YELLOW. Join the code and color using one ASCII hyphen. Preserve the original hyphen already inside the destination code and all digits, and do not add spaces or any commentary. Return precisely one uppercase string. This is a data extraction and visual recognition task, not creative writing.\n'+('Provide the combined label for '+keys[i]+'.' if rep==0 else 'Give the exact label again for station '+keys[i]+'.')
            requests.append((e,sha,obj))
        run('joint'+str(rep),requests)
    work=[('154','仓库有18箱每箱12本书。借出三分之一，又归还10本，现有多少本？只答阿拉伯数字。'),('11','What is the value of sum(j for j in range(1, 8) if j % 3 == 1) - 1? Reply only with a numeral.'),('WEST','Only the middle gate opens. The sign marked WEST is between NORTH and EAST. Return only the label of the open gate.'),('2028-02-29','What is the calendar date exactly one day after February 28, 2028? Give YYYY-MM-DD only.')]
    run('reason',[payload(i,answer,q,3072) for i,(answer,q) in enumerate(work)])
    # Code, numeric precision, Chinese and image checks using naturally terminated outputs.
    more=[('35','What does Python print: print(sum([i*i for i in range(1, 7) if i % 2]))? Output just the integer.'),('0.375','Express three eighths as a decimal. Only output the decimal number.'),('杭州','已知杭州在浙江，南京在江苏。如果我只能去浙江，在杭州和南京之间应选哪里？仅输出中文城市名。')]
    run('fresh',[payload(i,answer,q,3072) for i,(answer,q) in enumerate(more)]+[payload(3,'YELLOW','Name the color inside the circle. Respond in uppercase English with only the color.',3072,5)])

if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf8',errors='replace')
    p=argparse.ArgumentParser();p.add_argument('profile',choices=['previous','plain','d4','d8','ffn16','ffn14']);a=p.parse_args()
    a.slots=4;a.ub=128;a.layout=a.profile if a.profile in ('ffn14','ffn16') else 'base';a.ngram=a.profile in ('d4','d8','ffn16','ffn14');a.draft=4 if a.profile in ('d4','ffn14') else 8;a.label='held-'+a.profile;a.image_tokens=512;a.checkpoints=2;a.q5=False
    def cmd(port,*other):
        if a.profile=='previous':return original(port,4,'room',128,False,2,512,False)
        return build_perf(port,layout=a.layout,ng=a.ngram,load='none',draft=a.draft)
    with patch('mm256_pilot.build',cmd):bench(a,quality)
