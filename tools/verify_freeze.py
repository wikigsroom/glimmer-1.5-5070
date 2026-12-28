"""Offline, standard-library verification for the frozen 5070 run. Never opens a network connection."""
import csv
import hashlib
import json
import math
import re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
E = ROOT / 'evidence'


def require(condition, what):
    if not condition:
        raise ValueError(what)


def read(path):
    return json.loads(path.read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ratio(rows, num, den):
    return sum(float(r[num]) for r in rows) / sum(float(r[den]) for r in rows)


def compare(x, y, label, tol=1e-7):
    require(math.isclose(float(x), float(y), abs_tol=tol, rel_tol=1e-8), (label, x, y))


def grouped(rows, *keys):
    out = defaultdict(list)
    for x in rows:
        out[tuple(x[k] for k in keys)].append(x)
    return out


def verify():
    info = read(ROOT/'freeze/release.json')
    require(datetime.fromisoformat(info['frozen_at']).utcoffset().total_seconds()==28800,'wrong timezone')
    require(sha(ROOT/'patches/muse-max1.patch')==info['engine']['patch_sha256'],'patch changed')
    require(read(ROOT/'freeze/toolchain/src.json')['origin_commit']==info['engine']['source_commit'],'source mismatch')
    runs = {f.stem:read(f) for f in (E/'runs').glob('*.json')}
    tables = {}
    for key, meta in read(E/'tables.json').items():
        f=E/(key+'.csv')
        require(sha(f)==meta['sha256'],f'CSV was modified: {key}')
        with f.open(encoding='utf-8-sig',newline='') as stream:
            rows=list(csv.DictReader(stream))
        require(len(rows)==meta['rows'], key)
        for x in rows:
            require((x.get('run') or x.get('测试目录')) in runs, (key,x))
        tables[key]=rows
    print('tables:',len(tables),'run records:',len(runs),'CSV rows (overlapping):',sum(map(len,tables.values())))
    for name,run in runs.items():
        require(name==run['run_id'] and datetime.fromisoformat(run['local_start']).strftime('%Y%m%d-%H%M%S')==name[:15],name)
        for row in run['summary'] or []:
            if 'pooled_tps' in row:
                compare(row['output_tokens']/row['total_s'],row['pooled_tps'],name)
            elif 'total_tps' in row:
                compare(row['output']/row['wall'],row['total_tps'],name)
            elif 'timings' in row and 'seconds' in row:
                compare(row['usage']['completion_tokens']/row['seconds'],row['tps'],name)
    solo=tables['solo'];hashes={}
    require(len(solo)==65 and len(set((r['profile'],r['case']) for r in solo))==65,'duplicate solo case')
    for r in solo:
        run=runs[r['run']];key=r['case'];x=next(x for x in run['summary'] if x['label']==key)
        require(run['ready']['slot_ctx']==[262144] and run['recorded_state']=='complete' and run['modalities']['vision'] and run['strengths']['xhigh']==512, r['run'])
        require(x['effort']=='xhigh' and x['http']==200 and x['done'] and x['cache_prompt'] is False and x['timings']['cache_n']==0 and int(r['cache'])==0, key)
        require(r['sha256']==hashes.setdefault(key,x['request_sha256'])==x['request_sha256'],key)
        require(int(r['input'])==x['timings']['prompt_n']==x['usage']['prompt_tokens'] and int(r['output'])==x['timings']['predicted_n']==x['usage']['completion_tokens'],key)
        compare(x['seconds'],r['wall'],key);compare(x['tps'],r['e2e'],key);compare(x['timings']['predicted_per_second'],r['decode'],key)
        if key.startswith('fixed'):
            require(x['finish']=='length' and x['visible_chars']==0 and int(r['output'])==512,key)
        else:
            require(x['finish']=='stop' and x['visible_chars']>0 and x['correct'] is not False,key)
    for mode,run_id in [('max',info['solo_max']['primary']),('restart',info['solo_max']['restart'])]:
        rr=[r for r in solo if r['profile']==mode];log=(E/'logs'/(run_id+'.txt')).read_text(encoding='utf8')
        decisions=re.findall(r'MUSE_ROUTE kv=(\w+) input=(\d+) limit=(-?\d+) margin=512 ctx=262144',log)
        require(len(decisions)==len(rr) and 'splits = 2,' in log and 'splits = 314,' in log,mode)
        for (actual,inp,limit),r in zip(decisions,rr):
            expected='cuda32768' if int(limit)>0 and int(inp)+int(limit)<=32256 else 'full262144'
            require(actual==expected==r['route'] and inp==r['input'] and int(limit)==int(r['limit'] or -1),r['case'])
        require(Counter((int(r['accepted']),int(r['draft'])) for r in rr if int(r['draft']))==Counter((int(a),int(n)) for a,n in re.findall(r'draft acceptance\s*=\s*[.\d]+\s*\(\s*(\d+) accepted /\s*(\d+) generated',log)),mode+' draft count')
        if mode=='max':require(len(rr)==24 and sum(r['correct']=='True' for r in rr)==17,'label checks')
    for (mode,),rows in grouped(solo,'profile').items():
        for title,subset in [('pair',[r for r in rows if r['case'] in ('prose','code')]),('fixed',[r for r in rows if r['case'].startswith('fixed')]),('new',[r for r in rows if r['case'].startswith('fresh_')]),('questions',[r for r in rows if re.fullmatch('q[1-8]',r['case'])])]:
            if subset:print(f"{mode:8} {title:10} {ratio(subset,'output','wall'):6.2f} TPS  {sum(float(r['wall']) for r in subset):7.2f}s")
    perf=tables['perf'];require(len(perf)==79 and sum(int(r['requests']) for r in perf)==sum(int(r['pass_count']) for r in perf)==256,'PERF score')
    pairs={}
    for r in perf:
        item=next(x for x in runs[r['run']]['summary'] if x['phase']==r['phase'])
        require(item['input_sha']==pairs.setdefault((r['suite'],r['phase']),item['input_sha']),'unpaired input')
        compare(item['wall'],r['wall_s'],r['phase']);compare(item['output'],r['output'],r['phase'])
        compare(item['resources']['avg_power']*item['wall']/3600,r['gpu_wh'],r['phase'])
        compare(item['total_tps'],r['tps'],r['phase'])
    for (mode,),rows in grouped(perf,'profile').items():
        hot=[r for r in rows if r['phase'] in ('long4-q1','long4-q2')]
        print(f"PERF {mode:10} {sum(int(r['pass_count']) for r in rows)} labels {ratio(rows,'output','wall_s'):.2f} TPS {sum(float(r['wall_s']) for r in rows):.2f}s {sum(float(r['gpu_wh']) for r in rows):.2f} GPU Wh",'hot: %.2f'%ratio(hot,'output','wall_s') if hot else '')
    for (mode,n),rr in grouped(tables['context128'],'profile','slots').items():
        rates=[ratio([r for r in rr if r['stage']==stage],'total_output','combined_s') for stage in ('cold','resident','hit')]
        print('128K',mode,n,'cold / resident / hit',*(round(v,2) for v in rates))
    for (mode,n),rr in grouped(tables['xhigh'],'spec','clients').items():
        print('256K',mode,n,'fresh / followup',*(round(ratio([r for r in rr if r['phase']==k],'out','seconds'),2) for k in ('fresh','followup')))
    for k in ('speculation','draft-placement'):
        for row in tables[k]:
            records=runs[row['run']]['summary'];matches=[s for s in records if s['case']==row['workload'] and s['clients']==int(row['clients'])]
            require(len(matches)==1,row['run']);compare(matches[0]['pooled_tps'],row['TPS'],k,.0051)
    for r in tables['shared32']:
        compare(float(r['output'])/float(r['wall_s']),r['tps'],'32K rounded wall',.012)
    top=max(tables['shared32'],key=lambda r:float(r['tps']))
    x=next(r for r in runs[top['run']]['summary'] if r['clients']==40)
    require(x['success']==80 and x['cached_tokens']==0 and x['output_tokens']==40960,'40 lane counts')
    compare(x['pooled_tps'],436.96,'40 lane throughput',.0051)
    print(f"40 clients: {x['output_tokens']} / {x['total_s']:.6f} s = {x['pooled_tps']:.2f} TPS")
    page=(ROOT/'BENCHMARK.md').read_text(encoding='utf8')
    scale=[r for r in tables['scale'] if r['测试目录'].endswith('-scale')]
    require(len(scale)==14 and sum(int(r['成功数']) for r in scale)==348,'fixed slot totals')
    for (n,),pair in grouped(scale,'并发').items():
        cells=next(line for line in page.splitlines() if line.startswith('| '+n+' | ') and line.count('|')==7)
        fields=[f.strip() for f in cells.strip('|').split('|')]
        for i,model in enumerate(('Fit','MaxQ')):
            r=next(r for r in pair if r['模型']==model)
            compare(r['总TPS'],fields[1+i],'scale throughput')
            compare(r['每路平均端到端TPS'],fields[3+i],'scale mean')
            compare(r['首个正文中位秒（有正文）'],fields[5].split('/')[i],'first visible',.0051)
    for path in ROOT.glob('*.md'):
        for ref in re.findall(r'\]\(([^)]+)\)',path.read_text(encoding='utf8')):
            if ref.startswith(('https://','http://','#')):continue
            require((path.parent/ref.split('#')[0]).exists(),(path,ref))
    fp=ROOT/'freeze/SHA256SUMS'
    require(fp.is_file(),'Missing freeze/SHA256SUMS')
    if fp.exists():
        lines=fp.read_text(encoding='utf8').splitlines()
        require(len(lines) > 100 and len(set(l.split('  ',1)[1] for l in lines))==len(lines),'Missing or duplicate checksums')
        for line in lines:
            val,name=line.split('  ',1);f=ROOT/name
            require(f.resolve().is_relative_to(ROOT) and not f.is_symlink() and f.is_file(),name)
            # Hash canonical Git text bytes; keep CSV, patches and upstream notices byte-exact.
            buf=f.read_bytes()
            if f.suffix not in ('.csv','.patch') and not name.startswith('notices/'):
                buf=buf.replace(b'\r\n',b'\n')
            require(hashlib.sha256(buf).hexdigest()==val, name+' differs from frozen snapshot')
        print('SHA256SUMS checked:',len(lines))
    print('PASS: offline evidence check; no model, GPU or network needed.')


if __name__ == '__main__':
    verify()
