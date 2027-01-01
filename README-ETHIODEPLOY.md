# INBOX — EthioDeploy deployment

This package keeps Catchmail, the `123.info.pl` mailbox domain, PostgreSQL, and the Discord bot. The web interface is in English.

## Deployment

- Build command: `pip install -r requirements.txt`
- Start command: `python launcher.py`
- Add a PostgreSQL service and provide its connection string as `DATABASE_URL`.
- Let EthioDeploy provide `PORT`.

## Environment variables

- `DATABASE_URL` — PostgreSQL connection string (required).
- `ADMIN_PASSWORD` — admin password (minimum 12 characters). The admin username is `admin`.
- `DISCORD_TOKEN` — Discord bot token; without it, only the website starts.
- `DISCORD_ADMIN_IDS` — comma-separated Discord administrator IDs.
- `DOMAIN` — generated mailbox domain; defaults to `123.info.pl`.
- `CATCHMAIL_API_KEY` — optional Catchmail API key, if available.
- `CATCHMAIL_MIN_INTERVAL` — minimum interval between API requests in seconds. Without a key, defaults to `20.5` for the anonymous Catchmail limit. With a key, defaults to `2.0`; set it to the rate allowed for your key.
- `CATCHMAIL_CACHE_TTL` — short response cache in seconds; defaults to `4`.

## Mailbox polling and API limits

The interface refreshes the inbox view every 5 seconds. This does not mean the anonymous API fetches new data every 5 seconds: Catchmail's anonymous limit is one request per 20 seconds per IP. The server respects this limit, uses a cache, and handles HTTP 429 `Retry-After` responses. Faster upstream polling requires an API key and a rate limit granted by Catchmail.

## Important

- `123.info.pl` remains the default generated mailbox domain. DNS/mail routing must already point to Catchmail.
- Catchmail mailboxes on custom domains may be accessible to anyone who knows the address. Use test data only; do not use them for important accounts or private information.
- A free web service may be put to sleep by the platform.
- Do not commit tokens, passwords, or `.env` files to the repository.
