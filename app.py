import http.server, json, secrets, time, threading, urllib.parse, os, urllib.request, urllib.error
from db import *

PORT = int(os.environ.get("PORT", "8765"))
if len(CFG["admin_password"]) < 12:
    raise SystemExit("Ustaw ADMIN_PASSWORD (minimum 12 znaków) w zmiennych środowiskowych.")
sessions, fails = {}, {}
sessions_lock = threading.Lock()

def account_for(user):
    rows = q("SELECT * FROM acc WHERE address=?", user)
    return rows[0] if rows else None

class H(http.server.BaseHTTPRequestHandler):
    def out(self, data, code=200, cookie=None, ctype="application/json"):
        body = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if cookie is not None:
            self.send_header("Set-Cookie", f"sid={cookie}; HttpOnly; Secure; SameSite=Lax; Path=/")
        self.end_headers()
        self.wfile.write(body)
    def who(self):
        sid = self.headers.get("Cookie", "").partition("sid=")[2].split(";")[0]
        with sessions_lock: return sessions.get(sid)
    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        if url.path in ("/", "/gen"):
            return self.out((ROOT / "index.html").read_bytes(), ctype="text/html")
        user = self.who()
        if not user: return self.out({"error":"Sesja wygasła."}, 401)
        if url.path == "/me": return self.out({"user": user})
        if user == "admin": return self.out({}, 403)
        account = account_for(user)
        if not account: return self.out({"error":"Nie znaleziono skrzynki."}, 404)
        try:
            if url.path == "/list":
                data = get_messages(account)
                # Catchmail already returns {messages}; Mail.tm is normalized in db.py.
                if "messages" not in data: data = {"messages": data.get("messages", []), "total": data.get("total", 0)}
                return self.out(data)
            if url.path == "/msg":
                mid = urllib.parse.parse_qs(url.query).get("id", [""])[0]
                return self.out(get_message(account, mid))
        except Exception as e:
            return self.out({"error": str(e)}, 502)
        return self.out({}, 404)
    def do_POST(self):
        if self.headers.get("Content-Type", "").split(";")[0] != "application/json": return self.out({}, 400)
        try:
            length = max(0, min(int(self.headers.get("Content-Length", 0)), 10000))
            d = json.loads(self.rfile.read(length) or b"{}")
        except Exception: return self.out({}, 400)
        if self.path == "/login":
            ip = self.headers.get("X-Forwarded-For", self.client_address[0]).split(",")[0].strip()
            recent = fails[ip] = [t for t in fails.get(ip, []) if time.time() - t < 60]
            if len(recent) >= 5: return self.out({"error":"Za dużo prób."}, 429)
            login, pw = str(d.get("login", "")).strip().lower(), str(d.get("password", ""))
            real = CFG["admin_password"] if login == "admin" else next((r["password"] for r in q("SELECT password FROM acc WHERE address=?", login)), None)
            if real is None or not secrets.compare_digest(real.encode(), pw.encode()):
                recent.append(time.time()); return self.out({"error":"Nieprawidłowy login lub hasło."}, 401)
            sid = secrets.token_urlsafe(32)
            with sessions_lock: sessions[sid] = login
            return self.out({"user": login}, cookie=sid)
        if self.path == "/logout":
            sid = self.headers.get("Cookie", "").partition("sid=")[2].split(";")[0]
            with sessions_lock: sessions.pop(sid, None)
            return self.out({}, cookie="")
        if self.who() != "admin": return self.out({}, 403)
        try:
            if self.path == "/gen":
                return self.out(create())
            if self.path == "/batch":
                count = max(1, min(int(d.get("count", 1)), 30))
                return self.out(create_many(count))
            if self.path == "/elo" and d.get("elo") in ELO:
                q("UPDATE acc SET elo=? WHERE code=?", d["elo"], d.get("code"))
                rows = q("SELECT * FROM acc WHERE code=?", d.get("code"))
                if rows: return self.out({"text": f"```\n{preset(rows[0])}\n```", "line": preset(rows[0], True)})
            if self.path == "/all": return self.out(q("SELECT * FROM acc ORDER BY id DESC LIMIT 500"))
        except Exception as e:
            return self.out({"error": str(e)}, 502)
        return self.out({}, 404)
    def log_message(self, *a): pass

s = http.server.ThreadingHTTPServer(("0.0.0.0", PORT), H)
print(f"INBOX nasłuchuje na 0.0.0.0:{PORT}", flush=True)
s.serve_forever()
