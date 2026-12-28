"""Run only with the extracted Python in a disposable, unconfigured installation."""
import hashlib
import json
from pathlib import Path
import runpy
import sys
from unittest.mock import patch

root = Path.cwd().resolve()
home = root / 'MUSE Desktop'
assert __debug__ and sys.flags.isolated and sys.flags.no_site
assert Path(sys.executable).resolve() == home / 'python/python.exe'
assert not (root / 'runtime').exists() and not (root / 'downloads').exists()

# No sys.path injection here: exercise the same isolated path as bootstrap's children.
import apply_smax, bootstrap, build_smax, draft_muse, get_mm256, prepare_smax
import pull, setup_cuda, sources, start_smax
assert sources.ROOT == root and apply_smax.ROOT == root
assert all(Path(m.__file__).resolve().parent == root / 'tools' for m in (
    apply_smax, bootstrap, build_smax, draft_muse, get_mm256, prepare_smax,
    pull, setup_cuda, sources, start_smax))
release = json.loads((root / 'freeze/release.json').read_bytes())
assert json.loads((root / 'freeze/toolchain/src.json').read_bytes())['origin_commit'] == release['engine']['source_commit']
assert len(json.loads((root / 'freeze/patched-files.json').read_bytes())) == 7
assert hashlib.sha256((root / 'patches/muse-max1.patch').read_bytes()).hexdigest() == release['engine']['patch_sha256']

setup = runpy.run_path(str(home / 'setup_muse.py'))
for choice, extra in [('1', ['--build']), ('2', [])]:
    with patch('builtins.input', return_value=choice), patch('shutil.which', return_value='available'), \
            patch('subprocess.run') as run:
        run.return_value.returncode = 0
        assert setup['main']() == 0
        run.assert_called_once_with([sys.executable, '-B', '-X', 'utf8', '-u',
                                     str(root / 'tools/bootstrap.py'), *extra], cwd=root)
    with patch.object(sys, 'argv', ['bootstrap.py', *extra]), patch('subprocess.run') as run:
        bootstrap.main()
        names = [Path(c.args[0][2]).stem for c in run.call_args_list]
        assert names == ['setup_cuda', 'pull', 'get_mm256', *(
            ['prepare_smax', 'apply_smax', 'build_smax'] if extra else []), 'start_smax']
        assert run.call_args.args[0][-2:] == ['max' if extra else 'stock', '--check']
        assert all(Path(c.args[0][2]).is_file() for c in run.call_args_list)
with patch('builtins.input', return_value='1'), patch('shutil.which', return_value=None), \
        patch('subprocess.run') as run:
    assert setup['main']() == 1
    run.assert_not_called()
print('PASS: isolated imports, patch inputs and simulated MAX / stock / missing prerequisites')
