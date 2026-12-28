import os, secrets, string, json, time, threading, urllib.request, urllib.error, urllib.parse
from pathlib import Path
import psycopg
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parent
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
if not DATABASE_URL:
    raise RuntimeError("Brak DATABASE_URL. Dodaj PostgreSQL i zmienną DATABASE_URL.")

DOMAIN = os.environ.get("DOMAIN", "").strip()
CFG = {
    "admin_password": os.environ.get("ADMIN_PASSWORD", ""),
    "discord_token": os.environ.get("DISCORD_TOKEN", ""),
    "discord_admin_ids": [x.strip() for x in os.environ.get("DISCORD_ADMIN_IDS", "").split(",") if x.strip()],
    "catchmail_api_key": os.environ.get("CATCHMAIL_API_KEY", "").strip(),
}
ELO = ["100-500", "501-1000", "1001-1500", "1501-2000", "2001+"]
WORDS = "Velvet Silent Pixel Lunar Frosty Midnight Silver Cloudy Neon Cosmic Amber Mystic Solar Echo River Maple Shadow Rocket Forest Panda Ocean Comet Wolf Ember Lemon Dragon Meadow Breeze Nova Raven".split()
MAILTM_API = "https://api.mail.tm"
_api_lock = threading.Lock()
_api_next = 0.0
_domains = None
_domains_at = 0.0

def q(sql, *args):
    sql = sql.replace("?", "%s")
    with psycopg.connect(DATABASE_URL, row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            cur.execute(sql, args)
            return [dict(row) for row in cur.fetchall()] if cur.description else []

q("""CREATE TABLE IF NOT EXISTS acc (
    id BIGSERIAL PRIMARY KEY,
    code TEXT UNIQUE NOT NULL,
    address TEXT UNIQUE NOT NULL,
    password TEXT NOT NULL,
    elo TEXT
)""")
# Safe migrations: existing accounts remain marked as legacy Catchmail inboxes.
q("ALTER TABLE acc ADD COLUMN IF NOT EXISTS provider TEXT NOT NULL DEFAULT 'catchmail'")
q("ALTER TABLE acc ADD COLUMN IF NOT EXISTS provider_id TEXT")
q("ALTER TABLE acc ADD COLUMN IF NOT EXISTS provider_token TEXT")

def mailtm(method, path, payload=None, token=None):
    global _api_next
    url = MAILTM_API + path
    headers = {"Accept": "application/ld+json", "User-Agent": "INBOX/3"}
    data = None
    if payload is not None:
        data = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    # Stay below Mail.tm's documented 8 requests/second/IP quota.
    with _api_lock:
        delay = _api_next - time.monotonic()
        if delay > 0: time.sleep(delay)
        _api_next = time.monotonic() + 0.14
        try:
            with urllib.request.urlopen(req, timeout=20) as res:
                raw = res.read()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:500]
            if e.code == 429:
                raise RuntimeError("Mail.tm chwilowo ograniczył zapytania. Spróbuj ponownie za moment.") from e
            raise RuntimeError(f"Mail.tm HTTP {e.code}: {detail}") from e
        except (OSError, ValueError) as e:
            raise RuntimeError(f"Nie udało się połączyć z Mail.tm: {e}") from e

def get_domains():
    global _domains, _domains_at
    if _domains and time.time() - _domains_at < 900:
        return _domains
    result = mailtm("GET", "/domains?page=1")
    items = result.get("hydra:member", [])
    active = [x["domain"] for x in items if x.get("isActive", True) and x.get("domain")]
    if not active:
        raise RuntimeError("Mail.tm nie udostępnia teraz aktywnej domeny.")
    _domains, _domains_at = active, time.time()
    return active

def create():
    # Use an attractive, pronounceable address and a random mailbox password.
    password = secrets.token_urlsafe(15)
    code = "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(6))
    for attempt in range(5):
        domain = DOMAIN.lstrip("@") if DOMAIN else secrets.choice(get_domains())
        local = (secrets.choice(WORDS).lower() + "." + secrets.choice(WORDS).lower() +
                 str(secrets.randbelow(900) + 100))
        address = f"{local}@{domain}"
        try:
            acc = mailtm("POST", "/accounts", {"address": address, "password": password})
            auth = mailtm("POST", "/token", {"address": address, "password": password})
            provider_id = acc.get("id") or acc.get("@id", "").rstrip("/").split("/")[-1]
            token = auth.get("token")
            if not provider_id or not token:
                raise RuntimeError("Mail.tm nie zwrócił identyfikatora skrzynki lub tokenu.")
            q("INSERT INTO acc(code,address,password,elo,provider,provider_id,provider_token) VALUES(?,?,?,NULL,'mailtm',?,?)",
              code, address, password, provider_id, token)
            return q("SELECT * FROM acc WHERE code=?", code)[0]
        except RuntimeError as e:
            # Retry only on an address collision; surface other provider errors.
            if "already exists" in str(e).lower() or "address" in str(e).lower() and attempt < 4:
                continue
            raise
    raise RuntimeError("Nie udało się wygenerować unikalnego adresu. Spróbuj ponownie.")

def create_many(count):
    count = max(1, min(int(count), 30))
    made, errors = [], []
    for _ in range(count):
        try: made.append(create())
        except Exception as e:
            errors.append(str(e))
            if len(errors) >= 3: break
    return {"created": made, "errors": errors}

def get_messages(account):
    if account.get("provider") == "mailtm":
        data = mailtm("GET", "/messages?page=1", token=account["provider_token"])
        items = data.get("hydra:member", [])
        return {"messages": [{
            "id": m.get("id"), "from": (m.get("from") or {}).get("address", "unknown"),
            "subject": m.get("subject") or "(bez tematu)", "date": m.get("createdAt", ""),
            "intro": m.get("intro", ""), "seen": m.get("seen", False)
        } for m in items], "total": data.get("hydra:totalItems", len(items))}
    # Legacy Catchmail accounts are still supported. Anonymous API is limited
    # to one request / 20 seconds / IP; set CATCHMAIL_API_KEY for a higher quota.
    address = urllib.parse.quote(account["address"])
    return catchmail_request(f"/mailbox?page_size=100&address={address}", account)

def get_message(account, message_id):
    if account.get("provider") == "mailtm":
        m = mailtm("GET", "/messages/" + urllib.parse.quote(message_id, safe=""), token=account["provider_token"])
        html = m.get("html") or []
        if isinstance(html, list): html = "".join(html)
        return {"id": m.get("id"), "subject": m.get("subject", ""), "from": (m.get("from") or {}).get("address", ""),
                "body": {"text": m.get("text", ""), "html": html}, "attachments": m.get("attachments", [])}
    address = urllib.parse.quote(account["address"])
    return catchmail_request(f"/message/{urllib.parse.quote(message_id, safe='')}?mailbox={address}", account)

_catch_lock = threading.Lock()
_catch_next = 0.0
def catchmail_request(path, account=None):
    global _catch_next
    headers = {"User-Agent": "INBOX/3"}
    if CFG["catchmail_api_key"]: headers["X-API-Key"] = CFG["catchmail_api_key"]
    with _catch_lock:
        wait = _catch_next - time.monotonic()
        if wait > 0 and not CFG["catchmail_api_key"]:
            raise RuntimeError(f"Stara skrzynka Catchmail ma limit anonimowy. Odczekaj {int(wait)+1} s albo użyj nowej skrzynki Mail.tm.")
        _catch_next = time.monotonic() + (0.25 if CFG["catchmail_api_key"] else 20.5)
        try:
            with urllib.request.urlopen(urllib.request.Request("https://api.catchmail.io/api/v1/" + path, headers=headers), timeout=15) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 429: raise RuntimeError("Catchmail zwrócił limit 429. Dodaj CATCHMAIL_API_KEY lub użyj nowej skrzynki.")
            raise RuntimeError(f"Catchmail HTTP {e.code}") from e

def preset(a, line=False):
    f = [("email", a["address"].split("@")[-1]), ("email addres", a["address"]),
         ("email password", a["password"]), ("password", a["password"]),
         ("ELO", a.get("elo") or "-"), ("code", a["code"])]
    return "::".join(v for _, v in f) if line else "\n".join(f"{k}: {v}" for k, v in f)
