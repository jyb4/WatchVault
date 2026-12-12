#!/bin/sh
set -eu

cd /home/deploy/WatchVault-qa
/usr/bin/sudo -n /usr/bin/docker compose \
  --env-file /home/deploy/WatchVault-qa/.env.staging \
  -f /home/deploy/WatchVault-qa/compose.production.yaml \
  --project-name watchvault-staging \
  exec -T web python manage.py sync_tvmaze_schedule --days 7 --limit 36

# Enrich a bounded batch of shows already in WatchVault. The following embedding
# pass sees the new tags and refreshes only the records whose documents changed.
/usr/bin/sudo -n /usr/bin/docker compose \
  --env-file /home/deploy/WatchVault-qa/.env.staging \
  -f /home/deploy/WatchVault-qa/compose.production.yaml \
  --project-name watchvault-staging \
  exec -T web python manage.py enrich_catalog --limit 18

# The command is idempotent: existing, unchanged show documents are skipped.
exec /usr/bin/sudo -n /usr/bin/docker compose \
  --env-file /home/deploy/WatchVault-qa/.env.staging \
  -f /home/deploy/WatchVault-qa/compose.production.yaml \
  --project-name watchvault-staging \
  exec -T web python manage.py embed_catalog --all
