import os, secrets, string
from pathlib import Path
import psycopg
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parent
DATABASE_URL = os.environ.get('DATABASE_URL', '').strip()
if not DATABASE_URL:
    raise RuntimeError('DATABASE_URL is missing. Add PostgreSQL and set DATABASE_URL in the service environment.')

DOMAIN = os.environ.get('DOMAIN', '123.info.pl').strip()
CFG = {
    'admin_password': os.environ.get('ADMIN_PASSWORD', ''),
    'discord_token': os.environ.get('DISCORD_TOKEN', ''),
    'discord_admin_ids': [x.strip() for x in os.environ.get('DISCORD_ADMIN_IDS', '').split(',') if x.strip()],
}
ELO = ['100-500', '501-1000', '1001-1500', '1501-2000', '2001+']
WORDS = 'Tiger River Stone Cloud Falcon Maple Shadow Rocket Silver Forest Panda Ocean Comet Wolf Ember Frost Lemon Castle Dragon Meadow Thunder Pixel Canyon Breeze Hunter'.split()


def q(sql, *args):
    # The original application used SQLite's '?' placeholders; psycopg uses '%s'.
    sql = sql.replace('?', '%s')
    with psycopg.connect(DATABASE_URL, row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            cur.execute(sql, args)
            return [dict(row) for row in cur.fetchall()] if cur.description else []


q('''CREATE TABLE IF NOT EXISTS acc (
    id BIGSERIAL PRIMARY KEY,
    code TEXT UNIQUE NOT NULL,
    address TEXT UNIQUE NOT NULL,
    password TEXT NOT NULL,
    elo TEXT
)''')


def create():
    pw = secrets.choice(WORDS) + f'{secrets.randbelow(1000):03d}' + secrets.choice('!@#$%&*?')
    name = 'user' + ''.join(secrets.choice(string.ascii_lowercase + string.digits) for _ in range(6))
    code = ''.join(secrets.choice('ABCDEFGHJKLMNPQRSTUVWXYZ23456789') for _ in range(6))
    q('INSERT INTO acc(code,address,password,elo) VALUES(?,?,?,?)', code, f'{name}@{DOMAIN}', pw, '1501-2000')
    return q('SELECT * FROM acc WHERE code=?', code)[0]


def preset(a, line=False):
    f = [('email', 'https://i2.ethiodeploy.app/'), ('email address', a['address']), ('email password', a['password']),
         ('password', a['password']), ('ELO', a['elo'] or '-'), ('code', a['code'])]
    return '::'.join(v for _, v in f) if line else '\n'.join(f'{k}: {v}' for k, v in f)
