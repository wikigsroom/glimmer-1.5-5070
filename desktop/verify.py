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


def file_access(path):
    """Read only the Windows DACL, independent of shell modules and working directory."""
    import ctypes as ct
    from ctypes import wintypes as wt

    security = ct.WinDLL('advapi32', use_last_error=True)
    free = ct.WinDLL('kernel32').LocalFree
    free.argtypes, free.restype = [ct.c_void_p], ct.c_void_p
    SE_FILE_OBJECT, DACL_SECURITY_INFORMATION, SE_DACL_PROTECTED = 1, 4, 0x1000
    descriptor, text = ct.c_void_p(), ct.c_wchar_p()
    error = security.GetNamedSecurityInfoW(str(path), SE_FILE_OBJECT, DACL_SECURITY_INFORMATION,
                                          None, None, None, None, ct.byref(descriptor))
    if error:
        raise ct.WinError(error)
    try:
        flags, revision = wt.WORD(), wt.DWORD()
        if not security.GetSecurityDescriptorControl(descriptor, ct.byref(flags), ct.byref(revision)):
            raise ct.WinError(ct.get_last_error())
        if not security.ConvertSecurityDescriptorToStringSecurityDescriptorW(
                descriptor, 1, DACL_SECURITY_INFORMATION, ct.byref(text), None):
            raise ct.WinError(ct.get_last_error())
        return bool(flags.value & SE_DACL_PROTECTED), text.value
    finally:
        free(text)
        free(descriptor)


def check_launcher(folder=None):
    if folder is None:
        folder = out
    # An elevated build or test can run an EXE that ordinary Explorer cannot read.
    # Compare only access rules (not the owner) with an adjacent Electron dependency.
    try:
        protected, launcher = file_access(folder / 'MUSE Desktop.exe')
        _, dependency = file_access(folder / 'dxcompiler.dll')
        if protected or not launcher or launcher != dependency:
            raise RuntimeError('Launcher must inherit the same permissions as the adjacent DLL. '
                               f'Protected: {protected}; equal DACLs: {launcher == dependency}.')
    except (OSError, RuntimeError) as exc:
        if os.environ.get('GITHUB_ACTIONS') == 'true':
            print(f'::error::Launcher permissions: {exc}', flush=True)
        raise
    print('Launcher permissions match the adjacent Electron DLL (inherited).')


def verify(load):
    for file in (base / 'app').iterdir():
        if file.is_file() and file.read_bytes() != (main.parent / file.name).read_bytes():
            raise RuntimeError(f'Rebuild first: packaged {file.name} differs from source')
    for script in ('engine.py', 'telemetry.py', 'setup_muse.py'):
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
