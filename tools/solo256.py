"""Single-request Muse profiles. Keep active K/V, but no cross-request prompt/state reuse."""
from mm256 import build, ROOT, CTX


def command_for(port,placement='reserve',draft=0,ub=128,ctx=CTX):
    if placement not in ('ramkv','reserve','full','ffn10','ffn12','ffn14','room') or draft not in (0,4,8) or ctx not in (32768,262144) or ub not in (64,128,256):
        raise ValueError('unknown profile or unsupported size')
    layout={'ramkv':'hostkv','reserve':'reserve','room':'room'}.get(placement,'gpu')
    c=build(port,1,layout,ub,bool(draft),0,512,False)
    c[c.index('--cache-prompt')]='--no-cache-prompt'
    c[c.index('--load-mode')+1]='none'
    c[c.index('-c')+1]=str(ctx)
    i=c.index('--kv-unified-per-slot');del c[i:i+2]
    c[c.index('--kv-unified')]='--no-kv-unified'
    if placement.startswith('ffn'):c+=['--n-cpu-ffn',placement[3:]]
    if draft:c[c.index('--spec-ngram-mod-n-max')+1]=str(draft)
    return c
