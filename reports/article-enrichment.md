# Article enrichment — implementation and live trial

Final evaluation: **2026-11-26 22:26 UTC**. Primary machine-readable evidence:
[`enrichment-trial-final.json`](enrichment-trial-final.json).

## Results

Twenty existing RSS articles were evaluated across all six configured publishers.
This was a **20-article policy-aware evaluation, not 20 unrestricted scrapes**.

| Metric | All 20 evaluated articles | Pages actually requested |
| --- | --- | --- |
| Text extraction | **3/20 — 15%** | **3/3 — 100%** |
| Image URL extraction | **3/20 — 15%** | **3/3 — 100%** |
| Success / failed / skipped | **3 / 0 / 17** | **3 / 0 / 0** |

Only Tech-WD was allowlisted for this trial, based on its published general
crawling/search-citation rules. A successful URL extraction does not verify image
availability, image ownership, semantic relevance, or article-text completeness.
The three-page fetched subset is too small to establish broad publisher coverage.
No images were downloaded. No blocked article pages were requested.

| Publisher | Count | Article IDs | Outcome / reason |
| --- | --- | --- | --- |
| BBC Arabic | 4 | 252, 218, 192, 25 | Skipped: published prohibition on automated scraping without permission |
| DW Arabic | 4 | 260, 219, 193, 48 | Skipped: prior written permission required |
| France 24 Arabic | 3 | 284, 273, 274 | Skipped: publisher policy not approved; terms retrieval returned HTTP 403 during review |
| Al Jazeera Arabic | 3 | 276, 277, 278 | Skipped: prior written permission required |
| Tech-WD | 3 | 283, 271, 272 | Text and OpenGraph image URL extracted successfully |
| ArabHardware | 3 | 208, 209, 179 | Skipped: publisher policy not approved; permission for this use was not established |

The final JSON includes each article's original URL, exact status/reason, image
URL, extracted character count, and HTTP request list.

### Successfully extracted pages

| Article ID | Cleaned text characters | Main image URL |
| --- | --- | --- |
| 283 | 3,309 | `https://www.tech-wd.com/wd/wp-content/uploads/2026/11/huang-return.webp` |
| 271 | 864 | `https://www.tech-wd.com/wd/wp-content/uploads/2026/11/Fakher-Credit-Card.webp` |
| 272 | 1,177 | `https://www.tech-wd.com/wd/wp-content/uploads/2026/11/difc.webp` |

All three have `scraping_status=success`, `content_source=web_scraping`, and
`extracted_text_complete=false`. Original RSS `content`, `excerpt`, `content_type`,
and `content_hash` remain separate and unchanged.

### Trial issue discovered and corrected

The initial evaluation stopped at Tech-WD's robots retrieval: a response wrapper
retained `Content-Encoding` after HTTPX had already decompressed the streamed
bytes. Reconstructing the response attempted a second decompression.

The fix removes stale compression/length headers after streaming decoded bytes.
A gzip robots/article regression test now covers it. The initial reports
(`enrichment-trial.json` and `enrichment-trial-recheck.json`) are retained as
diagnostic evidence. The final run explicitly retried only those robots-network
errors; the other 17 policy skips were reused. No article had been fetched before
the fix, and only three article-page requests were made in the final run.

## Publisher policy references

Reviewed during implementation:

- BBC: <https://www.bbc.com/robots.txt> — comments explicitly prohibit scraping,
  crawling and systematic extraction without permission; links to BBC terms.
- DW: <https://www.dw.com/robots.txt> — comments require prior written permission
  for automated scraping, regardless of general path rules.
- Al Jazeera: <https://www.aljazeera.net/robots.txt> — explicit automated-scraping
  restrictions and <https://www.aljazeera.com/terms-and-conditions/>.
- Tech-WD: <https://www.tech-wd.com/robots.txt> — allows general crawling, excludes
  admin/API/search paths, and distinguishes search citations from AI training.
- France 24: <https://www.france24.com/robots.txt>; terms review at
  <https://www.france24.com/en/terms-and-conditions> returned HTTP 403. It was not
  treated as permission to extract/reuse publisher content.
- ArabHardware: <https://www.arabhardware.net/robots.txt> — path rules alone do
  not establish permission for this application's use, so the host was not enabled.

These references are not permanent permissions. The exact-host allowlist should
be reviewed for the deployment's intended use; site directives are checked again
by the enrichment service. Robots rules are not a blanket republication license.

## Database changes

The additive SQLite migration adds seven fields:

| Column | Type / default |
| --- | --- |
| `extracted_text` | Nullable `TEXT` |
| `main_image_url` | Nullable `TEXT` |
| `content_source` | `rss` or `web_scraping`, default `rss` |
| `scraping_status` | `pending`, `success`, `failed`, `skipped`; default `pending` |
| `last_scraping_attempt` | Nullable UTC `DATETIME` |
| `scraping_error` | Nullable `TEXT` |
| `extracted_text_complete` | Boolean, default false; never asserted true by this extractor |

It adds `ix_articles_enrichment_queue` and keeps the existing URL/hash uniqueness
constraints. Legacy website rows are identified as web-scraped content. The
migration is idempotent and runs at startup before normal repository access.
Existing FTS behavior is preserved; extracted text is not added to its index.

The live archive contained **284 rows before and after** the trial. A fingerprint
of the sample's original RSS bodies, excerpts and content hashes was unchanged.
SQLite backups were created before each run, including
`enrichment-trial.backup.sqlite3` (pre-migration) and
`enrichment-trial-final.backup.sqlite3` (before the corrected run). Backups are
local ignored files; the JSON reports contain no copied article bodies.

## Implementation and verification

- HTTPX asynchronous, size-bounded HTML fetching; Trafilatura main-text extraction;
  BeautifulSoup OpenGraph-first image discovery; Protego robots parsing.
- Exact-host policy gate, mandatory fail-closed robots, crawl-delay/request-rate
  support, shared host throttling, redirect rechecks, and 429 cooldowns.
- Access restrictions, declared paywalls, challenge/login pages, page directives,
  timeout/network errors, unsupported content, and extraction failures retain RSS.
- Successful articles are not fetched again. Other attempts have a 24-hour retry
  window. SQLite claims prevent two workers from claiming the same article at once.
- Original feed body/excerpt/hash stay unchanged; extraction is stored separately.
- **123 backend tests passed**, including existing ingestion/search tests and 25
  enrichment cases. Tests cover the legacy migration, RSS fallback/dedup behavior,
  repeated collection without repeated scraping, retries, gzip responses, robots,
  redirects, rate limits, timeouts, paywalls, image fallbacks, and additive API fields.

## Added and modified files

Added:

- `backend/app/services/article_enrichment.py`
- `backend/app/database/migrations.py`
- `backend/app/schemas/enrichment.py`
- `backend/scripts/enrichment_trial.py`
- `backend/tests/test_article_enrichment.py`
- `reports/article-enrichment.md`
- `reports/enrichment-trial.json`
- `reports/enrichment-trial-recheck.json`
- `reports/enrichment-trial-final.json`

Modified:

- `backend/app/config.py`
- `backend/app/database/models.py`
- `backend/app/database/connection.py`
- `backend/app/database/repository.py`
- `backend/app/schemas/article.py`
- `backend/app/schemas/collection.py`
- `backend/app/services/collection_service.py`
- `backend/requirements.txt`
- `backend/tests/conftest.py`
- `.env.example`
- `README.md`

The frontend was not redesigned. No NLP or image analysis was added, and the
existing search architecture was not extended.
