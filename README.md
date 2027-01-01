# INBOX + Cloudflare Email Routing

Poczta → Cloudflare catch-all → `worker.js` → `POST /api/ingest` → PostgreSQL.

## 1. Aplikacja (EthioDeploy)
1. Wrzuć pliki do repozytorium GitHub tak, żeby `requirements.txt` i `launcher.py` były w głównym katalogu.
2. W EthioDeploy: New Project → wybierz repo, dodaj addon PostgreSQL (`DATABASE_URL` ustawi się sam).
3. Settings → Build → Start command: `python launcher.py`. Build command zostaw domyślny.
4. Zmienne: `ADMIN_PASSWORD`, `INBOX_INGEST_SECRET`, opcjonalnie `DISCORD_TOKEN`, `DISCORD_ADMIN_IDS`.
5. Panel admina: `/gen`, skrzynka: `/`.

Plan Free usypia aplikację po 30 minutach bez ruchu; bot Discord jest wtedy offline. Na stałe potrzebny jest plan Pro.
Jeśli adres aplikacji jest inny niż `i2.ethiodeploy.app`, zmień `PUBLIC_URL` i `INBOX_URL` w `wrangler.toml`.

## 2. Worker (na swoim komputerze, Node.js)
1. Token Cloudflare: szablon "Edit Cloudflare Workers", ograniczony do Twojego konta i strefy.
2. Ustaw `CLOUDFLARE_ACCOUNT_ID` i `CLOUDFLARE_API_TOKEN` jako zmienne środowiskowe.
3. `npx wrangler deploy`
4. `npx wrangler secret put INBOX_INGEST_SECRET` (ta sama wartość co w aplikacji).

## 3. Email Routing (panel Cloudflare, strefa 123.info.pl)
1. Włącz Email Routing. Usuń stare rekordy MX (`smtp.catchmail.io`) i dodaj te, które poda Cloudflare.
2. Catch-all → **Send to a Worker** → `inbox-email` → włącz.
3. Jeśli panel zażąda adresu docelowego, dodaj i zweryfikuj własny.

`CF_ZONE_ID` nie jest potrzebny: regułę ustawiasz ręcznie.

## 4. Test
Wygeneruj adres w `/gen`, wyślij na niego maila, zaloguj się na `/`.
Nic nie przyszło? `npx wrangler tail` i logi aplikacji. 401 = różne sekrety.

## Uwagi
- Aplikacja musi być stale włączona. Uśpiony hosting może oznaczać utratę lub odbicie poczty.
- Limit: 5 MB na wiadomość, 200 wiadomości na skrzynkę. Załączniki nie są wyświetlane.
- Stare konta w bazie zostają; stare wiadomości z Catchmail nie są przenoszone.
