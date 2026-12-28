# INBOX — wdrożenie na EthioDeploy

## Pliki
- `app.py` — aplikacja WWW; nasłuchuje na `0.0.0.0:$PORT`.
- `bot.py` — bot Discord.
- `launcher.py` — uruchamia oba procesy w ramach jednego Web Service i wznawia je po awarii.
- `db.py` — PostgreSQL przez `DATABASE_URL`.

## Ustawienia usługi
- Runtime: Python
- Build command: `pip install -r requirements.txt`
- Start command: `python launcher.py`

## Zmienne środowiskowe
- `DATABASE_URL` — connection string PostgreSQL z dodatku bazy.
- `PORT` — zwykle ustawiany automatycznie przez platformę; nie wpisuj ręcznie, jeśli panel go dostarcza.
- `ADMIN_PASSWORD` — mocne hasło administratora, minimum 12 znaków.
- `DISCORD_TOKEN` — token bota Discord.
- `DISCORD_ADMIN_IDS` — identyfikatory Discord administratorów, oddzielone przecinkami.
- `DOMAIN` — domena używana do generowania adresów skrzynek; domyślnie `123.info.pl`.

Nie dodawaj `config.json`, `inbox.db`, tokenów ani haseł do repozytorium.

## Uwaga
Darmowa usługa może usypiać po okresie bezczynności. Gdy usługa zostanie uśpiona, zatrzymają się oba procesy. Sprawdź również, czy plan bazy PostgreSQL nie ma osobnego limitu czasu życia/pojemności.
