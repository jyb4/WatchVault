# WatchVault canonical documentation

**Last updated:** 2026-12-08

**QA site:** [https://qa.jybdeployment.com](https://qa.jybdeployment.com)

**Current production site:** [https://jybdeployment.com](https://jybdeployment.com)
**Source repository:** [github.com/jyb4/WatchVault](https://github.com/jyb4/WatchVault)

This is the authoritative technical and operational reference for WatchVault. Update this document whenever the deployed architecture, data model, security posture, or release process changes.

## 1. Product

WatchVault is a self-hosted TV-show discovery platform. It gives visitors a curated catalog of television shows, lets members maintain personal watchlists and episode progress, and provides a catalog-grounded AI Guide for signed-in members.

The project intentionally focuses on TV shows only. Books and movies are not part of the current release.

## 2. Users and roles

| Role | What they can do |
| --- | --- |
| Visitor | Browse and search published shows. |
| Member | Browse published shows, maintain a watchlist, track episode progress, and use Ask WatchVault. |
| Editor | Import, review, edit, and publish TV-show entries through Django Admin. |
| Administrator | Manage all users, editorial content, and application settings. |

## 3. Technology

| Area | Choice |
| --- | --- |
| Application | Django 5.1, Python 3.13, Gunicorn |
| Database | PostgreSQL 16 with pgvector image support |
| Styling/static files | Django static files plus WhiteNoise |
| Catalog source | TVmaze REST API |
| Containers | Docker Compose |
| HTTPS/public proxy | Existing server Caddy instance |
| Source control | GitHub, `jyb4/WatchVault` |
| Retrieval | OpenAI embeddings + PostgreSQL/pgvector; later Neo4j graph discovery |

## 4. Content model

The primary catalog object is a `Show`. It stores a title, slug, synopsis, poster URL, premiere date, rating, network, genres, TVmaze source ID/link, import timestamp, and publishing status.

Imported entries begin as **drafts** by default. Editors review them in Django Admin before publishing. A deliberate `--publish` option exists for a known-good demo or seed import.

`WatchlistItem` links a signed-in member to a published show, prevents duplicates, records a status (Plan to Watch, Watching, Completed, or Dropped), and stores current season/episode progress plus update time.

`ShowEmbedding` stores one versioned semantic document and pgvector embedding for each eligible published show. Embeddings are regenerated only when the show document changes.

### Homepage curation

TVmaze imports are searchable catalog material; they are not automatic homepage placements. Editors use Django Admin to select complete records (poster art and synopsis required by the homepage) and set three placement controls on a `Show`:

- **Feature on home:** hero carousel.
- **Homepage trending:** Top Trending rail.
- **Homepage fresh:** Freshly Added and New & Upcoming rows.

`editorial_priority` is a higher-first number used to order each placement. The `seed_homepage_curation --apply --replace` command is a QA/demo convenience that selects the documented starter collection; normal editorial work should happen in `/admin/`.

The QA server runs the `deploy` account's `watchvault-qa-tvmaze-sync.sh` cron job daily at 6:00 AM America/New_York. Its bounded schedule import keeps the catalog and hybrid Fresh fallback current, refreshes changed semantic embeddings when OpenAI is configured, and does not alter hero, Trending, or editor-pinned Fresh placement.

### Editorial review queue

New TVmaze imports with a poster, synopsis, and rating enter **Shows → Editorial review → Ready for review** in Django Admin. Selecting a homepage placement or using **Mark selected shows as reviewed** removes an item from that queue. **Return selected shows to the review queue** reverses that decision. Existing catalog content is recorded as reviewed when this workflow is introduced, so the queue starts with genuinely new imports.

## 5. TVmaze integration

WatchVault imports a selected TVmaze search result rather than copying the entire TVmaze database.

```text
python manage.py import_tvmaze Severance
python manage.py import_tvmaze Severance --publish
```

The importer stores the source ID and URL, removes HTML from summaries, maps genres, handles connection/HTTP errors, and reports rate-limit failures. The site visibly credits TVmaze. Follow TVmaze's attribution and CC BY-SA requirements for all imported material.

## 6. Live architecture

```text
Browser
  ↓ HTTPS
Caddy on jybdeployment.com
  ↓ reverse proxy to 127.0.0.1:8080
WatchVault Gunicorn container
  ↓
PostgreSQL + pgvector container
```

Caddy owns ports 80 and 443 and must not be replaced by the WatchVault Compose stack. WatchVault binds only to loopback port `127.0.0.1:8080`.

QA uses the same pattern on `127.0.0.1:8081`, behind `qa.jybdeployment.com`. DNS for `watchvault.jybdeployment.com` points to the server, but its Caddy route has not yet been added; that requires server-administrator access.

The previous placeholder container is retained in a stopped state as `jyb-prod`; it is the immediate rollback option.

## 7. Environments and release process

### Local development

Use `compose.yaml` with `.env`. Docker Desktop must be running and the Windows account must be permitted to use its Docker engine.

### Server staging

Before a public release, start WatchVault in the separate QA Compose project on private port 8081:

```text
HOSTED_PORT=8081 docker compose --env-file .env.staging -f compose.production.yaml --project-name watchvault-staging up --build --detach
```

Verify its response locally on the server with the intended Host and `X-Forwarded-Proto: https` headers.

### Production promotion

1. Pull the approved `main` branch on the server.
2. Preserve a working fallback container.
3. Stop the active production container using port 8080.
4. Start WatchVault with `compose.production.yaml` and `HOSTED_PORT=8080`.
5. Verify the intended production hostname returns `200 OK`, renders WatchVault, and serves the stylesheet.
6. Record the deployed commit and outcome in `PROJECT_LOG.md`.

## 8. Rollback

If a release is unhealthy, stop the WatchVault production project and restart the stopped placeholder or previous known-good container:

```text
sudo docker start jyb-prod
```

Do not remove a working fallback until the new release has been verified.

## 9. Security and privacy

- `.env.production` exists only on the server and has restricted permissions.
- Never commit Django keys, database passwords, SSH private keys, or API secrets.
- Production redirects HTTP to HTTPS, uses secure session/CSRF cookies, and enables HSTS.
- PostgreSQL is not publicly exposed.
- Data-changing watchlist actions require signed-in users, POST requests, and CSRF validation.
- API content must retain required attribution and should not include unlicensed third-party review text.

## 10. Current release

- **QA address:** `https://qa.jybdeployment.com`
- **Current production address:** `https://jybdeployment.com`
- **Planned production address:** `https://watchvault.jybdeployment.com` (DNS ready; server route pending)
- **Initial WatchVault production release:** 2026-11-17
- **Catalog:** Editor-curated published TVmaze catalog with daily bounded schedule refreshes and semantic embeddings for eligible published shows
- **Public verification:** homepage and hashed stylesheet both returned HTTP 200 through Caddy

## 10.1 Discovery interface

The homepage uses a cinematic featured-show hero, horizontal editorial discovery rows, catalog search, Continue Watching cards, and a signed-in Ask WatchVault entry point. Search ranks exact/prefix title matches first, then popularity and broader matches, while using TVmaze only when needed. The visual direction is poster-first, dark, and responsive, with a WatchVault-specific slate/blue accent rather than a copy of any reference product.

## 10.2 Watchlist, episode guide, and AI Guide

Members can update watchlist status, set a current episode, mark an episode watched, and remove a show. The episode guide exposes TVmaze season/episode information, images, overall episode numbers for long-running shows, lazy loading, and retry states. Mobile shows fewer episode cards at a time to make scanning practical.

Ask WatchVault is a signed-in, catalog-only assistant. It combines vector similarity with explicit genre/mood evidence, generates concise bullet recommendations, and renders linked show cards. Follow-up intent such as “more” or “I do not like these” is handled with lightweight rules before retrieval. The configured daily limit is enforced per member when it is greater than zero.

## 11. Next milestones

1. Finish routing and HTTPS verification for `watchvault.jybdeployment.com`.
2. Review production AI Guide limits and OpenAI usage before inviting broader feedback.
3. Improve catalog breadth through editor-reviewed imports, especially underrepresented genres.
4. Add analytics, backups, monitoring, and a tested restore procedure.
5. Consider graph-based related-show discovery only after the catalog and editorial relationships are mature.
