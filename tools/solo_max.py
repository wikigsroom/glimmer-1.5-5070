"""Single-slot high-throughput trials, no reduced contexts, no cache priming. Standard library at runtime."""
from solo_machine import masks
from solo256 import command_for
from mm256 import ROOT, CTX


def config(port, *, device='ramkv', t=6, tb=6, pin='none', draft=4, ub=128, load='none', poll=50, no_op=False, match=24, draft_min=3):
    if t not in (1,2,3,4,5,6,8,10,12,16) or tb not in (4,6,8,10,12,16) or pin not in ('none','cores') or draft not in (0,2,3,4,6,8,12) or not 0<=poll<=100 or load not in ('none','mmap') or not 16<=match<=64:raise ValueError('invalid configuration')
    cmd=command_for(port,device,4 if draft else 0,ub,CTX)
    def val(k,n):cmd[cmd.index(k)+1]=str(n)
    val('--load-mode',load);val('-t',t);cmd+=['-tb',str(tb),'--poll',str(poll)]
    if pin=='cores':
        m=masks();mask=m['p'+str(t)] if t<=6 else m['phys']
        if t>10 or tb not in (6,10):raise ValueError('invalid physical core counts')
        cmd+=['--cpu-mask',hex(mask),'--cpu-mask-batch',hex(m['phys'] if tb==10 else m['p6']),'--cpu-strict','1','--cpu-strict-batch','1']
    if no_op:cmd+=['--no-op-offload']
    if draft:
        val('--spec-ngram-mod-n-max',draft);val('--spec-ngram-mod-n-min',min(draft_min,draft));val('--spec-ngram-mod-n-match',match)
    return cmd
