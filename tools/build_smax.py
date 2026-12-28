"""Native x64 C/C++ build, no CUDA toolkit: same-tag GGML dynamic CUDA plugin; no external downloads."""
import subprocess as sp,os,sys,time,shutil,hashlib,json
from pathlib import Path
from prepare_smax import BASE
from sources import ROOT,PROXY
from setup_cuda import DEST,digest
CMAKE=BASE/'cmake/bin/cmake.exe';NINJA=BASE/'ninja/ninja.exe';LLVM=BASE/'llvm/bin';OUT=BASE/'build-max1';SRC=BASE/'src';TEMP=BASE/'tmp'

def main():
    TEMP.mkdir(exist_ok=True);OUT.mkdir(exist_ok=True)
    env=dict(os.environ);env.update(TEMP=str(TEMP),TMP=str(TEMP),HTTPS_PROXY=PROXY,HTTP_PROXY=PROXY,NO_PROXY='localhost,127.0.0.1')
    env['PATH']=os.pathsep.join([str(LLVM),str(CMAKE.parent),str(NINJA.parent),env['PATH']])
    def execute(args,phase):
        log=BASE/(phase+'-'+time.strftime('%Y%m%d-%H%M%S')+'.txt');print(phase,log,flush=True)
        with log.open('xb') as f:r=sp.run(args,env=env,cwd=BASE,stdout=f,stderr=sp.STDOUT)
        if r.returncode:raise SystemExit(r.returncode)
    if 'config' in sys.argv:
        flags=['CMAKE_BUILD_TYPE=Release','CMAKE_MAKE_PROGRAM='+NINJA.as_posix(),'CMAKE_C_COMPILER='+(LLVM/'clang.exe').as_posix(),'CMAKE_CXX_COMPILER='+(LLVM/'clang++.exe').as_posix(),'CMAKE_RC_COMPILER='+(LLVM/'llvm-rc.exe').as_posix(),'CMAKE_CXX_FLAGS_RELEASE=-O2 -DNDEBUG -D_WIN32_WINNT=0x0A00 -DWINVER=0x0A00','CMAKE_C_FLAGS_RELEASE=-O3 -DNDEBUG -D_WIN32_WINNT=0x0A00 -DWINVER=0x0A00','GGML_BACKEND_DL=ON','BUILD_SHARED_LIBS=ON','GGML_CUDA=OFF','GGML_NATIVE=OFF','GGML_AVX_VNNI=ON','GGML_AVX2=ON','GGML_FMA=ON','GGML_F16C=ON','GGML_OPENMP=OFF','GGML_CCACHE=OFF','LLAMA_ALL_WARNINGS=OFF','GGML_ALL_WARNINGS=OFF','LLAMA_BUILD_APP=OFF','LLAMA_BUILD_UI=OFF','LLAMA_USE_PREBUILT_UI=OFF','LLAMA_BUILD_TESTS=OFF','LLAMA_BUILD_EXAMPLES=OFF','LLAMA_OPENSSL=OFF','LLAMA_BUILD_TOOLS=ON','LLAMA_BUILD_SERVER=ON','LLAMA_BUILD_NUMBER=13581','LLAMA_BUILD_COMMIT=50283ac0e-muse-max1','FETCHCONTENT_FULLY_DISCONNECTED=ON']
        execute([str(CMAKE),'-S',str(SRC),'-B',str(OUT),'-G','Ninja']+['-D'+x for x in flags],'config')
    if 'compile' in sys.argv:execute([str(CMAKE),'--build',str(OUT),'--target','llama-server','--parallel','6'],'compile')
    if 'stage' in sys.argv:
        root=OUT/'bin';target=ROOT/'runtime'/'muse-max1-b13581';target.mkdir(exist_ok=True)
        assert b'MUSE_ROUTE kv=' in (root/'libllama-server-impl.dll').read_bytes() and b'llama_muse_select_empty_kv' in (root/'libllama.dll').read_bytes()
        files=[root/'llama-server.exe',*root.glob('*.dll'),DEST/'ggml-cuda.dll',LLVM/'libc++.dll',LLVM/'libunwind.dll',LLVM/'libwinpthread-1.dll']
        for s in files:
            if not s.exists() and s.parent==LLVM:continue
            to=target/s.name
            if to.exists():
                if digest(s)!=digest(to):raise RuntimeError('stage conflict: '+to.name)
            else:shutil.copyfile(s,to)
            print(to.name,digest(to))
        env['PATH']=str(DEST)+os.pathsep+os.environ['PATH']
        for arg in ('--version','--list-devices'):
            p=sp.run([str(target/'llama-server.exe'),arg],cwd=target,env=env,capture_output=True,timeout=40);print((p.stdout+p.stderr).decode(errors='replace')[:1800]);p.check_returncode()
            if arg=='--list-devices' and b'CUDA0' not in p.stdout+p.stderr:raise RuntimeError('CUDA plugin missing')
if __name__=='__main__':main()
