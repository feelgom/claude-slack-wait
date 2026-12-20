"""Check codex_wake against a real `codex app-server`, with a stub model server so no API key is needed.

Skipped when `codex` is not installed, unless REQUIRE_CODEX=1 (as in CI, where a skip would hide a break).
"""
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import codex_wake

MODEL_REQUESTS = []


class StubModel(BaseHTTPRequestHandler):
    """Answers every Responses API call with one fixed assistant message."""

    def log_message(self, *args):
        pass

    def do_GET(self):
        self._send('application/json', b'{"data": [], "models": []}')

    def do_POST(self):
        MODEL_REQUESTS.append(self.rfile.read(int(self.headers.get('content-length') or 0)))
        usage = {'input_tokens': 1, 'input_tokens_details': None, 'output_tokens': 1, 'output_tokens_details': None, 'total_tokens': 2}
        events = [
            {'type': 'response.created', 'response': {'id': 'resp_1'}},
            {'type': 'response.output_item.done', 'item': {'type': 'message', 'role': 'assistant', 'id': 'msg_1',
                                                           'content': [{'type': 'output_text', 'text': 'STUB-REPLY'}]}},
            {'type': 'response.completed', 'response': {'id': 'resp_1', 'usage': usage}},
        ]
        self._send('text/event-stream', ''.join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events).encode())

    def _send(self, content_type, body):
        self.send_response(200)
        self.send_header('content-type', content_type)
        self.send_header('content-length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@unittest.skipUnless(shutil.which('codex') or os.environ.get('REQUIRE_CODEX') == '1', 'codex is not installed')
class AppServer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = ThreadingHTTPServer(('127.0.0.1', 0), StubModel)
        threading.Thread(target=cls.model.serve_forever, daemon=True).start()
        cls.home = tempfile.mkdtemp(prefix='codex-home-')
        with open(os.path.join(cls.home, 'config.toml'), 'w') as config:
            config.write(f'''model = "stub"
model_provider = "stub"
approval_policy = "never"
sandbox_mode = "read-only"
[model_providers.stub]
name = "stub"
base_url = "http://127.0.0.1:{cls.model.server_port}/v1"
wire_api = "responses"
requires_openai_auth = false
''')
        cls.socket = os.path.join(cls.home, 'app-server.sock')
        cls.log = open(os.path.join(cls.home, 'app-server.log'), 'w')
        cls.server = subprocess.Popen(['codex', 'app-server', '--listen', f'unix://{cls.socket}'],
                                      env={**os.environ, 'CODEX_HOME': cls.home}, stdout=subprocess.DEVNULL, stderr=cls.log)
        deadline = time.time() + 30
        while not os.path.exists(cls.socket):
            if time.time() > deadline or cls.server.poll() is not None:
                raise RuntimeError(f'codex app-server did not start; see {cls.log.name}')
            time.sleep(0.1)
        # Stands in for the Codex TUI: it opens a thread and keeps watching it.
        cls.tui = codex_wake.Connection(cls.socket, timeout=60)
        cls.thread = cls.tui.request('thread/start', {'cwd': cls.home})['thread']['id']

    @classmethod
    def tearDownClass(cls):
        cls.tui.close()
        cls.server.terminate()
        cls.server.wait(10)
        cls.model.shutdown()
        cls.model.server_close()
        cls.log.close()
        shutil.rmtree(cls.home, ignore_errors=True)

    def test_sees_which_threads_are_open(self):
        self.assertTrue(codex_wake.is_loaded(self.thread, self.socket))
        self.assertFalse(codex_wake.is_loaded('00000000-0000-0000-0000-000000000000', self.socket))

    def test_turn_reaches_the_open_thread_and_the_model(self):
        turn = codex_wake.start_turn(self.thread, '[claude-slack-wait] WAKE-TEST', self.socket)
        while True:  # The TUI must see the turn run to the end.
            message = self.tui.receive()
            if message.get('method') == 'turn/completed':
                break
        self.assertEqual(message['params']['turn']['id'], turn)
        self.assertTrue(any(b'[claude-slack-wait] WAKE-TEST' in request for request in MODEL_REQUESTS))

    def test_unreachable_socket_is_a_codex_error(self):
        with self.assertRaises(codex_wake.CodexError):
            codex_wake.is_loaded(self.thread, os.path.join(self.home, 'missing.sock'))


if __name__ == '__main__':
    unittest.main()
