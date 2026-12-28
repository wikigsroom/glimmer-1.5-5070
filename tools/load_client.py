"""Local-only streaming load generator. Does not log reasoning or answer text."""
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from threading import Barrier
from statistics import mean, median
from math import ceil
from time import perf_counter
import json

HOST='127.0.0.1'
TOPICS=['湖畔的清晨','冬日的书店','雨后的公园','夜晚的车站','海边的小镇','初夏的山林','秋日的稻田','雪后的花园']


def request_body(label, lane, limit):
    topic=TOPICS[lane%len(TOPICS)]
    prompt=(f'{label}-{lane:02d}。以“{topic}”为题，写一篇至少一千字的中文散文。'
            '从一个近景开头，描写光线、声音与人在其中的活动。不要解释任务，也不要列提纲，直接从正文开始。')
    return {'model':'muse-local','messages':[{'role':'user','content':prompt}], 'temperature':0, 'seed':1234+lane,
            'max_tokens':limit,'stream':True,'stream_options':{'include_usage':True},'cache_prompt':False,
            'reasoning_effort':'low','return_progress':False}


def one(port, barrier, label, lane, limit, timeout):
    conn=HTTPConnection(HOST,port,timeout=timeout)
    data=json.dumps(request_body(label,lane,limit),ensure_ascii=False).encode('utf-8')
    info={'lane':lane,'ok':False}; first=answer=None; count=visible=0; timings={}; usage={}; finish=None; done=False
    barrier.wait(timeout=20)
    t0=perf_counter(); info['start']=t0
    try:
        conn.request('POST','/v1/chat/completions',body=data,headers={'Content-Type':'application/json','Accept':'text/event-stream'})
        response=conn.getresponse(); info['http']=response.status
        if response.status!=200:
            raise RuntimeError(f'HTTP {response.status} '+response.read(450).decode(errors='replace'))
        for line in response:
            now=perf_counter()
            if not line.startswith(b'data:'):continue
            part=line[5:].strip()
            if part==b'[DONE]':done=True; break
            if not part:continue
            event=json.loads(part)
            if 'error' in event: raise ValueError(str(event['error'])[:350])
            timings=event.get('timings') or timings
            usage=event.get('usage') or usage
            for choice in event.get('choices',[]):
                delta=choice.get('delta') or {}
                content=delta.get('content') or ''
                reasoning=delta.get('reasoning_content') or delta.get('reasoning') or ''
                if content or reasoning:
                    first=first or now; count+=1
                if content.strip():
                    answer=answer or now; visible+=len(content)
                finish=choice.get('finish_reason') or finish
        end=perf_counter()
        tokens=usage.get('completion_tokens',timings.get('predicted_n',0))
        n_in=usage.get('prompt_tokens',timings.get('prompt_n',0))
        if not done or first is None or not tokens or not finish: raise ValueError(f'Incomplete stream: done={done}, events={count}, usage={usage}, finish={finish}')
        if not (0 < tokens <= limit):raise ValueError('Invalid completion count')
        dt=end-t0
        info.update(ok=True,end=end,seconds=dt,ttft_s=first-t0,answer_s=answer-t0 if answer else None,finish=finish,
                    output_tokens=tokens,prompt_tokens=n_in,stream_chunks=count,visible_chars=visible,usage=usage,
                    e2e_tps=tokens/dt,stream_tps=(tokens-1)/max(1e-6,end-first),timings=timings)
    except Exception as exc:
        info.update(end=perf_counter(),error=str(exc)[:500])
    finally:
        conn.close()
    return info


def wave(port,concurrency,label,limit=128,timeout=120):
    barrier=Barrier(concurrency)
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        futures=[pool.submit(one,port,barrier,label,lane,limit,timeout) for lane in range(concurrency)]
        rows=[f.result() for f in futures]
    start=min(r['start'] for r in rows); sec=max(r['end'] for r in rows)-start
    for r in rows:
        r['start_offset_s']=r.pop('start')-start; r['end_offset_s']=r.pop('end')-start
    good=[r for r in rows if r['ok']]; total=sum(r['output_tokens'] for r in good)
    d={'label':label,'clients':concurrency,'token_cap':limit,'success':len(good),'total_output':total,'elapsed_s':sec,
       'tps':total/sec,'max_start_skew_ms':1000*max(r['start_offset_s'] for r in rows),'requests':rows}
    if good:
        d['mean_user_tps']=mean(r['e2e_tps'] for r in good)
        d['median_ttft_s']=median(r['ttft_s'] for r in good)
        d['median_stream_tps']=median(r['stream_tps'] for r in good)
        d['answer_count']=sum(r['answer_s'] is not None for r in good)
    return d


def stats(waves):
    if not waves or len({w['clients'] for w in waves})!=1: raise ValueError('expected a single concurrency level')
    rows=[r for w in waves for r in w['requests'] if r['ok']]
    if not rows:raise RuntimeError('no valid responses')
    server_rates=[r['timings']['predicted_per_second'] for r in rows if r['timings'].get('predicted_per_second')]
    lat=sorted(r['ttft_s'] for r in rows); ans=[r['answer_s'] for r in rows if r['answer_s'] is not None]
    elapsed=sum(w['elapsed_s'] for w in waves); n=sum(w['total_output'] for w in waves)
    return dict(clients=waves[0]['clients'],rounds=len(waves),success=len(rows),submitted=sum(w['clients'] for w in waves),output_tokens=n,
                total_s=elapsed,pooled_tps=n/elapsed,median_wave_tps=median(w['tps'] for w in waves),peak_wave_tps=max(w['tps'] for w in waves),
                mean_user_tps=mean(r['e2e_tps'] for r in rows),median_stream_tps=median(r['stream_tps'] for r in rows),
                median_server_decode_tps=median(server_rates) if server_rates else None,
                median_ttft_s=median(lat),p95_ttft_s=lat[ceil(.95*len(lat))-1],median_answer_s=median(ans) if ans else None,
                with_visible_answer=len(ans),median_duration_s=median(r['seconds'] for r in rows),mean_prompt_tokens=mean(r['prompt_tokens'] for r in rows),
                capped=sum(r['finish']=='length' for r in rows),max_skew_ms=max(w['max_start_skew_ms'] for w in waves))
