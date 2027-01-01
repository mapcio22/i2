import hashlib, os, re, secrets
from email import message_from_bytes, policy
from pathlib import Path
import psycopg
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parent
DATABASE_URL = os.environ.get('DATABASE_URL', '').strip()
if not DATABASE_URL:
    raise RuntimeError('DATABASE_URL is missing.')

DOMAIN = os.environ.get('DOMAIN', '123.info.pl').strip().lower()
PUBLIC_URL = os.environ.get('PUBLIC_URL', 'https://i2.ethiodeploy.app/')
RANDOM_CHARS = os.environ.get('RANDOM_CHARS') or '^_-=~'
PREFIX_RE = re.compile(r'(?!.*\.\.)[a-z0-9][a-z0-9._-]{0,31}')
CFG = {
    'admin_password': os.environ.get('ADMIN_PASSWORD', ''),
    'discord_token': os.environ.get('DISCORD_TOKEN', ''),
    'discord_admin_ids': [x.strip() for x in os.environ.get('DISCORD_ADMIN_IDS', '').split(',') if x.strip()],
}
ELO = ['100-500', '501-1000', '1001-1500', '1501-2000', '2001+']
WORDS = 'Tiger River Stone Cloud Falcon Maple Shadow Rocket Silver Forest Panda Ocean Comet Wolf Ember Frost Lemon Castle Dragon Meadow Thunder Pixel Canyon Breeze Hunter'.split()


def q(sql, *args):
    with psycopg.connect(DATABASE_URL, row_factory=dict_row, client_encoding='utf8') as conn:
        cur = conn.execute(sql.replace('?', '%s'), args)
        return cur.fetchall() if cur.description else []


with psycopg.connect(DATABASE_URL) as conn:
    conn.execute('SELECT pg_advisory_xact_lock(727001)')  # web and bot start together
    conn.execute('''CREATE TABLE IF NOT EXISTS acc (
        id BIGSERIAL PRIMARY KEY, code TEXT UNIQUE NOT NULL, address TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL, elo TEXT)''')
    conn.execute('''CREATE TABLE IF NOT EXISTS msg (
        id BIGSERIAL PRIMARY KEY, acc_id BIGINT NOT NULL REFERENCES acc(id) ON DELETE CASCADE,
        digest TEXT NOT NULL, sender TEXT, subject TEXT, body_text TEXT, body_html TEXT,
        received_at TIMESTAMPTZ NOT NULL DEFAULT now(), UNIQUE (acc_id, digest))''')


def create(prefix):
    prefix = prefix.strip().lower()
    if not PREFIX_RE.fullmatch(prefix):
        raise ValueError('Prefix: 1-32 characters (a-z, 0-9, . _ -), starting with a letter or digit.')
    for _ in range(20):
        address = f'{prefix}{secrets.choice(RANDOM_CHARS)}{secrets.randbelow(10**6):06d}@{DOMAIN}'
        pw = secrets.choice(WORDS) + f'{secrets.randbelow(1000):03d}' + secrets.choice('!@#$%&*?')
        code = ''.join(secrets.choice('ABCDEFGHJKLMNPQRSTUVWXYZ23456789') for _ in range(6))
        rows = q('INSERT INTO acc(code,address,password,elo) VALUES(?,?,?,?) ON CONFLICT DO NOTHING RETURNING *',
                 code, address, pw, '1501-2000')
        if rows:
            return rows[0]
    raise ValueError('Could not generate a free address. Try another prefix.')


def _header(msg, name):
    try:
        return str(msg[name] or '')
    except Exception:  # malformed header
        return ''


def _body(msg, kind):
    part = msg.get_body(preferencelist=(kind,))
    if part is None:
        return ''
    try:
        return part.get_content()
    except (LookupError, ValueError):  # unknown charset
        return (part.get_payload(decode=True) or b'').decode('utf-8', 'replace')


def store(address, envelope_from, raw):
    """Save a message. Returns False when the mailbox does not exist."""
    rows = q('SELECT id FROM acc WHERE address=?', address)
    if not rows:
        return False
    acc_id = rows[0]['id']
    msg = message_from_bytes(raw, policy=policy.default)
    values = [_header(msg, 'from') or envelope_from, _header(msg, 'subject'), _body(msg, 'plain'), _body(msg, 'html')]
    q('INSERT INTO msg(acc_id,digest,sender,subject,body_text,body_html) VALUES(?,?,?,?,?,?) ON CONFLICT DO NOTHING',
      acc_id, hashlib.sha256(raw).hexdigest(), *[v.replace('\x00', '') for v in values])
    q('DELETE FROM msg WHERE acc_id=? AND id NOT IN (SELECT id FROM msg WHERE acc_id=? ORDER BY id DESC LIMIT 200)', acc_id, acc_id)
    return True


def preset(a, line=False):
    f = [('email', PUBLIC_URL), ('email address', a['address']), ('email password', a['password']),
         ('password', a['password']), ('ELO', a['elo'] or '-'), ('code', a['code'])]
    return '::'.join(v for _, v in f) if line else '\n'.join(f'{k}: {v}' for k, v in f)
