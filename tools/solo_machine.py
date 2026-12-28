"""Read actual logical cores in the current group, supported build tools and CPU tuning flags."""
import ctypes as ct, struct, subprocess as sp, shutil,sys,os
from pathlib import Path
from setup_cuda import DEST

def topology():
    k=ct.WinDLL('kernel32',use_last_error=True);fn=k.GetLogicalProcessorInformationEx
    fn.argtypes=[ct.c_int,ct.c_void_p,ct.POINTER(ct.c_uint32)];fn.restype=ct.c_int
    n=ct.c_uint32();fn(0,None,ct.byref(n));buf=ct.create_string_buffer(n.value)
    if not fn(0,buf,ct.byref(n)):raise ct.WinError(ct.get_last_error())
    data=buf.raw;idx=0;cores=[]
    while idx+32<=len(data):
        rel,size=struct.unpack_from('<II',data,idx);assert size>=32 and rel==0
        flags,eff=struct.unpack_from('BB',data,idx+8);num=struct.unpack_from('<H',data,idx+30)[0];assert num==1
        mask,grp=struct.unpack_from('<QH',data,idx+32);assert grp==0
        cores.append(dict(mask=mask,logical=[j for j in range(64) if mask&(1<<j)],class_id=eff,smt=bool(flags&1)))
        idx+=size
    return cores

def masks():
    cores=topology();unique=sorted({c['class_id'] for c in cores})
    p=[c for c in cores if (c['class_id']==unique[-1] if len(unique)>1 else c['smt'])]
    if len(p)!=6 or len(cores)!=10:raise ValueError('unexpected topology')
    return {'p6':sum(1<<c['logical'][0] for c in p),'p4':sum(1<<c['logical'][0] for c in p[:4]),'p3':sum(1<<c['logical'][0] for c in p[:3]),'p2':sum(1<<c['logical'][0] for c in p[:2]),'phys':sum(1<<c['logical'][0] for c in cores)}
if __name__=='__main__':
    print(topology());print({k:hex(v) for k,v in masks().items()})
    for tool in ['cmake','nvcc','clang','cl','clang++','zig','ninja','g++','x86_64-w64-mingw32-g++','llvm-dlltool','dumpbin','lld-link','make']:print(tool,shutil.which(tool))
    vswhere=Path(os.environ['ProgramFiles(x86)'])/'Microsoft Visual Studio/Installer/vswhere.exe'
    if vswhere.is_file():print('vs',sp.check_output([str(vswhere),'-products','*','-requires','Microsoft.VisualStudio.Component.VC.Tools.x86.x64','-property','installationPath']))
    print('vswhere',vswhere.is_file(),'CUDA',os.environ.get('CUDA_PATH'),'MSVC SDK',(Path(os.environ['ProgramFiles(x86)'])/'Windows Kits/10/Include').is_dir())
    h=sp.run([str(DEST/'llama-server.exe'),'--help'],cwd=DEST,capture_output=True,timeout=30,check=True);ls=(h.stdout+h.stderr).decode('utf8','replace').splitlines()
    for i,l in enumerate(ls):
        if l.startswith('-') and any(w in l for w in ['--cpu-mask','--cpu-strict','--poll','--threads ','--threads-batch','--kv-offload','--kv-type','--swa','--cache-type','--no-op-offload','--tensor-split','--device']):print(l[:137],ls[i+1].strip()[:112])
