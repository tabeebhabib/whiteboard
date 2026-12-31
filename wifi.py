#!/usr/bin/env python3
"""Whiteboard over Wi-Fi: serves index.html to your devices and keeps them in step.

Uses only Python's standard library. Boards are kept on this computer, in
~/Library/Application Support/Whiteboard on a Mac and %LOCALAPPDATA%\\Whiteboard
on Windows (set WHITEBOARD_DATA to change it).
"""
import base64, hashlib, hmac, http.server, json, os, queue, re, secrets, socket, sqlite3, struct, sys, threading, urllib.request, webbrowser
from http.cookies import SimpleCookie
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

WINDOWS = sys.platform == 'win32'
HERE = Path(getattr(sys, '_MEIPASS', None) or Path(__file__).resolve().parent)   # _MEIPASS: inside a packaged app
DATA = Path(os.environ.get('WHITEBOARD_DATA') or (Path(os.environ.get('LOCALAPPDATA') or Path.home()) if WINDOWS else Path.home() / 'Library/Application Support') / 'Whiteboard')
PORT = int(os.environ.get('WHITEBOARD_PORT') or 4600)
PATH = re.compile(r'[\w\-.~:@+]{1,200}(/[\w\-.~:@+]{1,200}){0,15}')
KINDS = {b'\x89PNG': 'image/png', b'\xff\xd8\xff': 'image/jpeg', b'GIF8': 'image/gif', b'RIFF': 'image/webp'}

DATA.mkdir(parents=True, exist_ok=True)
os.chmod(DATA, 0o700)
(DATA / 'pictures').mkdir(exist_ok=True)

def load_key():
    """The secret in the phone's link. It stays the same, so bookmarks keep working."""
    f = DATA / 'key.txt'
    if not f.exists():
        f.write_text(''.join(secrets.choice('abcdefghjkmnpqrstuvwxyz23456789') for _ in range(12)))
        f.chmod(0o600)
    return f.read_text().strip()
KEY = load_key()

# ---------- storage: JSON documents by path ----------
lock = threading.RLock()          # guards the database, the clients and the order of messages
db = sqlite3.connect(DATA / 'boards.db', check_same_thread=False, isolation_level=None)
db.execute('PRAGMA journal_mode=WAL')
db.execute('CREATE TABLE IF NOT EXISTS docs(path TEXT PRIMARY KEY, parent TEXT, body TEXT, ver INTEGER)')
db.execute('CREATE INDEX IF NOT EXISTS by_parent ON docs(parent)')
clients = {}

def listing(parent):
    return [[p.rsplit('/', 1)[1], json.loads(b), v] for p, b, v in db.execute('SELECT path,body,ver FROM docs WHERE parent=? ORDER BY path', (parent,))]

def write(path, body, merge=False):
    parent, name = path.rsplit('/', 1)
    old = db.execute('SELECT body,ver FROM docs WHERE path=?', (path,)).fetchone()
    if body is None:
        db.execute('DELETE FROM docs WHERE path=?', (path,))
        ver = 0
    else:
        if merge:
            if not old:
                raise ValueError('missing')
            body = {**json.loads(old[0]), **body}
        text = json.dumps(body, separators=(',', ':'))
        if len(text) > 1_000_000:
            raise ValueError('too large')
        ver = secrets.randbits(48)
        db.execute('REPLACE INTO docs VALUES(?,?,?,?)', (path, parent, text, ver))
    for c in list(clients.values()):
        if parent in c.subs:
            c.send({'t': 'doc', 'c': parent, 'd': [name, body, ver]})

# ---------- one connected screen ----------
class Client:
    def __init__(self, sock, rfile):
        self.sock, self.rfile = sock, rfile
        self.id, self.subs, self.presence = secrets.token_hex(6), set(), {}
        self.out = queue.Queue(4000)
        threading.Thread(target=self.pump, daemon=True).start()

    def send(self, msg):
        self.raw(1, json.dumps(msg, separators=(',', ':')).encode())

    def raw(self, op, data):
        n = len(data)
        head = bytes([0x80 | op]) + (bytes([n]) if n < 126 else b'\x7e' + struct.pack('>H', n) if n < 65536 else b'\x7f' + struct.pack('>Q', n))
        try:
            self.out.put_nowait(head + data)
        except queue.Full:            # a screen that stopped listening: let it reconnect
            self.close()

    def pump(self):
        """Sends from its own thread, so a sleeping phone never holds up the others."""
        try:
            while True:
                try:
                    b = self.out.get(timeout=20)
                except queue.Empty:
                    b = b'\x89\x00'   # ping
                if b is None:
                    return
                self.sock.sendall(b)
        except OSError:
            self.close()

    def close(self):
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    def frames(self):
        buf = b''
        def need(n):
            d = self.rfile.read(n)
            if len(d) < n:
                raise EOFError
            return d
        while True:
            a, b = need(2)
            n = b & 127
            if n == 126: n = struct.unpack('>H', need(2))[0]
            elif n == 127: n = struct.unpack('>Q', need(8))[0]
            if not b & 128 or n + len(buf) > 2_000_000:
                return
            mask = need(4)
            d = need(n)
            d = (int.from_bytes(d, 'big') ^ int.from_bytes((mask * (n // 4 + 1))[:n], 'big')).to_bytes(n, 'big') if n else b''
            op = a & 15
            if op == 8: return
            if op == 9: self.raw(10, d)
            if op in (0, 1):
                buf += d
                if a & 128:
                    yield json.loads(buf)
                    buf = b''

    def run(self):
        with lock:
            self.send({'t': 'hello', 'id': self.id, 'peers': [[c.id, c.presence] for c in clients.values()]})
            clients[self.id] = self
            self.tell({'t': 'peer', 'id': self.id, 'p': {}})
        try:
            for m in self.frames():
                with lock:
                    self.handle(m)
        except (EOFError, OSError, ValueError, KeyError, TypeError, AttributeError):
            pass
        finally:
            with lock:
                clients.pop(self.id, None)
                self.tell({'t': 'left', 'id': self.id})
            self.out = queue.Queue() if self.out.full() else self.out
            self.out.put(None)

    def tell(self, msg):
        for c in list(clients.values()):
            if c is not self:
                c.send(msg)

    def handle(self, m):
        t = m['t']
        if t == 'pres':
            self.presence = dict(m['p'])
            return self.tell({'t': 'peer', 'id': self.id, 'p': self.presence})
        path = m['path']
        if not PATH.fullmatch(path):
            return self.send({'t': 'no', 'n': m.get('n')})
        if t == 'sub':
            self.subs.add(path)
            return self.send({'t': 'list', 'c': path, 'd': listing(path)})
        if t == 'unsub':
            return self.subs.discard(path)
        if t == 'get':
            return self.send({'t': 'ok', 'n': m['n'], 'd': listing(path)})
        try:
            if '/' not in path or t not in ('set', 'update', 'delete'):
                raise ValueError
            write(path, None if t == 'delete' else dict(m['d']), t == 'update')
            self.send({'t': 'ok', 'n': m['n']})
        except (ValueError, TypeError):
            self.send({'t': 'no', 'n': m['n']})
        except sqlite3.Error as e:
            print('Could not save:', e)
            self.send({'t': 'no', 'n': m['n'], 'code': 'unavailable'})

# ---------- web server ----------
class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    timeout = 75

    def log_message(self, *a):
        pass

    def reply(self, code, body, kind='text/html; charset=utf-8', extra=()):
        body = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        for k, v in (('Content-Type', kind), ('Content-Length', str(len(body))), ('X-Content-Type-Options', 'nosniff'),
                     ('Referrer-Policy', 'no-referrer'), ('X-Frame-Options', 'SAMEORIGIN'), *extra):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def allowed(self):
        """Only devices that opened the secret link, and only from this page itself."""
        try:
            got = SimpleCookie(self.headers.get('Cookie', ''))['wb'].value
        except Exception:
            return False
        origin = self.headers.get('Origin')
        return hmac.compare_digest(got.encode(), KEY.encode()) and (not origin or urlsplit(origin).netloc == self.headers.get('Host'))

    def do_GET(self):
        u = urlsplit(self.path)
        if u.path == '/_hello':
            return self.reply(200, 'whiteboard', 'text/plain')
        if u.path == '/':
            k = parse_qs(u.query).get('k', [''])[0]
            if not (hmac.compare_digest(k.encode(), KEY.encode()) or self.allowed()):
                return self.reply(403, '<!DOCTYPE html><meta name=viewport content="width=device-width"><title>Whiteboard</title><p style="font:18px system-ui;margin:3em 1.5em">To open this whiteboard, scan the code shown under <b>Phone</b> on the computer.</p>')
            return self.reply(200, page(), extra=(('Set-Cookie', f'wb={KEY}; Path=/; Max-Age=31536000; HttpOnly; SameSite=Strict'), ('Cache-Control', 'no-store')))
        if not self.allowed():
            return self.reply(403, 'Not allowed', 'text/plain')
        if u.path == '/_live' and self.headers.get('Upgrade', '').lower() == 'websocket':
            return self.live()
        m = re.fullmatch(r'/_blob/([a-z0-9]{32})', u.path)
        f = DATA / 'pictures' / m[1] if m else None
        if f and f.exists():
            b = f.read_bytes()
            return self.reply(200, b, kind_of(b) or 'application/octet-stream', (('Cache-Control', 'private, max-age=31536000, immutable'),))
        self.reply(404, 'Not found', 'text/plain')

    def do_POST(self):
        n = int(self.headers.get('Content-Length') or 0)
        if self.path != '/_upload' or not self.allowed() or not self.headers.get('Origin') or not 0 < n <= 32 << 20:
            self.close_connection = True
            return self.reply(403, 'Not allowed', 'text/plain')
        b = self.rfile.read(n)
        if not kind_of(b):
            return self.reply(415, 'Not a picture', 'text/plain')
        i = secrets.token_hex(16)
        (DATA / 'pictures' / i).write_bytes(b)
        self.reply(200, json.dumps({'id': i}), 'application/json')

    def live(self):
        accept = base64.b64encode(hashlib.sha1((self.headers['Sec-WebSocket-Key'] + '258EAFA5-E914-47DA-95CA-C5AB0DC85B11').encode()).digest()).decode()
        self.send_response(101)
        for k, v in (('Upgrade', 'websocket'), ('Connection', 'Upgrade'), ('Sec-WebSocket-Accept', accept)):
            self.send_header(k, v)
        self.end_headers()
        self.close_connection = True
        self.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        Client(self.connection, self.rfile).run()

def kind_of(b):
    return next((k for h, k in KINDS.items() if b.startswith(h) and (h != b'RIFF' or b[8:12] == b'WEBP')), None)

class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    def server_bind(self):            # skips a slow name lookup that the default does
        # On Windows, REUSEADDR would let two programs share the port.
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE if WINDOWS else socket.SO_REUSEADDR, 1)
        self.socket.bind(self.server_address)
        self.server_address = self.socket.getsockname()
        self.server_name, self.server_port = 'whiteboard', self.server_address[1]
    def handle_error(self, request, address):
        if not isinstance(sys.exc_info()[1], OSError):
            super().handle_error(request, address)

def wifi_address():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(('192.0.2.1', 9))   # sends nothing: only asks which network would be used
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()

def link():
    ip = wifi_address()
    return f'http://{ip}:{server.server_port}/?k={KEY}' if ip and not ip.startswith('127.') else ''

def page():
    s = (HERE / 'index.html').read_text(encoding='utf-8')
    url = link()
    s = s.replace('<head>', '<head>\n<script>' + SHIM + '</script>', 1)
    s = re.sub(r"const QR='.*?';", lambda m: 'const QR=' + json.dumps(qr(url) if url else '').replace('</', '<\\/') + ';', s, count=1)
    how = (f'Scan this with your phone camera while the phone is on the <b>same Wi-Fi</b> as this computer. Or type this address:<br><b style="user-select:text;-webkit-user-select:text;overflow-wrap:anywhere">{url}</b>'
           if url else 'This computer is not on a network. Join your Wi-Fi, then reload this page.')
    return re.sub(r'(<p id="linkHow">).*?(</p>)', lambda m: m[1] + how + m[2], s, count=1)

# ---------- QR code (byte mode, level L, up to 106 characters) ----------
def qr(text):
    data = text.encode()
    for v, (cap, ec) in enumerate(((19, 7), (34, 10), (55, 15), (80, 20), (108, 26)), 1):
        if len(data) + 2 <= cap: break
    else:
        return ''
    bits = '0100' + f'{len(data):08b}' + ''.join(f'{b:08b}' for b in data) + '0000'
    cw = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    cw += [(236, 17)[i % 2] for i in range(cap - len(cw))]
    exp = [1]
    for _ in range(254):
        x = exp[-1] << 1
        exp.append(x ^ 0x11d if x > 255 else x)
    log = {x: i for i, x in enumerate(exp)}
    mul = lambda a, b: exp[(log[a] + log[b]) % 255] if a and b else 0
    gen = [1]
    for i in range(ec):
        gen = [a ^ mul(b, exp[i]) for a, b in zip(gen + [0], [0] + gen)]
    rem = cw + [0] * ec
    for i in range(cap):
        f = rem[i]
        for j, g in enumerate(gen):
            rem[i + j] ^= mul(g, f)
    stream = ''.join(f'{b:08b}' for b in cw + rem[cap:]) + '0' * 7
    n = 17 + 4 * v
    m = [[None] * n for _ in range(n)]          # m[y][x]
    for cx, cy in ((3, 3), (n - 4, 3), (3, n - 4)):
        for y in range(cy - 4, cy + 5):
            for x in range(cx - 4, cx + 5):
                if 0 <= x < n and 0 <= y < n:
                    m[y][x] = max(abs(x - cx), abs(y - cy)) in (0, 1, 3)
    if v > 1:
        for y in range(-2, 3):
            for x in range(-2, 3):
                m[n - 7 + y][n - 7 + x] = max(abs(x), abs(y)) != 1
    for i in range(8, n - 8):
        m[6][i] = m[i][6] = i % 2 == 0
    r = f = 8 << 10                             # level L, mask 0
    for i in range(14, 9, -1):
        if r >> i & 1: r ^= 0x537 << (i - 10)
    f = (f | r) ^ 0x5412
    a = [(8, i) for i in range(6)] + [(8, 7), (8, 8), (7, 8)] + [(14 - i, 8) for i in range(9, 15)]
    b = [(n - 1 - i, 8) for i in range(8)] + [(8, n - 15 + i) for i in range(8, 15)]
    for spots in (a, b):
        for i, (x, y) in enumerate(spots):
            m[y][x] = bool(f >> i & 1)
    m[n - 8][8] = True
    k, up = 0, True
    for right in range(n - 1, 0, -2):
        if right <= 6: right -= 1
        for y in (range(n - 1, -1, -1) if up else range(n)):
            for x in (right, right - 1):
                if m[y][x] is None:
                    m[y][x] = (stream[k] == '1') ^ ((x + y) % 2 == 0)
                    k += 1
        up = not up
    d = ''.join(f'M{x + 2} {y + 2}h1v1h-1z' for y in range(n) for x in range(n) if m[y][x])
    return f'<svg viewBox="0 0 {n + 4} {n + 4}" role="img" aria-label="QR code for this whiteboard" shape-rendering="crispEdges"><path d="{d}"/></svg>'

# ---------- the page's side of the link ----------
# Offers the same storage and live-room calls that the page uses online, backed by this program.
SHIM = r'''
(()=>{
  let ws=null,id='',n=0,mine={},timer=0,sendT=0,down=0,warned=false;
  const waits=new Map(),subs=new Map(),peers=new Map(),watch=new Set();
  const freeze=(i,v)=>({id:i,exists:true,data:()=>v,metadata:{fromCache:false,hasPendingWrites:false}});
  const offline=()=>({code:'unavailable',message:'The computer cannot be reached'});
  const live=()=>ws&&ws.readyState===1;
  const ask=m=>new Promise((ok,no)=>{if(!live())return no(offline());m.n=++n;waits.set(n,{ok,no});ws.send(JSON.stringify(m))});
  function connect(){
    ws=new WebSocket((location.protocol==='https:'?'wss://':'ws://')+location.host+'/_live');const me=ws;
    me.onmessage=e=>{if(me===ws)hear(JSON.parse(e.data))};
    me.onclose=()=>{
      if(me!==ws)return;ws=null;for(const w of waits.values())w.no(offline());waits.clear();
      const left=view().filter(p=>!p.sameTab);peers.clear();if(left.length)told({left});
      if(!down){down=Date.now();setTimeout(()=>{if(down&&!live()){warned=true;try{toast('Lost the link to the computer. Keep this page open: your drawing is sent when it is back.')}catch{}}},3000)}
      clearTimeout(timer);timer=setTimeout(connect,1200);
    };
  }
  function hear(m){
    if(m.t==='hello'){
      id=m.id;peers.clear();for(const[i,p]of m.peers)peers.set(i,p);
      for(const c of subs.keys())ws.send(JSON.stringify({t:'sub',path:c}));
      ws.send(JSON.stringify({t:'pres',p:mine}));told({joined:view()});
      if(down){if(warned)try{toast('Linked again.')}catch{}down=0;warned=false;setTimeout(()=>{try{flushCloud()}catch{}},100)}
    }else if(m.t==='ok'||m.t==='no'){
      const w=waits.get(m.n);waits.delete(m.n);if(w)m.t==='ok'?w.ok(m.d):w.no({code:m.code||'invalid_argument',message:'Not saved'});
    }else if(m.t==='list'){
      const s=subs.get(m.c);if(!s)return;const now=new Map(m.d.map(d=>[d[0],d])),ch=[];
      for(const[i,d]of now)if(!s.docs.has(i)||s.docs.get(i)[2]!==d[2])ch.push({type:s.docs.has(i)?'modified':'added',doc:freeze(i,d[1])});
      for(const[i,d]of s.docs)if(!now.has(i))ch.push({type:'removed',doc:freeze(i,d[1])});
      const first=!s.ready;s.docs=now;s.ready=true;if(first||ch.length)s.fire(ch);
    }else if(m.t==='doc'){
      const s=subs.get(m.c);if(!s||!s.ready)return;const[i,v]=m.d,had=s.docs.get(i);
      if(v===null){if(!had)return;s.docs.delete(i);s.fire([{type:'removed',doc:freeze(i,had[1])}])}
      else{s.docs.set(i,m.d);s.fire([{type:had?'modified':'added',doc:freeze(i,v)}])}
    }else if(m.t==='peer'){
      const joined=!peers.has(m.id);peers.set(m.id,m.p);const p=view().filter(p=>p.peer===m.id);told(joined?{joined:p}:{updated:p});
    }else if(m.t==='left'){
      const p=view().filter(p=>p.peer===m.id);peers.delete(m.id);told({left:p});
    }
  }
  const view=()=>[[id,mine],...peers].map(([i,p])=>({peer:i,presence:p,isMe:true,sameTab:i===id,kind:'viewer',guest:false,by:null}));
  const told=c=>{const v=view();for(const f of watch)f({peers:v,joined:[],left:[],updated:[],...c})};
  const collection=path=>({
    limit(){return this},
    get:async()=>({docs:(await ask({t:'get',path})).map(d=>freeze(d[0],d[1]))}),
    onSnapshot(f){
      const s={docs:new Map(),ready:false,fire(ch){f({docs:[...s.docs.values()].map(d=>freeze(d[0],d[1])),metadata:{fromCache:false},docChanges:()=>ch})}};
      subs.set(path,s);if(live()&&id)ws.send(JSON.stringify({t:'sub',path}));
      return()=>{if(subs.get(path)===s){subs.delete(path);if(live())ws.send(JSON.stringify({t:'unsub',path}))}};
    }
  });
  const doc=path=>({set:d=>ask({t:'set',path,d}),update:d=>ask({t:'update',path,d}),delete:()=>ask({t:'delete',path})});
  const room={
    peers:view,onPeers(f){watch.add(f);if(id)queueMicrotask(()=>f({peers:view(),joined:view(),left:[],updated:[]}));return()=>watch.delete(f)},
    async presence(patch){
      mine={...mine,...patch};for(const k in mine)if(mine[k]===null)delete mine[k];
      if(!sendT)sendT=setTimeout(()=>{sendT=0;if(live()&&id)ws.send(JSON.stringify({t:'pres',p:mine}))},25);
    }
  };
  const assets={async upload(b){const r=await fetch('/_upload',{method:'POST',body:b});if(!r.ok)throw offline();return r.json()}};
  const downloads={async save({filename,data}){const a=document.createElement('a');a.href=URL.createObjectURL(data);a.download=filename;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(a.href),20000)}};
  window.claude={use:async k=>({db:{doc,collection},room,assets,downloads})[k]||null};
  connect();
  // A phone that wakes up reconnects at once instead of waiting.
  document.addEventListener('visibilitychange',()=>{if(!document.hidden&&!ws){clearTimeout(timer);connect()}});
})();
'''

def running(port):
    try:
        return urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f'http://127.0.0.1:{port}/_hello', timeout=2).read() == b'whiteboard'
    except Exception:
        return False

def window(url):
    """The small Windows window: open the board, or quit."""
    import ctypes, tkinter as tk
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)   # do not fall asleep while running
    w = tk.Tk()
    w.title('Whiteboard')
    w.resizable(False, False)
    try:
        w.iconbitmap(str(HERE / 'icon.ico'))
    except tk.TclError:
        pass
    f = tk.Frame(w, padx=24, pady=20)
    f.pack()
    tk.Label(f, text='Whiteboard is running', font=('Segoe UI', 15, 'bold')).pack(anchor='w')
    tk.Label(f, text='To draw from your phone, click Phone at the top of the whiteboard and scan the code. Keep this window open while you draw.',
             font=('Segoe UI', 10), wraplength=360, justify='left').pack(anchor='w', pady=(8, 16))
    row = tk.Frame(f)
    row.pack(anchor='w')
    tk.Button(row, text='Open whiteboard', font=('Segoe UI', 10), padx=10, command=lambda: webbrowser.open(url)).pack(side='left')
    tk.Button(row, text='Quit', font=('Segoe UI', 10), padx=10, command=w.destroy).pack(side='left', padx=8)
    w.mainloop()

def stop(why):
    if WINDOWS and getattr(sys, 'frozen', False):
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, why, 'Whiteboard', 0x30)
        sys.exit(1)
    sys.exit(why)

if __name__ == '__main__':
    app = '--app' in sys.argv         # started by the Mac app, which opens the browser itself
    own_window = WINDOWS and getattr(sys, 'frozen', False)
    quiet = app or '--no-browser' in sys.argv
    here = f"http://{'127.0.0.1' if WINDOWS else 'localhost'}:{PORT}/?k={KEY}"
    if running(PORT):
        print('The whiteboard is already running. Opening it.')
        if app: print('READY', here, flush=True)
        if not quiet: webbrowser.open(here)
        sys.exit()
    try:
        server = Server(('0.0.0.0', PORT), Handler)
    except OSError:
        stop(f'Another program is using port {PORT}. Close it and start the whiteboard again.')
    print('\n  Whiteboard is running.\n')
    print('  On this computer:', here)
    print('  On your phone:   ', link() or '(join a Wi-Fi network first)')
    print('\n  Keep this window open while you draw. Close it to stop.\n', flush=True)
    if app:
        print('READY', here, flush=True)
        def leave():                  # the app quit or crashed: stop too
            sys.stdin.read()
            os._exit(0)
        threading.Thread(target=leave, daemon=True).start()
    if not quiet: threading.Timer(.3, webbrowser.open, (here,)).start()
    if own_window:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        window(here)
        os._exit(0)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print('\n  Stopped.')
