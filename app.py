import http.server, json, secrets, time, os, urllib.parse
from db import *

PORT = int(os.environ.get('PORT', '8765'))
INGEST_SECRET = os.environ.get('INBOX_INGEST_SECRET', '').strip()
SECURE = 'Secure; ' if os.environ.get('COOKIE_SECURE', '1') != '0' else ''
MAX_MAIL = 5 * 1024 * 1024
if len(CFG['admin_password']) < 12:
    raise SystemExit('Set ADMIN_PASSWORD (at least 12 characters).')
if len(INGEST_SECRET) < 32:
    raise SystemExit('Set INBOX_INGEST_SECRET (at least 32 characters).')

sessions, fails = {}, {}


class H(http.server.BaseHTTPRequestHandler):
    def out(self, data, code=200, cookie=None, ctype='application/json'):
        body = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False, default=lambda o: o.isoformat()).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', ctype + '; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'same-origin')
        if cookie is not None:
            self.send_header('Set-Cookie', f'sid={cookie}; HttpOnly; {SECURE}SameSite=Lax; Path=/; Max-Age=86400')
        self.end_headers()
        self.wfile.write(body)

    def who(self):
        raw = self.headers.get('Cookie', '')
        sid = next((part.strip()[4:] for part in raw.split(';') if part.strip().startswith('sid=')), '')
        return sessions.get(sid)

    def read_json(self, limit=4000):
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if size < 0 or size > limit:
                return None
            value = json.loads(self.rfile.read(size) or b'{}')
            return value if isinstance(value, dict) else None
        except (ValueError, TypeError):
            return None

    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        if url.path in ('/', '/gen') or urllib.parse.unquote(url.path).startswith('/::'):  # /::address::password login link
            return self.out((ROOT / 'index.html').read_bytes(), ctype='text/html')
        user = self.who()
        if not user:
            return self.out({'error': 'unauthorized'}, 401)
        if url.path == '/me':
            return self.out({'user': user})
        if user == 'admin':
            return self.out({}, 403)
        if url.path == '/list':
            return self.out({'messages': q('SELECT m.id, m.sender AS "from", m.subject, m.received_at AS date FROM msg m JOIN acc a ON a.id=m.acc_id WHERE a.address=? ORDER BY m.id DESC LIMIT 100', user)})
        if url.path == '/msg':
            mid = urllib.parse.parse_qs(url.query).get('id', [''])[0]
            if not (mid.isascii() and mid.isdigit() and len(mid) < 18):
                return self.out({'error': 'Invalid message ID.'}, 400)
            rows = q('SELECT m.subject, m.body_text, m.body_html FROM msg m JOIN acc a ON a.id=m.acc_id WHERE a.address=? AND m.id=?', user, int(mid))
            if rows:
                r = rows[0]
                return self.out({'subject': r['subject'], 'body': {'text': r['body_text'], 'html': r['body_html']}})
        return self.out({}, 404)

    def ingest(self):
        given = self.headers.get('Authorization', '').encode()
        if not secrets.compare_digest(given, f'Bearer {INGEST_SECRET}'.encode()):
            return self.out({}, 401)
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= MAX_MAIL:
                return self.out({}, 413)
            to, sender = (urllib.parse.unquote(self.headers.get(h, '')) for h in ('X-Envelope-To', 'X-Envelope-From'))
            found = store(to.lower(), sender, self.rfile.read(size))
        except Exception as exc:
            print('Ingest failed:', type(exc).__name__, flush=True)
            return self.out({}, 500)
        return self.out({'ok': found}, 200 if found else 404)

    def do_POST(self):
        if self.path == '/api/ingest':
            return self.ingest()
        data = self.read_json()
        if data is None:
            return self.out({'error': 'Invalid JSON data.'}, 400)
        if self.path == '/login':
            forwarded = self.headers.get('X-Forwarded-For', '')
            ip = (forwarded.split(',')[-1].strip() if forwarded else self.client_address[0])[:80]
            now = time.time()
            recent = fails[ip] = [t for t in fails.get(ip, []) if now - t < 60]
            name = str(data.get('login', '')).strip().lower()[:254]
            tries = fails['u:' + name] = [t for t in fails.get('u:' + name, []) if now - t < 60]
            if len(recent) >= 5 or (name != 'admin' and len(tries) >= 5):
                return self.out({'error': 'Too many login attempts.'}, 429)
            login = str(data.get('login', '')).strip().lower()[:254]
            password = str(data.get('password', ''))[:512]
            real = CFG['admin_password'] if login == 'admin' else next((r['password'] for r in q('SELECT password FROM acc WHERE address=?', login)), None)
            if real is None or not secrets.compare_digest(str(real).encode(), password.encode()):
                recent.append(now)
                tries.append(now)
                return self.out({'error': 'Invalid username or password.'}, 401)
            sid = secrets.token_urlsafe(32)
            sessions[sid] = login
            return self.out({'user': login}, cookie=sid)
        if self.path == '/logout':
            raw = self.headers.get('Cookie', '')
            sid = next((part.strip()[4:] for part in raw.split(';') if part.strip().startswith('sid=')), '')
            sessions.pop(sid, None)
            return self.out({'ok': True}, cookie='; Max-Age=0')
        if self.who() != 'admin':
            return self.out({}, 403)
        if self.path == '/gen':
            try:
                count = min(max(int(data.get('count', 1)), 1), 50)
                return self.out([dict(create(str(data.get('prefix', ''))), url=PUBLIC_URL) for _ in range(count)])
            except (ValueError, TypeError) as exc:
                return self.out({'error': str(exc)}, 400)
        if self.path == '/delete':
            q('DELETE FROM acc WHERE code=?', str(data.get('code', ''))[:20])
            return self.out({'ok': True})
        if self.path == '/elo' and data.get('elo') in ELO:
            q('UPDATE acc SET elo=? WHERE code=?', data['elo'], str(data.get('code', ''))[:20])
            rows = q('SELECT * FROM acc WHERE code=?', str(data.get('code', ''))[:20])
            if rows:
                return self.out({'text': f"```\n{preset(rows[0])}\n```", 'line': preset(rows[0], True)})
        if self.path == '/all':
            return self.out([dict(a, url=PUBLIC_URL) for a in q('SELECT * FROM acc ORDER BY id DESC')])
        return self.out({}, 404)

    def log_message(self, *args):
        pass


server = http.server.ThreadingHTTPServer(('0.0.0.0', PORT), H)
server.daemon_threads = True
print(f'INBOX listening on 0.0.0.0:{PORT}; domain: {DOMAIN}', flush=True)
server.serve_forever()
