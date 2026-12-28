import http.server, json, secrets, time, threading, urllib.request, urllib.error, urllib.parse, os
from db import *
PORT, API = int(os.environ.get('PORT', '8765')), 'https://api.catchmail.io/api/v1/'
if len(CFG['admin_password']) < 12: raise SystemExit('Ustaw admin_password (min. 12 znaków) w config.json')
sessions, fails, cache, lock = {}, {}, {}, threading.Lock()
next_at = 0

def catch(path):
    """Jedno zapytanie na 20 s dla całego serwera."""
    global next_at
    with lock:
        if path in cache and time.time() - cache[path][0] < 20: return 200, cache[path][1]
        wait = next_at - time.time()
        if wait > 0: return 429, {'wait': int(wait) + 1}
        next_at = time.time() + 20.5
        try:
            with urllib.request.urlopen(urllib.request.Request(API + path, headers={'User-Agent': 'INBOX/2'}), timeout=15) as r:
                data = json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 429: next_at = time.time() + int(e.headers.get('Retry-After') or 20)
            return (429, {'wait': int(next_at - time.time()) + 1}) if e.code == 429 else (502, {})
        except (OSError, ValueError): return 502, {}
        cache[path] = (time.time(), data)
        return 200, data

class H(http.server.BaseHTTPRequestHandler):
    def out(self, data, code=200, cookie=None, ctype='application/json'):
        body = data if isinstance(data, bytes) else json.dumps(data).encode()
        self.send_response(code)
        self.send_header('Content-Type', ctype + '; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        if cookie is not None: self.send_header('Set-Cookie', f'sid={cookie}; HttpOnly; Secure; SameSite=Strict; Path=/')
        self.end_headers(); self.wfile.write(body)
    def who(self):
        return sessions.get(self.headers.get('Cookie', '').partition('sid=')[2].split(';')[0])
    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        if url.path in ('/', '/gen'): return self.out((ROOT / 'index.html').read_bytes(), ctype='text/html')
        user = self.who()
        if not user: return self.out({}, 401)
        if url.path == '/me': return self.out({'user': user})
        if user == 'admin': return self.out({}, 403)
        box = urllib.parse.quote(user)
        if url.path == '/list': code, data = catch(f'mailbox?page_size=100&address={box}')
        elif url.path == '/msg':
            mid = urllib.parse.quote(urllib.parse.parse_qs(url.query).get('id', [''])[0], safe='')
            code, data = catch(f'message/{mid}?mailbox={box}')
        else: return self.out({}, 404)
        self.out(data, code)
    def do_POST(self):
        if self.headers.get('Content-Type') != 'application/json': return self.out({}, 400)
        try: d = json.loads(self.rfile.read(max(0, min(int(self.headers.get('Content-Length', 0)), 2000))))
        except ValueError: return self.out({}, 400)
        if self.path == '/login':
            ip = self.headers.get('X-Forwarded-For', self.client_address[0]).split(',')[-1].strip()
            recent = fails[ip] = [t for t in fails.get(ip, []) if time.time() - t < 60]
            if len(recent) >= 5: return self.out({}, 429)
            login, pw = str(d.get('login', '')).strip().lower(), str(d.get('password', ''))
            real = CFG['admin_password'] if login == 'admin' else next((r['password'] for r in q('SELECT password FROM acc WHERE address=?', login)), None)
            if real is None or not secrets.compare_digest(real.encode(), pw.encode()):
                recent.append(time.time()); return self.out({}, 401)
            sid = secrets.token_urlsafe(32); sessions[sid] = login
            return self.out({'user': login}, cookie=sid)
        if self.path == '/logout': return self.out({}, cookie='')
        if self.who() != 'admin': return self.out({}, 403)
        if self.path == '/gen': return self.out(create())
        if self.path == '/elo' and d.get('elo') in ELO:
            q('UPDATE acc SET elo=? WHERE code=?', d['elo'], d.get('code'))
            rows = q('SELECT * FROM acc WHERE code=?', d.get('code'))
            if rows: return self.out({'text': f"```\n{preset(rows[0])}\n```", 'line': preset(rows[0], True)})
        if self.path == '/all': return self.out(q('SELECT * FROM acc ORDER BY id DESC'))
        self.out({}, 404)
    def log_message(self, *a): pass

s = http.server.ThreadingHTTPServer(('0.0.0.0', PORT), H)
print(f'INBOX nasłuchuje na 0.0.0.0:{PORT}', flush=True)
s.serve_forever()
