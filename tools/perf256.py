"""MUSE performance profiles: preserve the text weights, Q8 KV, projector, context and XHigh."""
from mm256 import CTX, ROOT, build as original, verify_template, available, MODELFILE, PROJ
from benchmark import get, local_env, close_proc


def build_perf(port, *, layout='ffn18', ub=128, ng=False, slots=4, cache=4096, load='mmap', draft=8):
    if slots!=4 or ub not in (64,128,256) or not 1024<=cache<=8192 or load not in ('mmap','none') or draft not in (4,8):
        raise ValueError('Unmeasured parameter range')
    if layout not in ('base','ram','ffn14','ffn16','ffn18','ffn20','layers42','layers43','layers44','layers45','layers46','hybrid','hybrid2','hybrid3','hybrid4','hybrid5','hybrid6'):
        raise ValueError('Unknown layout')
    cmd=original(port,slots,'room' if layout in ('base','hybrid','hybrid2','hybrid3','hybrid4','hybrid5','hybrid6') else 'gpu',ub,ng,2,512,False)
    cmd[cmd.index('--cache-ram')+1]=str(cache)
    cmd[cmd.index('--no-cache-idle-slots')]='--cache-idle-slots'
    cmd[cmd.index('--load-mode')+1]=load
    if ng:cmd[cmd.index('--spec-ngram-mod-n-max')+1]=str(draft)
    if layout.startswith('ffn'):cmd+=['--n-cpu-ffn',layout[3:]]
    if layout.startswith('layers'):cmd[cmd.index('-ngl')+1]=layout[6:]
    if layout=='ram':cmd+=['--no-kv-offload']
    if layout.startswith('hybrid'):
        cmd[cmd.index('-ngl')+1]=str({'hybrid':47,'hybrid2':46,'hybrid3':48,'hybrid4':45,'hybrid5':50,'hybrid6':51}[layout])
    return cmd
