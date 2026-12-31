"""Starts a built app (or wifi.py) and checks that it serves, protects and keeps a board.

    python tests/smoke.py <command to start it> [arguments]
"""
import atexit, base64, json, os, socket, struct, subprocess, sys, tempfile, time, urllib.error, urllib.request
from pathlib import Path

PORT = 4699
data = tempfile.mkdtemp()
env = {**os.environ, 'WHITEBOARD_DATA': data, 'WHITEBOARD_PORT': str(PORT)}
base = f'http://127.0.0.1:{PORT}'
web = urllib.request.build_opener(urllib.request.ProxyHandler({}))

def get(path):
    try:
        with web.open(base + path, timeout=5) as r: return r.status, r.read().decode()
    except urllib.error.HTTPError as e: return e.code, ''

def start():
    p = subprocess.Popen(sys.argv[1:], env=env, stdin=subprocess.PIPE)
    atexit.register(kill, p)          # never leave it running when a check fails
    for _ in range(120):
        try:
            if get('/_hello')[1] == 'whiteboard': return p
        except OSError: pass
        assert p.poll() is None, f'it stopped with code {p.returncode}'
        time.sleep(.5)
    raise SystemExit('it did not start within a minute')

def kill(p):
    if p.poll() is not None: return
    if sys.platform == 'win32': subprocess.run(['taskkill', '/F', '/T', '/PID', str(p.pid)], capture_output=True)
    else: p.terminate()

def stop(p):
    kill(p); p.stdin.close(); p.wait(20)
    for _ in range(20):
        try: get('/_hello')
        except OSError: return
        time.sleep(.5)
    raise SystemExit('it kept running after it was closed')

class Screen:
    def __init__(self, key):
        self.s = socket.create_connection(('127.0.0.1', PORT), 10); self.f = self.s.makefile('rb')
        self.s.sendall(f'GET /_live HTTP/1.1\r\nHost: 127.0.0.1:{PORT}\r\nCookie: wb={key}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Version: 13\r\nSec-WebSocket-Key: {base64.b64encode(os.urandom(16)).decode()}\r\n\r\n'.encode())
        assert b'101' in self.f.readline()
        while self.f.readline().strip(): pass
    def send(self, m):
        d = json.dumps(m).encode(); mask = os.urandom(4)
        self.s.sendall(b'\x81' + (bytes([128 | len(d)]) if len(d) < 126 else b'\xfe' + struct.pack('>H', len(d))) + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(d)))
    def wait(self, kind):
        while True:
            a, n = self.f.read(2)
            if n == 126: n = struct.unpack('>H', self.f.read(2))[0]
            m = self.f.read(n)
            if a & 15 == 1 and json.loads(m)['t'] == kind: return json.loads(m)

p = start()
key = (Path(data) / 'key.txt').read_text().strip()
assert get('/')[0] == 403 and get('/?k=wrong')[0] == 403, 'opened without the secret link'
code, page = get('/?k=' + key)
assert code == 200 and 'QR code for this whiteboard' in page and 'function showView' in page, 'the page is incomplete'
one, two = Screen(key), Screen(key)
two.send({'t': 'sub', 'path': 'boards'}); two.wait('list')
one.send({'t': 'set', 'n': 1, 'path': 'boards/test', 'd': {'name': 'Café ✓'}}); one.wait('ok')
assert two.wait('doc')['d'][:2] == ['test', {'name': 'Café ✓'}], 'the other screen did not get the change'
stop(p)
p = start()
three = Screen(key); three.send({'t': 'sub', 'path': 'boards'})
assert three.wait('list')['d'][0][1] == {'name': 'Café ✓'}, 'the board was not kept'
stop(p)
print('All checks passed.')
