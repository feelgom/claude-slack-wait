"""Wake a Codex thread by starting a turn on it through the local Codex app-server. See ../SKILL.md.

A background command that exits does not wake an idle Codex session, so in Codex the watcher hands its
result to the thread instead. The Codex TUI talks to a local app-server daemon over a Unix socket using
JSON-RPC in WebSocket frames; a second client on that socket can start a turn on a thread the TUI has open,
and the TUI shows it live. The protocol is marked experimental, so the CI workflow checks it against
the latest Codex every day.
"""

import base64
import json
import os
import socket
import struct

SOCKET = os.path.join(os.environ.get('CODEX_HOME') or os.path.expanduser('~/.codex'), 'app-server-control', 'app-server-control.sock')


class CodexError(Exception):
    pass


class Connection:
    def __init__(self, path=SOCKET, timeout=30):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(timeout)
        try:
            self.sock.connect(path)
        except OSError as error:
            self.sock.close()
            raise CodexError(f'Cannot reach the Codex app-server at {path}: {error}') from error
        self.buffer = b''
        self.last_id = 0
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall(f'GET / HTTP/1.1\r\nHost: localhost\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n'
                          f'Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n'.encode())
        head = self._read_until(b'\r\n\r\n')
        if b' 101 ' not in head.split(b'\r\n')[0]:
            raise CodexError(f'The Codex app-server refused the connection: {head[:200]!r}')
        self.request('initialize', {'clientInfo': {'name': 'claude-slack-wait', 'version': '1'}})
        self._send({'method': 'initialized'})

    def close(self):
        self.sock.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _read_until(self, marker):
        while marker not in self.buffer:
            self._fill()
        head, self.buffer = self.buffer.split(marker, 1)
        return head

    def _read(self, size):
        while len(self.buffer) < size:
            self._fill()
        data, self.buffer = self.buffer[:size], self.buffer[size:]
        return data

    def _fill(self):
        chunk = self.sock.recv(65536)
        if not chunk:
            raise CodexError('The Codex app-server closed the connection')
        self.buffer += chunk

    def _frame(self, opcode, payload):
        mask = os.urandom(4)
        size = len(payload)
        if size < 126:
            length = bytes([0x80 | size])
        elif size < 65536:
            length = bytes([0x80 | 126]) + struct.pack('>H', size)
        else:
            length = bytes([0x80 | 127]) + struct.pack('>Q', size)
        self.sock.sendall(bytes([0x80 | opcode]) + length + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))

    def _send(self, message):
        self._frame(1, json.dumps(message).encode())

    def receive(self):
        """Next JSON-RPC message from the server, answering pings on the way."""
        data = b''
        while True:
            first, second = self._read(2)
            size = second & 0x7F
            if size == 126:
                size = struct.unpack('>H', self._read(2))[0]
            elif size == 127:
                size = struct.unpack('>Q', self._read(8))[0]
            payload = self._read(size)
            opcode = first & 0x0F
            if opcode == 9:
                self._frame(10, payload)
            elif opcode == 8:
                raise CodexError('The Codex app-server closed the connection')
            elif opcode in (0, 1, 2):
                data += payload
                if first & 0x80:
                    return json.loads(data)

    def request(self, method, params):
        """Send a request and return its result, skipping notifications. Raises CodexError on an error reply."""
        self.last_id += 1
        self._send({'id': self.last_id, 'method': method, 'params': params})
        while True:
            message = self.receive()
            if message.get('id') == self.last_id and 'method' not in message:
                if 'error' in message:
                    raise CodexError(f"{method}: {message['error'].get('message', message['error'])}")
                return message.get('result') or {}


def is_loaded(thread, path=SOCKET):
    """Whether the app-server at `path` has `thread` open, as it does for a thread open in the Codex TUI."""
    with Connection(path) as connection:
        return thread in connection.request('thread/loaded/list', {}).get('data', [])


def start_turn(thread, text, path=SOCKET):
    """Send `text` to `thread` as a new message, loading the thread first if it was closed. Returns the turn id."""
    params = {'threadId': thread, 'input': [{'type': 'text', 'text': text}]}
    with Connection(path) as connection:
        try:
            return connection.request('turn/start', params)['turn']['id']
        except CodexError:
            connection.request('thread/resume', {'threadId': thread})
            return connection.request('turn/start', params)['turn']['id']
