# WatchVault

WatchVault is a self-hosted TV-show discovery and progress-tracking platform. Editors curate an approved TV catalog, members save shows to personal watchlists, track episode progress, and use a catalog-grounded AI Guide to discover what to watch.

## Current features

- Dark, responsive TV-show discovery experience with a curated hero carousel, release rows, trending picks, and mobile layouts.
- Django Admin workflow for imports, publication, editorial review, and homepage placement.
- TVmaze-powered catalog imports, episode guides, posters, show metadata, and daily catalog refresh.
- Fast local-first search that ranks exact and prefix title matches before broader matches and can bring in new TVmaze results.
- Member accounts with a multi-status watchlist: Plan to Watch, Watching, Completed, and Dropped.
- Episode-level progress tracking, including seasons, overall episode numbers, a Continue Watching section, and progress updates.
- Public show detail pages with a paginated episode guide, current-episode selection, long-running-show overall-episode lookup, and retry handling when episode data is temporarily unavailable.
- Catalog-grounded Ask WatchVault assistant for signed-in members, powered by OpenAI embeddings, PostgreSQL/pgvector retrieval, and links back to show profiles.
- Docker Compose, automated Django tests, GitHub Actions, Caddy HTTPS routing, and separate QA/production environments.

## Live environments

| Environment | Address | Purpose |
| --- | --- | --- |
| QA | [qa.jybdeployment.com](https://qa.jybdeployment.com) | Test current changes before release. |
| Current production | [jybdeployment.com](https://jybdeployment.com) | Existing public deployment. |
| Planned production address | `watchvault.jybdeployment.com` | DNS points to the server; Caddy routing still needs the server administrator step before it can go live. |

## Run locally

1. Copy `.env.example` to `.env` and change the development values.
2. Run `docker compose up --build`.
3. In another terminal, run `docker compose exec web python manage.py migrate`.
4. Create an administrator with `docker compose exec web python manage.py createsuperuser`.
5. Open `http://localhost:8000` and `/admin/`.

## Catalog and editorial workflow

WatchVault uses [TVmaze's REST API](https://www.tvmaze.com/api) as its TV-only catalog source. After starting the containers and applying migrations, import one show at a time as an editorial **draft**:

```text
docker compose exec web python manage.py import_tvmaze "The Bear"
```

Review the imported profile in Django Admin and publish it only when it is ready. For a deliberate demo import, add `--publish`.

Editorial users can also choose which complete, reviewed shows appear in the hero, Trending Top 6, and fresh discovery rows. Imports never automatically replace those hand-picked placements.

TVmaze allows free use with attribution and ShareAlike requirements; WatchVault retains source information and displays required attribution.

## AI Guide and embeddings

The signed-in **Ask WatchVault** assistant only searches WatchVault's published catalog. Each published show has one semantic document made from its title, genres, network, summary, and key metadata. The `embed_catalog` command creates or refreshes only changed embeddings:

```text
docker compose exec web python manage.py embed_catalog --all
```

The daily server refresh first imports scheduled TVMaze data, then refreshes changed embeddings only when an OpenAI API key is configured. API keys belong in the server environment file and must never be committed.

## Documentation

- [Canonical technical and operations guide](docs/CANONICAL.md)
- [Project brief](docs/project-brief.md)
- [Information architecture](docs/information-architecture.md)
- [Architecture and delivery plan](docs/architecture.md)
- [Living project log](PROJECT_LOG.md)
- [Server deployment guide](deploy/DEPLOYMENT.md)

## Portfolio highlights

WatchVault demonstrates CMS planning, multi-user administration, content strategy, responsive UX, Docker-based deployment, CI testing, API integration, automated catalog operations, security-conscious environment handling, and an initial retrieval-augmented generation workflow.

## Original project

The PHP files in the parent folder are retained as the original course-project prototype. New work belongs in this `watchvault/` application.
