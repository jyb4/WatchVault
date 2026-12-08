#!/bin/sh
set -eu

cd /home/deploy/WatchVault-qa
/usr/bin/sudo -n /usr/bin/docker compose \
  --env-file /home/deploy/WatchVault-qa/.env.staging \
  -f /home/deploy/WatchVault-qa/compose.production.yaml \
  --project-name watchvault-staging \
  exec -T web python manage.py sync_tvmaze_schedule --days 7 --limit 36

# The command is idempotent: existing, unchanged show documents are skipped.
exec /usr/bin/sudo -n /usr/bin/docker compose \
  --env-file /home/deploy/WatchVault-qa/.env.staging \
  -f /home/deploy/WatchVault-qa/compose.production.yaml \
  --project-name watchvault-staging \
  exec -T web python manage.py embed_catalog --all
