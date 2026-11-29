# PulseMe — Arabic News Search

PulseMe combines a searchable Arabic news archive, background RSS ingestion,
optional external news discovery, and a bilingual Next.js interface. Its FastAPI
backend cleans and deduplicates articles and persists collected RSS/website
content in SQLite.

Search uses normalized SQLite FTS5 and transparent relevance scoring. It does
not claim sentiment analysis, semantic understanding, or comprehensive coverage.

## How search works

1. On startup and every 15 minutes, the scheduler collects **all topics** from
   enabled RSS feeds into the archive. Searches do not wait for a feed refresh.
2. `POST /api/v1/search` searches saved articles, including older articles that
   no longer appear in a publisher's current feed.
3. If selected and configured, Brave News Search discovers additional Arabic
   articles in parallel. An external outage leaves archive results usable.
4. Results are deduplicated by canonical URL, content hash, and identical long
   normalized headlines. Phrase/title matches receive more weight than excerpt
   or body matches; recency and a small publisher repetition penalty refine the
   order. Similar but differently worded stories are not semantically clustered.
5. Each result identifies its publication date and whether it came from the
   archive or live discovery. Unknown publication dates stay unknown.

Topic mode requires all meaningful terms of a keyword entry, in any order.
Exact-phrase mode requires the normalized phrase. Additional keyword chips are
explicit OR alternatives. Arabic letter variants and diacritics are normalized;
Latin terms such as `AI` match whole tokens. There is no automatic synonym
expansion or Arabic stemming.

GDELT is disabled by default and absent from the user-facing source picker.

## What is implemented

- **Pluggable collectors** with a shared interface:
  - Legacy GDELT adapter (disabled by default).
  - Configurable RSS/Atom feeds (BBC Arabic, DW Arabic, France 24 Arabic,
    Al Jazeera Arabic and four Arabic technology/science feeds are configured by
    default).
  - Configurable website collector using sitemap discovery, search-page
    discovery or static article URLs. Disabled until sources are configured.
- **Safe HTTP layer** with timeouts, bounded response sizes, retries with
  backoff, `Retry-After` support and a per-source rate limiter.
- **Robots.txt enforcement** for website collection, enabled by default.
- **Cleaning** of HTML, entities, whitespace and control characters, plus
  Arabic/English language detection.
- **Deduplication** by canonical URL and SHA-256 content hash, both within a run
  and against previously stored articles.
- **Failure isolation**: one failing source or feed does not stop the rest of a
  collection run. Partial results are still persisted.
- **SQLite persistence** through async SQLAlchemy with portable column types,
  indexes and unique constraints. The database URL can be switched to
  PostgreSQL later without changing the domain model.
- **FastAPI endpoints** for collection, source status and article queries.
- **APScheduler ingestion** enabled by default, with broad RSS collection on
  startup and every 15 minutes.
- **Automated tests** for collectors, cleaning, deduplication, repository,
  collection orchestration, API behavior and a full mocked pipeline.

## Project layout

```text
frontend/
  package.json           Next.js frontend
  src/                   PulseMe single-page experience
backend/
  app/
    api/                 FastAPI dependencies and routes
    collectors/          GDELT, RSS and website collectors + registry
    database/            async engine, ORM model and repository
    scheduler/           optional APScheduler integration
    schemas/             Pydantic request/response and raw article models
    services/            cleaning, deduplication and collection orchestration
    utils/               HTTP, dates, language, logging and text helpers
    config.py            environment-driven settings
    main.py              application factory and lifespan
  tests/                 pytest suite
  requirements.txt
  requirements-dev.txt
pyproject.toml           pytest and ruff configuration
.env.example             documented configuration template
```

## Quick start (Windows PowerShell)

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend\requirements-dev.txt
Copy-Item .env.example .env
python -m uvicorn app.main:app --app-dir backend --reload
```

Open:

- API documentation: `http://127.0.0.1:8000/docs`
- Health check: `http://127.0.0.1:8000/health`
- Source status: `http://127.0.0.1:8000/api/v1/ingestion/sources`

The SQLite file defaults to `pulseme.db` in the working directory.

## Run the frontend

In a second PowerShell window:

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:3000`. The frontend calls the FastAPI service at
`http://127.0.0.1:8000` by default. Set `NEXT_PUBLIC_API_BASE_URL` in
`frontend/.env.local` if the backend is running elsewhere.

Frontend checks:

```powershell
cd frontend
npm run typecheck
npm run build
```

Use `http://localhost:3000/?debug=1` to reveal the developer-only diagnostics
panel. It is hidden during normal use and includes per-source counts plus the
visible articles' relevance score and matched field.

The results view sorts by relevance by default. Users can switch to newest or
oldest, choose topic or exact-phrase matching, and explicitly add related keyword
suggestions (including `AI`). The website and live-search cards show “requires
setup” until configured. The first feed refresh may take a little time; the UI
reports when the archive is still being refreshed.

### Optional live news search

Create a server-side `.env` using `.env.example`, then set:

```dotenv
BRAVE_SEARCH_API_KEY=your_key_here
SEARCH_TIMEOUT_SECONDS=10
SEARCH_MAX_EXTERNAL_RESULTS=20
```

Use a Brave subscription that supports its News Search endpoint:
`https://api.search.brave.com/res/v1/news/search`. Restart the backend after
changing settings. Never put this key in `NEXT_PUBLIC_*` or frontend files.

Without a key the archive still works; live search is shown as requiring setup.
The adapter is tested with mocked responses, but **live Arabic coverage has not
been verified with an account key**. Evaluate it against representative Arabic
queries before treating it as a dependable production source. There is one live
provider call per search, bounded by a timeout, with no automatic retry.

Provider results are displayed as snippets/metadata and are not persisted in
the archive. The RSS archive continues to grow independently. This keeps live
discovery separate from the existing RSS/website persistence schema.

## Configuration

All settings are environment variables and can also be placed in `.env` or
`backend/.env`. See `.env.example` for the full list. Important options:

| Variable | Default | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | `sqlite+aiosqlite:///./pulseme.db` | Async SQLAlchemy database URL |
| `DEFAULT_SOURCES` | `rss` | Ingestion sources used when a collect request omits `sources` |
| `GDELT_ENABLED` | `false` | Enable the legacy GDELT collector |
| `GDELT_MAX_RECORDS` | `50` | Maximum GDELT records per keyword query |
| `GDELT_TIMESPAN` | `7d` | Lookback window when no explicit date range is supplied |
| `GDELT_REQUEST_DELAY_SECONDS` | `5` | Delay between GDELT requests; values below 5 are raised to 5 |
| `GDELT_CONNECT_TIMEOUT_SECONDS` | `20` | GDELT-specific connection timeout; other sources keep the global timeout |
| `GDELT_MAX_RETRIES` | `1` | GDELT retry attempts after the first request |
| `GDELT_COOLDOWN_SECONDS` | `600` | Fail-fast period after a final GDELT HTTP 429 |
| `RSS_FEEDS` | eight Arabic feeds | JSON array of `{name,url,enabled}` |
| `RSS_MAX_ITEMS_PER_FEED` | `50` | Per-feed item cap |
| `WEBSITE_SOURCES` | `[]` | JSON array of permitted website configurations |
| `WEBSITE_RESPECT_ROBOTS` | `true` | Enforce robots.txt for websites |
| `COLLECTION_MAX_CONCURRENCY` | `3` | Concurrent source collection limit |
| `SCHEDULER_ENABLED` | `true` | Start background collection |
| `SCHEDULER_INTERVAL_MINUTES` | `15` | Feed refresh interval |
| `SCHEDULER_RUN_ON_START` | `true` | Start the initial refresh without waiting an interval |
| `SCHEDULER_KEYWORDS` | `[]` | Empty collects all RSS topics; nonempty enables keyword-filtered ingestion |
| `SCHEDULER_SOURCES` | `rss` | Scheduled sources; broad ingestion always uses RSS only |
| `BRAVE_SEARCH_API_KEY` | empty | Optional server-side Brave News credential |
| `SEARCH_TIMEOUT_SECONDS` | `10` | Total external discovery timeout |
| `SEARCH_MAX_EXTERNAL_RESULTS` | `20` | Maximum external candidates per search |

Website source example:

```json
[
  {
    "name": "Example News",
    "base_url": "https://news.example.com",
    "sitemap_url": "https://news.example.com/sitemap.xml",
    "content_selector": ".article-body",
    "enabled": true
  }
]
```

A website source must provide at least one of `sitemap_url`,
`search_url_template` (containing `{keyword}`) or `article_urls`. Extraction
prefers JSON-LD and OpenGraph metadata; optional CSS selectors can override the
title, content, date and author fields.

## Article enrichment

RSS ingestion now performs a bounded enrichment pass **after** cleaning,
deduplication and persistence. It processes up to 20 pending RSS articles per
run, including older archive rows. Enrichment failure never discards RSS text
or changes the article's canonical identity/hash. Scheduled and manual RSS
refreshes use the same workflow.

- HTTPX fetches HTML asynchronously, with streaming size limits and explicit
  redirect handling. Every redirect target must pass publisher and robots checks.
- Trafilatura extracts main text in a worker thread; BeautifulSoup finds the
  image URL, preferring `og:image`, then other metadata and article/main images.
- Text is stored in `extracted_text`; `content` and `excerpt` remain the original
  cleaned RSS fallback. Image URLs are stored, **not downloaded or analyzed**.
- A successful extraction is never requested again automatically. Failed,
  skipped, or interrupted pending attempts wait at least 24 hours before becoming
  eligible again. Successful text without an image is also considered complete
  for retry scheduling, rather than fetching the same page repeatedly.
- SQLite claims the attempt before HTTP and saves the outcome afterward. Network
  waits do not hold a database write transaction. Per-host gates and robots caches
  are shared across service instances in one event loop; run one ingestion worker.

### Publisher rules

`ENRICHMENT_ALLOWED_DOMAINS` is an **exact-host allowlist** and defaults to
`tech-wd.com,www.tech-wd.com`, based on its published robots rules allowing
general crawling/search citations. This is not a blanket license to republish
content. Recheck publisher terms for the intended deployment and use.

BBC, DW and Al Jazeera publish explicit restrictions on automated scraping
without permission. France 24 and ArabHardware are not approved in the default
configuration. Only add another host after reviewing its terms and obtaining
any required permission. Redirects cannot silently extend this allowlist.

Robots checks are mandatory for enrichment and fail closed on unavailable
policies. Protego handles wildcard rules, crawl delays and request rates. The
minimum host request interval is 3 seconds. HTTP 429 opens a host cooldown of at
least 10 minutes, or longer when `Retry-After` specifies it; no immediate retry
is attempted. Access-denied pages, declared paywalls, login/challenge pages and
restrictive page/X-Robots directives are skipped. No browser impersonation,
authentication bypass, proxy rotation or TLS-verification disabling is used.

### Additive database fields

| Field | Meaning |
| --- | --- |
| `extracted_text` | Main text extracted from publisher HTML, nullable |
| `main_image_url` | Resolved HTTP(S) image URL, nullable |
| `content_source` | `rss` fallback or `web_scraping` when extracted text is available |
| `scraping_status` | `pending`, `success`, `failed`, or `skipped` |
| `last_scraping_attempt` | UTC time of the latest attempt/policy evaluation, even if no page was fetched |
| `scraping_error` | Machine-readable failure/skip reason, nullable |
| `extracted_text_complete` | Always `false` in this pipeline; extraction does not verify completeness |

Startup applies an idempotent SQLite `ALTER TABLE` migration, preserving IDs,
RSS fields, hashes, and uniqueness constraints. It also creates an enrichment
queue index. The article APIs expose these additive fields. The existing
`content_type=full` value is a legacy feed-body classification, **not proof of
publisher-page completeness**; enrichment never promotes that field to `full`.
The frontend and existing archive search behavior are not redesigned by this
change; extracted text is returned separately and is not added to the search index.

### Configuration and trial

Install the updated backend dependencies, then restart the backend:

```powershell
& .\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

Enrichment settings are documented in `.env.example`: enable/disable flag,
approved hosts, per-run cap, request timeout, minimum host delay, retry window,
minimum extracted-text length, and maximum decoded response size. The default
network budget is 15 seconds per article, including robots, waits and redirects.
Set `ENRICHMENT_ENABLED=false` to run RSS ingestion without enrichment.

Run the reproducible 20-article evaluation from the project root:

```powershell
& .\.venv\Scripts\python.exe backend/scripts/enrichment_trial.py `
  --output reports/my-enrichment-trial.json
```

The script backs up the SQLite archive before migration/testing, selects articles
across all six publishers, respects existing success/retry state, and writes
per-article results without copying article bodies into the report. Use a fresh
output filename so backups are never overwritten. An explicit
`--retry-robots-network-errors` diagnostic option retries only unavailable robots
retrieval after a connection/decoding issue; it does not reset successes, access
restrictions, policy skips, or 429 outcomes.

See [`reports/article-enrichment.md`](reports/article-enrichment.md) for the live
trial results and policy references.

## API

### Search the archive and optional live provider

```powershell
curl.exe -X POST http://127.0.0.1:8000/api/v1/search `
  -H "Content-Type: application/json" `
  -d '{"keywords":["الذكاء الاصطناعي في التعليم"],"sources":["rss"],"match_mode":"topic"}'
```

Add `web_search` to `sources` to include live discovery when configured.
`match_mode` is `topic` (default) or `phrase`; `max_results` defaults to 100
(maximum 200). The response has `articles`, per-source diagnostics, status,
and `archive_refreshing`. Articles include `origin`, `relevance_score`, and
`matched_in`. An empty successful search is distinct from source failure.

`GET /api/v1/search/sources` lists user-facing sources without GDELT or secrets.

### Refresh the RSS archive manually

```powershell
curl.exe -X POST http://127.0.0.1:8000/api/v1/ingestion/rss/refresh
```

This collects all RSS topics. It returns 409 if another ingestion run is already
active. Searches can still run while ingestion is active.

### Run a collection

```powershell
curl.exe -X POST http://127.0.0.1:8000/api/v1/ingestion/collect `
  -H "Content-Type: application/json" `
  -d '{"keywords":["الذكاء الاصطناعي"],"sources":["gdelt","rss"]}'
```

Optional request fields: `start_date`, `end_date` (ISO 8601) and
`max_results`. If `sources` is omitted, `DEFAULT_SOURCES` is used.

The response contains per-source status and counts for retrieved, stored,
duplicate, skipped and failed items. It also includes `fresh_articles`: every
article fetched during this run (new and duplicate) for immediate display. A
second collection request returns `409 Conflict` while another run is active.

### Query articles

```powershell
curl.exe "http://127.0.0.1:8000/api/v1/articles?page=1&page_size=20"
curl.exe "http://127.0.0.1:8000/api/v1/articles?q=الذكاء&source_type=rss&language=ar"
curl.exe "http://127.0.0.1:8000/api/v1/articles/1"
```

Supported filters: `q`, `source`, `source_type`, `language`, `start_date`,
`end_date`, `page`, `page_size`, `sort_by` and `sort_order`.

### Sources

```powershell
curl.exe http://127.0.0.1:8000/api/v1/ingestion/sources
```

Each source reports whether it is enabled, configured and ready.

## Scheduling

APScheduler starts inside the FastAPI lifespan by default.
The job uses `SCHEDULER_KEYWORDS`, `SCHEDULER_SOURCES`,
`SCHEDULER_INTERVAL_MINUTES` and `SCHEDULER_TIMEZONE`. It is configured with
`max_instances=1`, so scheduled runs cannot overlap. Set
`SCHEDULER_RUN_ON_START=true` to trigger a run immediately after startup. With
the default empty `SCHEDULER_KEYWORDS`, ingestion gathers all RSS topics rather
than collecting just predefined subjects. Set `SCHEDULER_ENABLED=false` to use
manual ingestion instead. Run a single ingestion process; scheduler and
collection locks are process-local.

## Tests and linting

```powershell
& .\.venv\Scripts\python.exe -m pytest -q
& .\.venv\Scripts\ruff.exe check backend
```

The test suite uses temporary SQLite databases and mocked HTTP transports; it
does not require network access.

## Operational notes

- GDELT may rate-limit requests (HTTP 429). The client honors `Retry-After` and
  enforces at least 5 seconds between GDELT attempts, including retries. GDELT
  requests share a process-wide gate, use a 7-day default window and fail fast
  for `GDELT_COOLDOWN_SECONDS` after a final 429. The GDELT-specific connection
  timeout can be raised with `GDELT_CONNECT_TIMEOUT_SECONDS` without affecting
  other collectors.
- GDELT records are stored as `content_type=metadata` because the DOC API does
  not provide article bodies.
- RSS feeds commonly provide excerpts rather than full article text. Records are
  stored with `content_type=excerpt` in that case.
- Website collection is opt-in and respects robots.txt. Do not configure sources
  whose terms prohibit automated collection.
- Canonical URL and content hash are unique in the database, so repeated runs
  are idempotent.
- The normalized FTS5 index is created and backfilled automatically at startup;
  insert/update/delete triggers keep it synchronized with the article table.
  Existing articles are preserved. Ranked archive search currently requires
  SQLite with FTS5 support.
