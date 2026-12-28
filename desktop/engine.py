"""Windows MUSE supervisor. Run with python -B -u -X utf8 desktop/engine.py PORT."""
import ctypes as ct
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import queue
import socket
import subprocess as sp
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / 'tools'))
import benchmark
import mm256
import serve128
import serve256
import serve_perf256
import serve_solo
import start_smax

BIND_HOST = '0.0.0.0'
PROBE_HOST = '127.0.0.1'
PROFILES = (*start_smax.MODES, 'solo', 'perf', '256k', '128k')


def valid_port(port):
    if type(port) is not int or not 1024 <= port <= 65535:
        raise ValueError('端口必须是 1024–65535 的整数')
    return port


def occupied(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            s.bind((BIND_HOST, port))
        except OSError:
            return True
    return False


def plan(profile, port, state):
    valid_port(port)
    gpu = state['gpu']
    vram, util = 0, 100
    ram, commit = 11500, 22000
    env = benchmark.local_env()
    env.pop('MTMD_BACKEND_DEVICE', None)
    if profile in start_smax.MODES:
        cmd, env = start_smax.launch_plan(profile, port)
    elif profile == 'solo':
        cmd = serve_solo.command_for(port, *serve_solo.MODES['solo'])
    elif profile == 'perf':
        cmd = serve_perf256.command_for('perf', port)
        ram, commit = 13000, 22528
        if gpu['free_mib'] < 10600:
            print('显存可用不足 10600 MiB，性能可能下降或分配失败；保留 perf。', file=sys.stderr)
    elif profile == '256k':
        mode = serve256.select_profile('auto', gpu['free_mib'])
        cmd = serve256.command_for(mode, port)
        ram, commit, vram, util = 15500, 18500, serve256.PROFILES[mode][3], 60
        print('256K auto: ' + mode, file=sys.stderr)
    elif profile == '128k':
        cmd = serve128.build(4, port)
        ram, commit, vram, util = 9000, 12300, 11150, 55
    else:
        raise ValueError('未知预设')
    # The reproducible CLI builders default to loopback. Only override desktop launches.
    host = cmd.index('--host') + 1 if '--host' in cmd else 0
    if cmd.count('--host') != 1 or cmd[host:host + 1] != [PROBE_HOST]:
        raise RuntimeError('无法确认引擎的监听参数，请检查启动脚本版本')
    cmd[host] = BIND_HOST
    for name in (cmd[0], cmd[cmd.index('-m') + 1]):
        if not Path(name).is_file():
            raise FileNotFoundError(name)
    if (state['free_ram_mib'] < ram or state['free_commit_mib'] < commit or
            gpu['temp_c'] >= 85 or gpu['free_mib'] < vram or gpu['util_pct'] > util):
        raise RuntimeError(f'{profile} 资源守卫未通过（内存 ≥ {ram}、提交余量 ≥ {commit} MiB，'
                           f'显存 ≥ {vram} MiB，GPU ≤ {util}% 且 < 85°C）：{state}')
    return cmd, env


def worker(profile, port):
    # Do not start even the guard subprocess until our parent has attached the job.
    if sys.stdin.readline().strip() != 'go':
        return 1
    try:
        if (ROOT / 'Setup-MUSE.cmd').is_file():
            if not mm256.MODELFILE.is_file() or not (start_smax.DEST / 'llama-server.exe').is_file():
                raise RuntimeError('尚未安装模型或引擎，请先运行根目录的 Setup-MUSE.cmd')
            if profile != '128k' and not (mm256.PROJ.is_file() and mm256.RECEIPT.is_file()):
                raise RuntimeError('缺少视觉投影或校验记录，请运行 Setup-MUSE.cmd 补齐')
            if profile == 'max' and not (ROOT / 'runtime/muse-max1-b13581/llama-server.exe').is_file():
                raise RuntimeError('请运行 Setup-MUSE.cmd 选 1 构建 MAX，或切换到「原版引擎」')
        cmd, env = plan(profile, port, mm256.available())
        if occupied(port):
            raise RuntimeError('端口被占用')
        print(sp.list2cmdline(cmd), file=sys.stderr)
        child = sp.Popen(cmd, cwd=ROOT, env=env, stdin=sp.DEVNULL, stdout=sys.stderr)
        print(json.dumps({'pid': child.pid}), flush=True)
        return child.wait()
    except Exception as exc:
        print(json.dumps({'error': str(exc)}), flush=True)
        return 1


if os.name == 'nt':
    from ctypes import wintypes as wt
    kernel = ct.WinDLL('kernel32', use_last_error=True)
    kernel.CreateJobObjectW.restype = wt.HANDLE
    tcp_table = ct.WinDLL('iphlpapi').GetExtendedTcpTable

    class JobLimits(ct.Structure):
        # JOBOBJECT_EXTENDED_LIMIT_INFORMATION, including six IO counters.
        _fields_ = [('times', ct.c_int64 * 2), ('flags', wt.DWORD),
                    ('working_set', ct.c_size_t * 2), ('active', wt.DWORD),
                    ('affinity', ct.c_size_t), ('priority', wt.DWORD), ('schedule', wt.DWORD),
                    ('io', ct.c_uint64 * 6), ('memory', ct.c_size_t * 4)]


def listeners(port):
    """All IPv4 (address, PID) pairs, including interface-specific bindings."""
    # TCP_TABLE_OWNER_PID_LISTENER: count followed by MIB_TCPROW_OWNER_PID rows.
    size = wt.DWORD(4096)
    while True:
        data = ct.create_string_buffer(size.value)
        err = tcp_table(data, ct.byref(size), False, socket.AF_INET, 3, 0)
        if err != 122:  # ERROR_INSUFFICIENT_BUFFER
            break
    if err:
        raise ct.WinError(err)
    count = wt.DWORD.from_buffer(data).value
    rows = ((wt.DWORD * 6) * count).from_buffer(data, 4)
    return {(socket.inet_ntoa(r[1].to_bytes(4, 'little')), r[5]) for r in rows
            if socket.ntohs(r[2] & 65535) == port}


class Job:
    def __init__(self):
        self.handle = wt.HANDLE(kernel.CreateJobObjectW(None, None))
        if not self.handle:
            raise ct.WinError(ct.get_last_error())
        limits = JobLimits(flags=0x2000)  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not kernel.SetInformationJobObject(self.handle, 9, ct.byref(limits), ct.sizeof(limits)):
            error = ct.WinError(ct.get_last_error())
            self.close()
            raise error

    def launch(self, args):
        proc = sp.Popen(args, cwd=ROOT, creationflags=sp.CREATE_NO_WINDOW,
                        stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.PIPE,
                        text=True, encoding='utf-8', errors='replace')
        try:
            if not kernel.AssignProcessToJobObject(self.handle, wt.HANDLE(int(proc._handle))):
                raise ct.WinError(ct.get_last_error())
            proc.stdin.write('go\n')
            proc.stdin.close()
            return proc
        except BaseException:
            proc.kill()
            proc.wait()
            proc.stdin.close()
            proc.stdout.close()
            proc.stderr.close()
            raise

    def close(self):
        if self.handle:
            kernel.CloseHandle(self.handle)
            self.handle = None


def verify(port, profile):
    if (benchmark.get(port, '/health') or {}).get('status') != 'ok':
        return False
    models = benchmark.get(port, '/v1/models') or {}
    if not any(m.get('id') == 'muse-local' for m in models.get('data', [])):
        raise RuntimeError('未找到 muse-local')
    if profile == '128k':
        if [s['n_ctx'] for s in benchmark.get(port, '/slots')] != [131072] * 4:
            raise RuntimeError('128K 槽位验证失败')
    else:
        serve256.inspect_service(port, 4 if profile in ('256k', 'perf') else 1)
    return True


def counters(text):
    stats = {}
    for line in text.splitlines():
        if not line.startswith('llamacpp:'):
            continue
        name, *fields = line[9:].split()
        if name in ('requests_processing', 'requests_deferred', 'tokens_predicted_total'):
            value = float(fields[0])
            if not value.is_integer() or value < 0:
                raise ValueError('指标无效')
            stats[name] = int(value)
    return stats['requests_processing'] + stats['requests_deferred'], stats.get('tokens_predicted_total')


class Loading(Exception):
    """The server has bound its socket but is still loading weights."""


def activity(port, pid):
    if listeners(port) != {(BIND_HOST, pid)}:
        raise RuntimeError('无法确认监听进程')
    conn = HTTPConnection(PROBE_HOST, port, timeout=0.7)
    try:
        conn.request('GET', '/metrics')
        res = conn.getresponse()
        if res.status == 503:
            raise Loading('指标尚不可用')
        if res.status != 200:
            raise RuntimeError(f'指标 HTTP {res.status}')
        return counters(res.read(1 << 20).decode())
    finally:
        conn.close()


def smoke(port, pid):
    if listeners(port) != {(BIND_HOST, pid)}:
        raise RuntimeError('无法确认监听进程')
    result = mm256.post(port, '/v1/chat/completions', {
        'model': 'muse-local', 'messages': [{'role': 'user', 'content': 'Reply OK.'}],
        'temperature': 0, 'reasoning_effort': 'low', 'max_tokens': 32, 'stream': False})
    choice = result['choices'][0]
    if not choice.get('message') or result['usage']['completion_tokens'] < 1:
        raise RuntimeError('未生成 token')
    return result['usage']['completion_tokens']


def emit(**data):
    print(json.dumps(data, ensure_ascii=False), flush=True)


def background(target, *args):
    threading.Thread(target=target, args=args, daemon=True).start()


class Engine:
    def __init__(self, port):
        self.port = valid_port(port)
        self.events = queue.Queue()
        self.job = self.proc = self.pid = self.profile = None
        self.error = None
        self.verified = self.verifying = self.testing = False
        self.tokens = None

    def report(self, status, detail, requests=None):
        emit(status=status, detail=detail, pid=self.pid, requests=requests,
             port=self.port, profile=self.profile, tokens=self.tokens)

    def start(self, profile):
        if profile not in PROFILES:
            raise ValueError('未知预设')
        self.error = None
        if occupied(self.port):
            return
        self.job = Job()
        try:
            self.proc = self.job.launch([sys.executable, '-B', '-u', '-X', 'utf8',
                                         str(Path(__file__).resolve()), '--worker', profile, str(self.port)])
        except BaseException:
            self.close()
            raise
        self.profile = profile
        self.deadline = time.monotonic() + 1800
        background(self.read_pipe, self.proc, self.proc.stderr, 'log')
        background(self.read_pipe, self.proc, self.proc.stdout, 'worker')

    def read_pipe(self, proc, stream, kind):
        with stream:
            for line in stream:
                self.events.put((proc, kind, line.rstrip()))

    def run_check(self, proc, kind, fn, *args):
        try:
            value = fn(*args)
        except Exception as exc:
            value = exc
        self.events.put((proc, kind, value))

    def close(self):
        if self.job:
            # Job teardown is asynchronous: the worker can exit before CUDA and
            # the owned HTTP listener. Wait on the actual engine handle too.
            kernel.OpenProcess.restype = wt.HANDLE
            handle = kernel.OpenProcess(0x00100000, False, self.pid) if self.pid else None
            try:
                self.job.close()
                self.job = None
                if handle:
                    kernel.WaitForSingleObject(wt.HANDLE(handle), 10000)
            finally:
                if handle:
                    kernel.CloseHandle(wt.HANDLE(handle))
            end = time.monotonic() + 3
            while self.pid and occupied(self.port) and time.monotonic() < end:
                time.sleep(0.1)
        if self.proc:
            self.proc.wait(timeout=5)
        self.proc = self.pid = self.profile = self.tokens = None
        self.verified = self.verifying = False
        if self.testing:
            self.testing = False
            emit(test=False)

    def fail(self, reason):
        self.close()
        self.error = str(reason)
        emit(log=self.error)

    def sample(self, stopping=False):
        try:
            n, tokens = activity(self.port, self.pid)
        except Exception as exc:
            self.report('busy', f'暂时无法确认空闲：{exc}')
            return False
        changed = self.tokens is not None and tokens != self.tokens
        self.tokens = tokens
        if self.testing:
            self.report('busy', '正在测试本机 API', max(n, 1))
        elif n:
            self.report('busy', f'处理中或排队：{n}', n)
        else:
            self.report('ready', 'API 已就绪，正在监听所有 IPv4 网卡', 0)
        return not self.testing and not n and not (stopping and changed)

    def tick(self):
        if self.proc and self.proc.poll() is not None:
            self.fail(f'服务进程退出，代码 {self.proc.returncode}')
        if not self.proc:
            if occupied(self.port):
                self.report('external', '端口已被占用，不接管其他服务')
            elif self.error:
                self.report('error', self.error)
            else:
                self.report('off', '未启动')
        elif self.verified:
            self.sample()
        elif time.monotonic() >= self.deadline:
            self.fail('启动验证超时')
            self.tick()
        else:
            self.report('loading', '正在加载并验证模型' if self.pid else '检查启动条件')
            if self.pid and not self.verifying:
                owners = listeners(self.port)
                if owners == {(BIND_HOST, self.pid)}:
                    self.verifying = True
                    background(self.run_check, self.proc, 'verify', verify, self.port, self.profile)
                elif owners:
                    self.fail(f'无法确认本次启动的进程独占监听 {BIND_HOST}:{self.port}')

    def command(self, msg):
        action = msg['action']
        if action in ('port', 'start'):
            if self.proc:
                raise ValueError('请先停止当前服务')
            self.port = valid_port(msg.get('port', self.port))
            self.error = None
            if action == 'start':
                self.start(msg.get('profile', 'max'))
        elif action in ('stop', 'force'):
            if self.proc:
                if action == 'stop':
                    if self.verified and not self.sample(stopping=True):
                        emit(log='近期有请求或无法确认空闲，拒绝停止。')
                        return
                    if not self.verified and self.pid and listeners(self.port) == {(BIND_HOST, self.pid)}:
                        # Work can start before template verification finishes.
                        try:
                            active, _ = activity(self.port, self.pid)
                        except Loading:
                            active = 0
                        except Exception as exc:
                            emit(log=f'无法确认空闲，拒绝停止：{exc}')
                            return
                        if active:
                            emit(log='加载验证期间已有请求，拒绝停止。')
                            return
                self.report('stopping', '正在释放本次启动的进程')
                self.close()
            self.error = None
        elif action == 'test':
            if not self.verified or not self.sample():
                emit(log='服务尚未就绪或正在处理请求')
                emit(test=False)
                return
            self.testing = True
            background(self.run_check, self.proc, 'test', smoke, self.port, self.pid)
        else:
            raise ValueError('未知操作')

    def handle(self, source, kind, value):
        if kind == 'command':
            try:
                msg = json.loads(value)
                if msg.get('action') == 'shutdown':
                    return False
                self.command(msg)
            except Exception as exc:
                emit(log=f'操作失败：{exc}')
                if not self.proc:
                    self.error = str(exc)
        elif source is not self.proc:
            return True
        elif kind == 'log':
            if not any(path in value for path in ('GET /metrics ', 'GET /health ')):
                emit(log=value)
        elif kind == 'worker':
            data = json.loads(value)
            if 'error' in data:
                self.fail(data['error'])
            else:
                self.pid = data['pid']
        elif kind == 'verify':
            self.verifying = False
            if isinstance(value, Exception):
                if not isinstance(value, OSError):
                    self.fail(value)
            else:
                self.verified = value
        elif kind == 'test':
            self.testing = False
            ok = not isinstance(value, Exception)
            emit(log=f'API 测试成功，生成 {value} token' if ok else f'API 测试失败：{value}')
            emit(test=ok)
        return True

    def read_input(self):
        # A writer may send shutdown but keep its pipe open. Never leave the
        # daemon reader holding sys.stdin's buffered lock at interpreter exit.
        try:
            with open(sys.stdin.fileno(), encoding='utf-8-sig', errors='replace', closefd=False) as lines:
                for line in lines:
                    self.events.put((None, 'command', line))
        finally:
            self.events.put((None, 'command', '{"action":"shutdown"}'))

    def run(self):
        background(self.read_input)
        next_tick = 0
        try:
            while True:
                if time.monotonic() >= next_tick:
                    self.tick()
                    next_tick = time.monotonic() + 1
                try:
                    event = self.events.get(timeout=max(0, next_tick - time.monotonic()))
                except queue.Empty:
                    continue
                if not self.handle(*event):
                    break
                if event[1] in ('command', 'worker', 'test') or (event[1] == 'verify' and self.verified):
                    next_tick = 0
        finally:
            self.close()


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.stdin.reconfigure(encoding='utf-8-sig', errors='replace')
    if sys.argv[1] == '--worker':
        sys.exit(worker(sys.argv[2], valid_port(int(sys.argv[3]))))
    Engine(int(sys.argv[1])).run()
