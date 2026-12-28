"""One sample per input line. NVML does not allocate a CUDA context."""
import ctypes as c, json, sys, os, subprocess
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from ctx256 import memory

def init():
    global nv, dev, name
    nv=c.WinDLL(str(Path(os.environ['SystemRoot'])/'System32/nvml.dll'))
    dev=c.c_void_p();buf=c.create_string_buffer(128)
    if nv.nvmlInit_v2() or nv.nvmlDeviceGetHandleByIndex_v2(0,c.byref(dev)) or nv.nvmlDeviceGetName(dev,buf,len(buf)):raise OSError()
    name=buf.value.decode()

def sample():
    mem=(c.c_uint64*3)();util=(c.c_uint*2)();temp=c.c_uint();power=c.c_uint()
    if not enabled or any([nv.nvmlDeviceGetMemoryInfo(dev,mem),nv.nvmlDeviceGetUtilizationRates(dev,util),nv.nvmlDeviceGetTemperature(dev,0,c.byref(temp)),nv.nvmlDeviceGetPowerUsage(dev,c.byref(power))]):
        data=subprocess.check_output(['nvidia-smi.exe','--id=0','--query-gpu=name,memory.total,memory.used,utilization.gpu,temperature.gpu,power.draw','--format=csv,noheader,nounits'],timeout=4,creationflags=subprocess.CREATE_NO_WINDOW).decode().strip().split(', ')
        return dict(zip(('name','total','used','util','temp','power'),[data[0],*map(float,data[1:])],strict=True))
    return dict(name=name,total=mem[0]>>20,used=mem[2]>>20,util=util[0],temp=temp.value,power=round(power.value/1000,1))
try:init();enabled=True
except Exception:enabled=False
for _ in sys.stdin:
    try:gpu=sample()
    except Exception:gpu=None
    free,commit=memory()
    print(json.dumps(dict(gpu=gpu,ram=dict(free=free,commit=commit))),flush=True)
if enabled:nv.nvmlShutdown()
