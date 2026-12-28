"""Smoke test the distribution in an isolated sibling folder. No live panel needed."""
import argparse
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
from tempfile import TemporaryDirectory

base = Path(__file__).resolve().parent
root = base.parent
out = root / 'MUSE Desktop'
main = out / 'resources/app/main.js'


def link_or_copy(source, dest):
    # Test files are never written through links. Only the test entry gets a private copy.
    if Path(source) != main:
        try:
            os.link(source, dest)
            return dest
        except OSError:
            pass
    return shutil.copy2(source, dest)


def check_launcher():
    # An elevated build or test can run an EXE that ordinary Explorer cannot read.
    # Compare only access rules (not the owner) with an adjacent Electron dependency.
    powershell = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    script = r'''
$ErrorActionPreference = 'Stop'
$exe = Get-Acl -LiteralPath '.\MUSE Desktop.exe'
$dll = Get-Acl -LiteralPath '.\dxcompiler.dll'
$section = [System.Security.AccessControl.AccessControlSections]::Access
if ($exe.AreAccessRulesProtected -or
    $exe.GetSecurityDescriptorSddlForm($section) -ne $dll.GetSecurityDescriptorSddlForm($section)) {
    throw 'MUSE Desktop.exe must inherit the same access rules as the installed Electron DLL. Rebuild before distribution.'
}
Write-Output 'Launcher permissions match the adjacent Electron DLL (inherited).'
'''
    subprocess.run([powershell, '-NoProfile', '-NonInteractive', '-Command', script], cwd=out, check=True)


def verify(load):
    for file in (base / 'app').iterdir():
        if file.is_file() and file.read_bytes() != (main.parent / file.name).read_bytes():
            raise RuntimeError(f'Rebuild first: packaged {file.name} differs from source')
    for script in ('engine.py', 'telemetry.py'):
        if (base / script).read_bytes() != (out / script).read_bytes():
            raise RuntimeError(f'Rebuild first: packaged {script} differs from source')
    def check_port_free():
        with socket.socket() as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            s.bind(('0.0.0.0', 18080))

    check_port_free()
    result = root / 'output/check.txt'
    result.parent.mkdir(exist_ok=True)
    result.write_text('Starting verification\n', encoding='utf-8')
    with TemporaryDirectory(prefix='muse-verify-', dir=root, ignore_cleanup_errors=True) as folder:
        test = Path(folder)
        shutil.copytree(out, test, dirs_exist_ok=True, copy_function=link_or_copy)
        entry = test / main.relative_to(out)
        source = main.read_text(encoding='utf-8')
        marker = "data=path.join(root,'desktop-data')"
        if source.count(marker) != 1 or os.path.samefile(main, entry):
            raise RuntimeError('Unable to isolate validation')
        source = source.replace(marker, "data=path.join(home,'verify-data')")
        entry.write_text(source + "\nrequire('../../../desktop/smoke.cjs');\n", encoding='utf-8')
        data = test / 'verify-data'
        data.mkdir()
        # Start with a previously persisted zero rather than the first-run default of 15.
        (data / 'settings.json').write_text(json.dumps({'idle': 0}), encoding='utf-8')
        env = os.environ.copy()
        env.pop('ELECTRON_RUN_AS_NODE', None)
        args = [test / 'MUSE Desktop.exe']
        if load:
            args.append('--load-test')
        subprocess.run(args, env=env, cwd=root, check=True, timeout=820)
        if (root / 'output/check.txt').read_text(encoding='utf-8').splitlines()[-1] != 'PASS':
            raise RuntimeError('Smoke test did not finish')
        check_port_free()
        print('Verified: TCP 18080 is free on all IPv4 interfaces after exit.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--load-test', action='store_true', help='Load, test and unload the default model')
    mode.add_argument('--launcher-only', action='store_true', help='Only compare installed EXE and DLL access rules')
    args = parser.parse_args()
    check_launcher()
    if not args.launcher_only:
        verify(args.load_test)
