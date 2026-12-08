#!/bin/sh
set -eu

cd /home/deploy/WatchVault
/usr/bin/sudo -n /usr/bin/docker compose \
  --env-file /home/deploy/WatchVault/.env.production \
  -f /home/deploy/WatchVault/compose.production.yaml \
  --project-name watchvault \
  exec -T web python manage.py sync_tvmaze_schedule --days 7 --limit 36

# Existing embeddings are skipped; new or changed show documents are refreshed
# when the production OpenAI key has been configured.
if /usr/bin/sudo -n /usr/bin/docker compose \
  --env-file /home/deploy/WatchVault/.env.production \
  -f /home/deploy/WatchVault/compose.production.yaml \
  --project-name watchvault \
  exec -T web sh -c '[ -n "${OPENAI_API_KEY:-}" ]'; then
  exec /usr/bin/sudo -n /usr/bin/docker compose \
    --env-file /home/deploy/WatchVault/.env.production \
    -f /home/deploy/WatchVault/compose.production.yaml \
    --project-name watchvault \
    exec -T web python manage.py embed_catalog --all
fi

echo "OpenAI is not configured for production; catalog refresh completed without embeddings."
