# WatchVault deployment guide

This guide prepares WatchVault for the Ubuntu server behind the existing Caddy proxy. Caddy owns ports 80/443, handles HTTPS, and forwards the public hostname to a loopback-only WatchVault container. WatchVault does **not** start another reverse proxy.

## Current server routes

| Hostname | Loopback port | Purpose |
| --- | --- | --- |
| `jybdeployment.com` | `8080` | Current production route |
| `qa.jybdeployment.com` | `8081` | QA environment |
| `watchvault.jybdeployment.com` | planned: `8080` | DNS is ready; add the Caddy route before launch |

Adding or changing a Caddy route needs server-administrator access. Keep QA on its own port and Compose project so it can be tested without affecting production.

## Before deployment

1. Install Docker Engine and Docker Compose on the server.
2. Clone the WatchVault repository onto the server.
3. Copy `.env.production.example` to `.env.production` and replace every example secret.

Never commit `.env.production`. It contains the database password and Django secret key.

## First deployment

From the project directory on the server, use the QA project and port 8081 first to verify a release without affecting production:

```text
HOSTED_PORT=8081 docker compose --env-file .env.staging -f compose.production.yaml --project-name watchvault-staging up --build --detach
curl -I -H "Host: qa.jybdeployment.com" -H "X-Forwarded-Proto: https" http://127.0.0.1:8081
```

After successful verification, deploy the approved commit with the production environment and `HOSTED_PORT=8080`, then verify the intended production hostname. Keep the previous known-good container or image available until the release is verified.

## Updating

```text
git pull --ff-only origin main
sudo docker compose --env-file .env.production -f compose.production.yaml --project-name watchvault up --build --detach
```

## Operations checklist

- Back up the `postgres_data` volume before upgrades and test restoring it.
- Review `docker compose -f compose.production.yaml logs --follow` after deployment.
- Keep the host operating system, Docker images, and Python dependencies updated.
- Set `DJANGO_DEBUG=False` and use a unique `DJANGO_SECRET_KEY` and database password.
- Do not expose PostgreSQL ports publicly.
- Add server monitoring and a scheduled backup before inviting users.

## QA daily TVmaze refresh

QA uses the `deploy` account's cron schedule to refresh the searchable TVmaze catalog every morning at 6:00 AM America/New_York. It runs the bounded `sync_tvmaze_schedule --days 7 --limit 36` command inside the QA container, then runs `embed_catalog --all` when an OpenAI API key is configured. The task only imports or updates catalog records and changed embeddings; it does not change the editorial hero, Trending, or pinned Fresh choices.

The versioned runner is `deploy/cron/watchvault-qa-tvmaze-sync.sh`. Install it once after pulling a release:

```text
chmod 755 deploy/cron/watchvault-qa-tvmaze-sync.sh
mkdir -p logs
crontab deploy/cron/watchvault-qa-tvmaze-sync.crontab
```

Check the schedule and most recent result with:

```text
crontab -l
tail -n 100 logs/tvmaze-sync.log
```

## Local testing

Start Docker Desktop, then use the development configuration:

```text
docker compose up --build --detach
docker compose exec web python manage.py migrate
docker compose exec web python manage.py createsuperuser
docker compose exec web python manage.py import_tvmaze "The Bear"
```

Visit `http://localhost:8000`. Publish imported drafts in `/admin/` before they appear in the public catalog.

## Production launch checklist

- Confirm the DNS A record resolves to the server.
- Add and validate the matching Caddy hostname route, then reload Caddy.
- Deploy the approved commit with the production environment file.
- Confirm HTTPS, the home page, authentication, search, a show detail page, and a watchlist action work.
- Confirm `OPENAI_API_KEY` and `AI_GUIDE_DAILY_LIMIT` have production-appropriate values before exposing Ask WatchVault widely.
- Keep QA available for the next round of changes.
