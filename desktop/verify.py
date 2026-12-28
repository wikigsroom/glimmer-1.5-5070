"""Run against a freshly built distribution with no instance open."""
import subprocess,sys,os
os.environ.pop('ELECTRON_RUN_AS_NODE',None)
from pathlib import Path
base=Path(__file__).resolve().parent
out=base.parent/'MUSE Desktop'
main=out/'resources/app/main.js'
original=main.read_bytes()
assert original==(base/'app/main.js').read_bytes()
try:
    main.write_bytes(original+b"\nrequire('../../../desktop/smoke.cjs');\n")
    subprocess.run([out/'MUSE Desktop.exe',*sys.argv[1:]],check=True,timeout=800)
finally:main.write_bytes(original)
