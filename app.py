import http.server, json, secrets, time, threading, urllib.request, urllib.error, urllib.parse, os
from db import *

PORT = int(os.environ.get('PORT', '8765'))
API = 'https://api.catchmail.io/api/v1/'
API_KEY = os.environ.get('CATCHMAIL_API_KEY', '').strip()
# Catchmail anonymous API: one request / 20 seconds / source IP.
# If an API key is configured, set CATCHMAIL_MIN_INTERVAL to the rate allowed for that key.
MIN_INTERVAL = max(1.0, float(os.environ.get('CATCHMAIL_MIN_INTERVAL', '20.5' if not API_KEY else '2.0')))
CACHE_TTL = max(1.0, float(os.environ.get('CATCHMAIL_CACHE_TTL', '4')))
if len(CFG['admin_password']) < 12:
    raise SystemExit('Ustaw ADMIN_PASSWORD (minimum 12 znaków) w zmiennych środowiskowych usługi.')

sessions, fails, cache = {}, {}, {}
lock = threading.Lock()
next_at = 0.0


def catch(path):
    """Globalny limiter zgodny z limitami Catchmail + krótki cache per endpoint."""
    global next_at
    now = time.time()
    with lock:
        cached = cache.get(path)
        if cached and now - cached[0] < CACHE_TTL:
            return 200, cached[1]
        wait = next_at - now
        if wait > 0:
            return 429, {'wait': max(1, int(wait + 0.999)), 'cached': False}
        next_at = now + MIN_INTERVAL
    headers = {'User-Agent': 'INBOX/3', 'Accept': 'application/json'}
    if API_KEY:
        headers['X-API-Key'] = API_KEY
    try:
        req = urllib.request.Request(API + path, headers=headers)
        with urllib.request.urlopen(req, timeout=18) as response:
            data = json.load(response)
        with lock:
            cache[path] = (time.time(), data)
        return 200, data
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            try:
                retry = int(exc.headers.get('Retry-After') or MIN_INTERVAL)
            except (TypeError, ValueError):
                retry = int(MIN_INTERVAL)
            with lock:
                next_at = max(next_at, time.time() + max(1, retry))
            return 429, {'wait': max(1, retry)}
        if exc.code == 404:
            return 404, {}
        return 502, {'error': 'Catchmail zwrócił błąd HTTP ' + str(exc.code)}
    except (OSError, ValueError, TimeoutError):
        return 502, {'error': 'Nie udało się połączyć z Catchmail.'}


class H(http.server.BaseHTTPRequestHandler):
    def out(self, data, code=200, cookie=None, ctype='application/json'):
        body = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', ctype + '; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'same-origin')
        if cookie is not None:
            self.send_header('Set-Cookie', f'sid={cookie}; HttpOnly; Secure; SameSite=Lax; Path=/; Max-Age=86400')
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
        if url.path in ('/', '/gen'):
            return self.out((ROOT / 'index.html').read_bytes(), ctype='text/html')
        user = self.who()
        if not user:
            return self.out({'error': 'unauthorized'}, 401)
        if url.path == '/me':
            return self.out({'user': user})
        if user == 'admin':
            return self.out({}, 403)
        mailbox = urllib.parse.quote(user, safe='@.+_-')
        if url.path == '/list':
            code, data = catch(f'mailbox?page_size=100&address={mailbox}')
        elif url.path == '/msg':
            mid = urllib.parse.parse_qs(url.query).get('id', [''])[0]
            if not mid or len(mid) > 200:
                return self.out({'error': 'Nieprawidłowy identyfikator wiadomości.'}, 400)
            mid = urllib.parse.quote(mid, safe='')
            code, data = catch(f'message/{mid}?mailbox={mailbox}')
        else:
            return self.out({}, 404)
        return self.out(data, code)

    def do_POST(self):
        data = self.read_json()
        if data is None:
            return self.out({'error': 'Nieprawidłowe dane JSON.'}, 400)
        if self.path == '/login':
            forwarded = self.headers.get('X-Forwarded-For', '')
            ip = (forwarded.split(',')[0].strip() if forwarded else self.client_address[0])[:80]
            now = time.time()
            recent = fails[ip] = [t for t in fails.get(ip, []) if now - t < 60]
            if len(recent) >= 5:
                return self.out({'error': 'Za dużo prób logowania.'}, 429)
            login = str(data.get('login', '')).strip().lower()[:254]
            password = str(data.get('password', ''))[:512]
            real = CFG['admin_password'] if login == 'admin' else next((r['password'] for r in q('SELECT password FROM acc WHERE address=?', login)), None)
            if real is None or not secrets.compare_digest(str(real).encode(), password.encode()):
                recent.append(now)
                return self.out({'error': 'Nieprawidłowy login lub hasło.'}, 401)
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
            return self.out(create())
        if self.path == '/elo' and data.get('elo') in ELO:
            q('UPDATE acc SET elo=? WHERE code=?', data['elo'], str(data.get('code', ''))[:20])
            rows = q('SELECT * FROM acc WHERE code=?', str(data.get('code', ''))[:20])
            if rows:
                return self.out({'text': f"```\n{preset(rows[0])}\n```", 'line': preset(rows[0], True)})
        if self.path == '/all':
            return self.out(q('SELECT * FROM acc ORDER BY id DESC'))
        return self.out({}, 404)

    def log_message(self, *args):
        pass


server = http.server.ThreadingHTTPServer(('0.0.0.0', PORT), H)
server.daemon_threads = True
print(f'INBOX nasłuchuje na 0.0.0.0:{PORT}; Catchmail min interval: {MIN_INTERVAL}s; API key: {bool(API_KEY)}', flush=True)
server.serve_forever()
