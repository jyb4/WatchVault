# WatchVault — living project log

This is the chronological record of progress, decisions, and next work. For the authoritative current architecture and operating procedures, use [the canonical documentation](docs/CANONICAL.md).

## Latest update — 2026-12-08

- Completed the first working RAG milestone: catalog embeddings are stored in pgvector, Ask WatchVault is available to signed-in members, and recommendations link back to show pages.
- Added daily QA catalog refresh plus changed-embedding refresh at 6:00 AM America/New_York.
- Added multi-status watchlists, per-show season/episode progress, Continue Watching, episode-level actions, and overall-episode lookup for long-running shows.
- Added public episode guides with images, season grouping, lazy loading, current-episode selection, and a friendly retry state when TVmaze is temporarily unavailable.
- Expanded editorial work in Django Admin: review queue, hero/trending/fresh curation, priority ordering, and scheduled catalog updates that do not overwrite editor choices.
- Reworked the responsive visual system across the home page, show pages, episode guide, watchlist, auth pages, mobile search, mobile AI Guide, and mobile Continue Watching carousel.
- Seeded and embedded additional Science-Fiction, Anime, Thriller/Mystery, and Horror catalog content for better discovery variety.
- DNS for `watchvault.jybdeployment.com` now points to the server. The remaining launch step is adding the Caddy route and reloading Caddy with server-administrator access. QA remains available at `qa.jybdeployment.com`.

## Project snapshot

- **Project:** WatchVault
- **Purpose:** A self-hosted, multi-user TV-show discovery CMS with personal watchlists, episode tracking, and a catalog-grounded AI Guide.
- **Primary stack:** Django, PostgreSQL, pgvector, Docker Compose; Neo4j is an optional later graph-service profile.
- **Catalog source:** [TVmaze API](https://www.tvmaze.com/api)
- **QA address:** `qa.jybdeployment.com`
- **Current production address:** `jybdeployment.com`
- **Planned production address:** `watchvault.jybdeployment.com` (DNS configured; Caddy route pending)
- **Original prototype:** PHP project retained outside this folder for reference only.

## Product decisions

| Decision | Why it was made | Status |
| --- | --- | --- |
| TV shows only | Keeps the first release focused; matches the selected API. | Confirmed |
| Django rebuild | Demonstrates CMS, roles, admin workflows, and maintainable server-side design. | Confirmed |
| Import to local catalog | Gives editors control and prevents a live API dependency on every page view. | Confirmed |
| Imported content begins as a draft | Supports editorial review, data quality, and responsible publishing. | Confirmed |
| TVmaze attribution | The API’s CC BY-SA license requires attribution and ShareAlike compliance. | Confirmed |
| Vector search before graph features | Semantic retrieval is the direct foundation for RAG; graph work follows a stable catalog. | Confirmed |

## Milestones

| Milestone | Deliverable | Status |
| --- | --- | --- |
| 1. Strategy and information architecture | Project brief, roles, sitemap, user journeys | Complete |
| 2. Development foundation | Django structure, Docker Compose, PostgreSQL/pgvector, Git repository | Complete |
| 3. Catalog CMS | Show/genre models, editorial statuses, Django Admin | Complete for current release; ongoing curation |
| 4. TVmaze import | Search-by-title import command, validation, attribution, schedule refresh | Complete for current release |
| 5. Member experience | Responsive design, registration, search, watchlist, and episode tracking | Complete for current release; ongoing UX refinement |
| 6. Semantic retrieval | Catalog documents, embeddings, pgvector search | Complete first milestone |
| 7. Graph discovery | People/show/genre relationship graph and related shows | Planned later |
| 8. RAG AI Guide | Catalog-only answers, show links, follow-up rules | Complete first milestone; needs production usage review |
| 9. Operations | Automated tests, GitHub Actions, server deployment, HTTPS, backups, analytics | In progress — QA deployment, daily automation, and HTTPS verified; backups/analytics remain |

## Current implementation

- Public routes include Home, TV Shows, Show Detail, authentication, My List, local/external search, episode-guide pages, and the signed-in AI Guide API.
- Django Admin supports editorial show and genre management, review workflow, placement priority, and homepage curation.
- A `Show` stores its TVmaze source, show metadata, publishing status, curation controls, episode-guide source data, and optional semantic document.
- `python manage.py import_tvmaze "Show Name"` imports the closest TVmaze result as a draft; `sync_tvmaze_schedule` supports bounded schedule refreshes.
- Search returns local catalog results first, ranks direct title matches highly, caches external discovery, and avoids waiting for TVmaze before rendering local matches.
- A watchlist item stores member status, current season, current episode, last update time, and progress derived from the selected episode guide.
- Ask WatchVault uses OpenAI embeddings and pgvector against published catalog entries only. It provides concise linked recommendations and has a configurable per-member daily limit.
- QA runs on a separate Compose project and port from production. The daily QA job refreshes TVmaze content and changed embeddings without changing editorial homepage choices.

## TVmaze integration rules

1. Import selected shows rather than mirror the complete TVmaze catalog.
2. Preserve the TVmaze show ID and source link for every imported entry.
3. Keep the visible TVmaze attribution in the application footer.
4. Use a recognizable User-Agent, back off after HTTP 429, and respect the documented request rate.
5. Review image and data licensing before production deployment; do not copy third-party review content without permission.

## Next work session

1. Add the `watchvault.jybdeployment.com` Caddy route and verify its HTTPS certificate.
2. Promote the approved QA commit to the production Compose project after the new route is ready.
3. Configure a nonzero production AI Guide daily limit before inviting broad public testing.
4. Add backups, monitoring, analytics, and a restore test.
5. Continue reviewing catalog coverage and curating the homepage through Django Admin.

## Evidence and verification

| Check | Result | Notes |
| --- | --- | --- |
| Docker Compose configuration | Passed | Development configuration parses successfully. |
| Django runtime/test suite | Passed in QA during feature work | Current code also has a small number of older expectation-only test failures that should be reconciled before a final public launch. |
| TVmaze API documentation reviewed | Complete | Search, detail, images, caching, rate-limit, and license rules reviewed. |
| Live production homepage | Passed | `https://jybdeployment.com` returns 200 through Caddy and renders WatchVault with a published TVmaze show. |
| Live production stylesheet | Passed | The hashed WatchVault stylesheet returns 200 and is cacheable. |
| Redesign, catalog search, watchlist, and episode guide | Passed in QA | Core manual flows were exercised with signed-in accounts, including episode progress and mobile layouts. |
| RAG AI Guide | Passed in QA | Tested catalog recommendations for Science-Fiction, Anime, Horror, and Mystery prompts. |
| New production DNS | Passed | `watchvault.jybdeployment.com` resolves to the server; Caddy route and HTTPS verification remain pending. |
