"""Offline: checks file metadata, mocked probes and a tiny Windows process tree only."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import threading
import json
import os
import socket
import subprocess as sp
import sys
import unittest
from unittest.mock import Mock, patch

if __package__:
    from . import engine as e
else:
    import engine as e

PY = [sys.executable, '-B', '-u', '-X', 'utf8']
STATE = dict(free_ram_mib=20000, free_commit_mib=25000,
             gpu=dict(temp_c=50, free_mib=12000, util_pct=5))


class Tests(unittest.TestCase):
    def test_profiles_offline(self):
        for name in e.PROFILES:
            with self.subTest(name=name):
                cmd, env = e.plan(name, 18222, STATE)
                def opt(flag):
                    return cmd[cmd.index(flag)+1]
                self.assertEqual(cmd.count('--host'), 1)
                self.assertEqual((opt('--host'), opt('--port')), ('0.0.0.0', '18222'))
                self.assertEqual(opt('-np'), '4' if name in ('perf', '128k', '256k') else '1')
                self.assertEqual(opt('-c'), '131072' if name == '128k' else '262144')
                self.assertEqual('--mmproj' in cmd, name != '128k')
                self.assertIn('--metrics', cmd)
                self.assertEqual(env.get('MUSE_BOUND_KV') == '1', name == 'max')
                self.assertEqual(env['HF_HUB_OFFLINE'], '1')
                with self.assertRaises(RuntimeError):
                    e.plan(name, 18222, dict(STATE, free_ram_mib=8999))
        state = dict(STATE, gpu=dict(STATE['gpu'], free_mib=10400))
        cmd, _ = e.plan('256k', 18222, state)
        expected = e.serve256.command_for('safe', 18222)
        host = expected.index('--host') + 1
        self.assertEqual(expected[host], '127.0.0.1')  # Frozen CLI remains loopback-only.
        expected[host] = '0.0.0.0'
        self.assertEqual(cmd, expected)
        with self.assertRaises(RuntimeError):
            e.plan('128k', 18222, state)

    def test_reject_unexpected_host_flags(self):
        for flags in ([], ['--host'], ['--host', '::'], ['--host', '127.0.0.1'] * 2):
            with self.subTest(flags=flags), patch.object(e.start_smax, 'launch_plan', return_value=(['server', *flags], {})):
                with self.assertRaisesRegex(RuntimeError, '监听参数'):
                    e.plan('max', 18222, STATE)

    def test_metrics(self):
        text = '# HELP\nllamacpp:requests_processing 1.0\nllamacpp:requests_deferred 2\nllamacpp:tokens_predicted_total 117\n'
        self.assertEqual(e.counters(text), (3, 117))
        with self.assertRaises(KeyError):
            e.counters('llamacpp:requests_processing 0')

    def test_verify(self):
        with patch.object(e.benchmark, 'get', side_effect=[{'status':'ok'}, {'data':[{'id':'muse-local'}]}, [{'n_ctx':131072}]*4]):
            self.assertTrue(e.verify(12345, '128k'))
        with patch.object(e.benchmark, 'get', side_effect=[{'status':'ok'}, {'data':[{'id':'muse-local'}]}]), patch.object(e.serve256, 'inspect_service') as check:
            self.assertTrue(e.verify(12345, 'max'))
            check.assert_called_once_with(12345, 1)

    @patch.object(e, 'emit')
    def test_stop(self, emit):
        eng = e.Engine(18080)
        eng.verified = True
        eng.pid = 100
        eng.proc, eng.job = Mock(), Mock()
        job = eng.job
        with patch.object(e, 'activity', side_effect=[(1, 10), TimeoutError(), (0, 11), (0, 11)]):
            for _ in range(3):
                eng.command({'action':'stop'})
                job.close.assert_not_called()
            eng.command({'action':'stop'})
            job.close.assert_called_once()
        eng.proc, eng.job = Mock(), Mock()
        eng.command({'action':'stop'})
        self.assertIsNone(eng.proc)
        eng.verified = True
        eng.testing = True
        eng.proc, eng.job = Mock(), Mock()
        eng.command({'action':'force'})
        self.assertIsNone(eng.proc)
        emit.assert_any_call(test=False)

    def test_loopback(self):
        class Local(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'llamacpp:requests_processing 0\nllamacpp:requests_deferred 1\n')

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                if self.path != '/v1/chat/completions' or body['model'] != 'muse-local':
                    self.send_error(400)
                    return
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"choices":[{"message":{"content":"OK"}}],"usage":{"completion_tokens":2}}')

        with HTTPServer((e.BIND_HOST, 0), Local) as server:
            thread = threading.Thread(target=server.serve_forever, args=(0.01,))
            thread.start()
            try:
                port = server.server_port
                self.assertEqual(e.listeners(port), {('0.0.0.0', os.getpid())})
                self.assertTrue(e.occupied(port))
                self.assertEqual(e.activity(port, os.getpid()), (1, None))
                self.assertEqual(e.smoke(port, os.getpid()), 2)
                with self.assertRaises(RuntimeError):
                    e.smoke(port, -1)
            finally:
                server.shutdown()
                thread.join()

    def test_shutdown_with_open_pipe(self):
        with sp.Popen([*PY, e.__file__, '18222'], stdin=sp.PIPE, stdout=sp.PIPE) as process:
            process.stdin.write(b'{"action":"shutdown"}\n')
            process.stdin.flush()
            self.assertEqual(process.wait(timeout=5), 0)

    def test_protocol_external(self):
        with socket.socket() as s:
            s.bind((e.PROBE_HOST, 0))
            s.listen()
            port = s.getsockname()[1]
            cmds = [{'action':'port','port':port}, {'action':'start','profile':'max'},
                    {'action':'test'}, {'action':'force'}, {'action':'shutdown'}]
            run = sp.run([*PY, e.__file__, str(port)], input=''.join(json.dumps(x)+'\n' for x in cmds),
                         capture_output=True, encoding='utf-8', timeout=8, check=True)
            rows = [json.loads(line) for line in run.stdout.splitlines()]
            self.assertIn({'test':False}, rows)
            self.assertEqual({r['status'] for r in rows if 'status' in r}, {'external'})
            self.assertEqual(e.listeners(port), {('127.0.0.1', os.getpid())})

    def test_specific_address_not_managed(self):
        hosts = {e.PROBE_HOST, *socket.gethostbyname_ex(socket.gethostname())[2]}
        for host in hosts:
            with self.subTest(host=host), socket.socket() as s:
                s.bind((host, 0))
                s.listen()
                port = s.getsockname()[1]
                self.assertTrue(e.occupied(port))
                self.assertEqual(e.listeners(port), {(host, os.getpid())})
                for fn in (e.activity, e.smoke):
                    with self.assertRaisesRegex(RuntimeError, '无法确认监听进程'):
                        fn(port, os.getpid())
                eng = e.Engine(port)
                eng.pid, eng.proc, eng.deadline = os.getpid(), Mock(), float('inf')
                eng.proc.poll.return_value = None
                with patch.object(eng, 'fail') as fail, patch.object(e, 'emit'), patch.object(e, 'background') as check:
                    eng.tick()
                    fail.assert_called_once()
                    check.assert_not_called()

    @unittest.skipUnless(os.name == 'nt', 'Windows Job Object')
    def test_job(self):
        script = '''import sys, subprocess, time
assert sys.stdin.readline().strip() == 'go'
p = subprocess.Popen([sys.executable,'-B','-c','import time; time.sleep(30)'])
print(p.pid)
time.sleep(30)'''
        job = e.Job()
        self.addCleanup(job.close)
        with job.launch([*PY, '-c', script]) as proc:
            try:
                pid = int(proc.stdout.readline())
                k = e.kernel
                k.OpenProcess.restype = e.wt.HANDLE
                handle = e.wt.HANDLE(k.OpenProcess(0x100000, False, pid))
                self.assertTrue(handle)
                self.addCleanup(k.CloseHandle, handle)
            finally:
                job.close()
            proc.wait(timeout=4)
            self.assertEqual(k.WaitForSingleObject(handle, 4000), 0)


if __name__ == '__main__':
    unittest.main()
