# PulseMe — Arabic News Search

PulseMe combines live Arabic news search, optional local Qwen query expansion,
background RSS ingestion, and a bilingual Next.js interface. Its FastAPI
backend cleans and deduplicates articles and persists collected RSS/website
content in SQLite.

Search uses normalized SQLite FTS5 and transparent lexical relevance scoring.
Optional local CAMeLBERT models provide Arabic sentiment and named entities;
these predictions do not change article ranking or imply comprehensive coverage.

## Search filters and language switching

- **Last 7 days / آخر 7 أيام** is optional and off by default. Select it in the
  search form, then run the search. The backend uses a rolling seven-day UTC
  publication window, excludes future/unknown dates, and filters the archive
  before its retrieval limit. A publisher date is used only when the original
  RSS publication date is absent. Broader archive fallback uses the same window.
- Live SearXNG discovery requests `time_range=week` when enabled. Discovery cache
  keys separate filtered/unfiltered requests, and cached dates are checked against
  the current window before enrichment and again afterward. Estimated dates retain
  their labels; the filter is based on available evidence, not a precision claim.
  With the checkbox off, existing archive and configured live-range behaviour is
  preserved. The API request/response field is `last_week` (default `false`).
- Expand **Publishers / الناشرون** in the results controls to select multiple
  publishers. Counts describe all loaded results, selection is OR between
  publishers and combines with the existing source/language/text filters. Chips
  remove individual selections; **Clear filters** resets the local result filters.
  The displayed count shows filtered versus loaded articles. This does not submit
  another search or run any model. The date checkbox is a separate search option.
- Existing validation errors, search warnings, and analysis notices now follow
  Arabic/English changes immediately. Results and publisher selections are kept;
  article text and publisher names retain their original language. The hero badge
  is translated as **RSS Archive · Live News**, replacing the retired GDELT label.

Verification: 32 focused backend tests passed, including date bounds, missing
dates, publisher-date precedence, archive fallback, cache isolation/revalidation,
and the SearXNG week parameter. Lint and the production build/TypeScript passed.
The isolated browser fixture check covers publisher controls, request binding,
warning/error/outcome language switching, and the hero badge without model loads:
[`reports/search-filters-ui.json`](reports/search-filters-ui.json).

## On-demand Computer Vision

### Desktop article workspace (approved redesign)

Click **View analysis / عرض التحليل** on a search result to open the focused
article workspace. The article/image and dedicated image-insights panel follow the
approved two-card reference. Arabic/English mirrors the layout and translates the
interface and grounded explanations; original article content is preserved.
**Back to results** retains search/filter/scroll state. Opening the workspace,
changing language/tabs or expanding **Technical details** does not run a model.
Use its explicit image-analysis button to compute or retrieve results.

Scene/theme cues are connected to actual headline/excerpt topics, without claiming
unseen objects, occupations or numbers of people. Detected faces are not people
counts. All technical metrics come from recorded outputs; missing legacy fields
are shown as unrecorded. Technical details start closed and contain model/runtime,
raw scores/rankings, thresholds, suitability, detector settings, dimensions/source,
preprocessing and separate inference/cache request timings.

The candidate prompts/preprocessing/detector policy were frozen before the new
holdout. The user supplied 15 annotations and explicitly approved an **unbalanced
11-image evaluation** after four ambiguity exclusions (3 Positive / 6 Neutral /
2 Negative). No labels were changed to meet the original 5/5/5 target. The frozen
FP32 policy returned two correct Neutral decisions and nine abstentions: **18.2%
overall correct decisions / coverage**, macro-F1 **0.1667**. This is a preliminary
quality limitation, not an accuracy/generalization claim.

The original CSV was busy, so approved formatting corrections are in
`reports/workspace-evaluation/labels-corrected.csv`, with the submitted original
preserved. Results and comparison with the previous seven-image evaluation:
[`reports/workspace-evaluation/results.md`](reports/workspace-evaluation/results.md).

```powershell
& .\.venv\Scripts\python.exe backend\scripts\evaluate_workspace_holdout.py --budget 45
```

The command above retains the original strict balanced protocol. To reproduce the
user-approved unbalanced evaluation using saved predictions (no repeated inference):

```powershell
& .\.venv\Scripts\python.exe backend\scripts\evaluate_workspace_holdout.py --allow-unbalanced --labels-file labels-corrected.csv --budget 45
```

Both modes refuse changed frozen code, invalid/missing labels or duplicate IDs,
then checkpoint single-image FP32 predictions; only explicit unbalanced mode
excludes ambiguous cases and relaxes class quotas. Optional blank theme/face fields
are unassessed; use `none` to annotate an absence of themes. This new set does not
overwrite the old ten-image evaluation. Desktop is the priority; mobile/tablet
optimization is not claimed for this stage.

UI/quality details and screenshots: [`reports/article-workspace.md`](reports/article-workspace.md).

PulseMe now captures RSS images and available SearXNG thumbnails, validates image
bytes, and offers **Analyze image / تحليل الصورة** in the article workspace. CLIP ViT-B/32
provides preliminary visual-tone/theme similarity scores; OpenCV Haar counts
detected frontal faces. This is not facial-expression recognition or a measurement
of people's actual emotions. Models are CPU-only, lazy-loaded in disposable
workers, and share the existing heavy-work slot with NLP/Qwen/search.

**This laptop is already set up.** Start the backend/frontend normally, run a
search, then click **Analyze image** on one image-bearing article. Do not rebuild
prompt embeddings or rerun quantization for ordinary use. Text analysis remains
independent and works when an image is missing or CV is deferred.

The multimodal insights card shows unique-image visual sentiment, themes, face
counts, publisher coverage and categorical text/image comparison. Counts distinguish
available URLs, decoded images, completed analyses and uncertain interpretations.
Raw CLIP similarity scores are not calibrated probabilities and are not averaged
with NLP probabilities. Logo/placeholder detection and thresholds are preliminary.

### Setup on another machine / after a clean checkout

From the project root:

```powershell
& .\.venv\Scripts\python.exe -m pip install -r backend\requirements-vision.txt
# Resumable, pinned/checksummed downloads; repeat only while incomplete.
& .\.venv\Scripts\python.exe backend\scripts\download_vision_models.py --budget 40
& .\.venv\Scripts\python.exe backend\scripts\build_vision_prompts.py
```

Setup does not run automatically at API startup. Runtime models never download
implicitly. Default precision is **FP32**; the faster/lower-RAM INT8 candidate is
opt-in pending manual quality review. If required, generate the CPU-compatible
INT8 graph offline (the supplied fully quantized graph has an unsupported CPU
convolution operation on the tested runtime):

```powershell
& .\.venv\Scripts\python.exe -m pip install -r backend\requirements-vision-setup.txt
& .\.venv\Scripts\python.exe backend\scripts\quantize_vision.py
# Optional .env setting after reviewing quality: VISION_PRECISION=int8
```

Generation is a setup operation, not an application startup command. It needs
more free RAM than inference. Windows workers handle this laptop's old bundled
Anaconda VC runtime by preloading its existing current System32 runtime locally;
no global PATH or system files are replaced.

### Image acquisition, validation and API

- Normal RSS ingestion retains media images/enclosures/thumbnails, and canonical
  duplicates can gain missing image metadata without replacing article text/hash
  or existing images. `refresh_rss_images.py` performs a bounded existing-archive
  metadata refresh from current feeds only. It is not a page crawl/backfill.
- The existing publisher allowlist/robots/access restrictions remain in force.
  Failed text extraction does not erase feed/search image metadata.
- Image requests require server-issued `visual.image_key` references. Downloads
  check and pin public IPs, revalidate redirects, and cap bytes/pixels. Worker
  decoding verifies formats and orientation; invalid, low-resolution, low-detail
  and suspected unsuitable cases are distinguished. Raw production images are
  not retained. Model results are cached by image content hash and processing
  versions; duplicates reuse results rather than loading another model.
- `GET /api/v1/vision/status` reports readiness and parent/worker state.
- `POST /api/v1/vision/validate` and `/api/v1/vision/analyze` accept
  `{ "image_key": "<issued 64-character key>" }`.

The default admission threshold is **768 + 512 = 1,280 MiB available RAM**. A real
archived-image browser/API test passed, including a zero-worker repeat cache hit.
A live search returned 9 thumbnail candidates from 10 articles, but the subsequent
CV attempt was **memory-deferred after WSL**. This combined flow is not claimed to
pass under the current desktop workload. Free memory and retry an existing image
card; do not assume installed 8 GB means 8 GB available. Temporary test servers
were stopped after verification.

### Preliminary ten-image evaluation

Open `reports/cv-evaluation/index.html`, inspect the images, and fill
`reports/cv-evaluation/labels.csv`. Do not copy model predictions into human labels.
Use `none` for an annotated absence of themes; leave a theme/face field blank only
when not labelling that task. Blank optional fields are excluded from its metrics.
Only these ten reproducible evaluation originals (1.36 MB) are retained; ordinary
production images remain memory-only. Predictions for FP32/INT8 are saved separately.

```powershell
& .\.venv\Scripts\python.exe backend\scripts\evaluate_cv.py
```

The script reports missing labels instead of inventing accuracy. Once annotated,
it computes preliminary sentiment/abstention, theme and optional face-count metrics.
Ten images are not a generalization or calibration study. FP32/INT8 raw top-label
agreement was 8/10; processed interpretations agreed 10/10, including uncertain
cases. That agreement is not measured correctness.

Measured worker peaks: **474 MiB FP32 / 234 MiB INT8**; mean worker times
**1.98s / 1.58s**, respectively (ten samples, warm OS file cache between processes).
Runtime, test results, compatibility fixes and limitations:
[`reports/computer-vision.md`](reports/computer-vision.md).

## Arabic NLP: local sentiment and named entities

### Final processing and analytics refinement

The API now adds versioned `entity_groups` on every saved/cache read while keeping
raw `entities` intact. New inference also preserves a word-aggregated view. Safe
touching subword fragments are repaired; incomplete/invalid predictions are hidden
without a cache purge or full-archive reanalysis. Article badges show one group
with a mention count; analytics distinguish mentions from unique articles.

The dashboard uses lightweight SVG donut/line charts, accurate task coverage and
explicit pending/partial/skipped/failed states. Text scope and probability-versus-
accuracy wording are visible. Arabic key-term handling preserves combining marks
and expression boundaries. Sticky navigation now participates in document flow
and measures its height to keep anchors clear.

Details, before/after examples, evidence and limitations:
[`reports/nlp-refinement.md`](reports/nlp-refinement.md).

**Strict Low-RAM Mode is now the default.** FastAPI no longer retains PyTorch
models. Sentiment and NER run sequentially in temporary single-model processes,
which exit after the requested batch. Qwen uses the same heavy-work slot and
`keep_alive=0`. Existing FP32 predictions and cache identities are preserved.
See [Strict Low-RAM resource management](#strict-low-ram-resource-management)
for the current lifecycle and measured limitations. The benchmark/backfill
numbers below describe the original resident-model implementation.

Both CAMeL-Lab models are public Apache-2.0 downloads, run on CPU, and require no
account, card, inference subscription, or paid API. PyTorch CPU and Transformers
are optional dependencies: search and existing saved analysis remain usable if
model setup is unavailable. Computer Vision is a separate optional on-demand pipeline above.

### Setup (Windows PowerShell, project root)

```powershell
& .\.venv\Scripts\python.exe -m pip install torch==2.8.0 --index-url https://download.pytorch.org/whl/cpu
& .\.venv\Scripts\python.exe -m pip install -r backend\requirements-nlp.txt
& .\.venv\Scripts\python.exe backend\scripts\download_models.py
& .\.venv\Scripts\python.exe backend\scripts\download_models.py --check
```

Downloads are pinned to specific model revisions, resumable, and checked against
published SHA-256 hashes. The `--check` command verifies locally without network
requests. About 873 MB of weight files are stored under ignored `backend/.models`.
Normal application startup uses `local_files_only=True` and never downloads models.
If a large PyTorch wheel repeatedly times out, `backend/scripts/download_torch.py`
resumes the CPU wheel in the approved temporary directory, checks its published
hash, and installs it. Normal pip installation works on other Python/platform versions;
the fallback wheel downloader specifically targets this project's Windows Python 3.11.

Restart the backend after setup. In strict mode no weights are warmed at startup.
A background task checks archive work every ten minutes, processing
up to 30 articles within a soft 60-second budget. Its
configuration is independent of RSS scheduling. The status is exposed through
`GET /api/v1/analysis/status`. Set `ANALYSIS_ENABLED=false` for search-only operation.

### Archive backfill and on-demand live analysis

```powershell
# Backend stopped: CLI owns the models and resumes completed work safely.
& .\.venv\Scripts\python.exe backend\scripts\analyze_backfill.py --limit 10000 --budget 600

# Backend running: use its existing models instead of loading another copy.
& .\.venv\Scripts\python.exe backend\scripts\analyze_backfill.py --api http://127.0.0.1:8000 --limit 10000 --budget 120
```

The API form starts a bounded task; poll `/api/v1/analysis/status` for progress and
invoke it again if a backlog remains. A process-held file lease prevents CLI/API
workers from running competing heavy workloads. Run one Uvicorn worker. Completed
archive predictions do not expire; changed input or model settings invalidate them.
Failures retry after six hours, preserve previous rows, and are isolated per task.
Unknown language articles with Arabic text may be analyzed; non-Arabic or fewer
than 80 characters are explicitly skipped.

The **Analyze top 10 live results** button submits the ten highest-relevance live
results to `POST /api/v1/analysis/live`. Analysis is opt-in and does not fetch
additional publisher pages. Live predictions are cached only; no article rows are
created. Identical analyzed text plus model revisions, preprocessing version,
quantization mode, and token limit reuse a **72-hour** cache. Expired entries are
removed on analysis requests. Cache hits work without loading models, and an
explicit uncached request may retry a previously deferred model warmup.

Article/search API responses include a nested `analysis` object. `article_sentiment`
and `article_entities` store queryable archive results; `article_analysis` stores
the exact input snapshot and task outcomes (including successful NER with zero
mentions); `analysis_cache` stores short-lived shared text-level predictions.
Migrations are additive and retain existing article data.

### Hardware measurements and scope

Measured on this 8 GB Windows/i7-1065G7 machine: at 256 tokens and batch size two,
FP32 processed 20 real articles at **5.04 articles/sec**; INT8 reached **13.21/sec**.
Their process peaks, including loading and a batch-four long-text stress probe,
were **1,221 MiB** and **1,341 MiB** respectively. INT8 missed a person in one
smoke test. Therefore FP32, two threads, batch two, and 256 NER tokens are the
default; `ANALYSIS_QUANTIZE=true` remains an opt-in alternative.

These are historical process measurements, not total machine use. The resident
implementation deferred loading below 1,536 MiB and checked memory between batches.
Strict mode instead uses the admission budgets and disposable-worker watchdogs
described below. With WSL, browser, Ollama, and this harness running,
simultaneous model loading hit the guard; the fresh-search trial captured results
first, then ran inference after releasing WSL. The UI reports memory pressure;
close unnecessary apps and retry instead of assuming all services fit concurrently.

Sentiment sees the title and first **up to 200 tokens**; NER sees up to the
configured token limit (default 256), drawn from at most 4,000 characters. Extracted
lead text is preferred over stored content, snippets, then title. These are lead/
snippet predictions, not certified whole-article interpretations. Entity offsets
refer to the stored input snapshot. `PER`, `ORG`, `LOC`, and `MISC` are surface-form
labels; there is no entity linking or entity-targeted sentiment.

Confidence is raw softmax model probability, not calibrated accuracy. Sentiment
was trained on Arabic social-text datasets; news-domain accuracy has not been
established with a human-labeled evaluation corpus. Raw NER confidence averages
token probabilities within each BIO span; the new word view averages BIO
distributions per tokenizer word before span decoding. Dashboard counts show actual
task coverage, both entity mentions and unique articles, and sentiment timelines
exclude estimated dates unless opted in. They describe the returned result set,
not the whole archive or population opinion.

Actual archive, API/cache and browser results: [`reports/arabic-nlp.md`](reports/arabic-nlp.md).

## Strict Low-RAM resource management

### Optional tighter admission profile

The active defaults remain unchanged. For a deliberate lower-headroom trial,
replace these values in the root `.env` (avoid duplicate entries), then restart
the backend:

```dotenv
RESOURCE_RESERVE_MB=256
RESOURCE_SEARCH_PEAK_MB=640
QUERY_EXPANSION_ENABLED=false
```

These settings reduce cold-search admission from **1,664 MiB** to **896 MiB**
available RAM and skip Qwen expansion. They are provisional admission allowances,
**not a validated 640 MiB cold WSL/SearXNG peak**. They permit a tighter attempt;
they do not make the service consume less memory or guarantee a successful search.
Swapping/slowdowns may increase. No cold-service measurement was forced while
the machine was below the normal admission threshold.

To return to the defaults, restore `RESOURCE_RESERVE_MB=512`,
`RESOURCE_SEARCH_PEAK_MB=1152`, and `QUERY_EXPANSION_ENABLED=true`, then restart.
The commented example is in `.env.example`; it is not automatically enabled.
The last admission check's `available_mb` and `required_mb` appear under
`resources.memory_admission` in `/api/v1/analysis/status` and in denial logs.
These are last-check snapshots, not continuously refreshed memory readings.

### Archive fallback and search notices

Topic-mode archive search first requires all meaningful topic terms. If that
query has no matches, it retries the original topic's terms as alternatives and
ranks related archive articles by relevance. API responses identify this using
`archive_broadened`; the UI labels those results as partial-topic matches. Exact
phrase mode and live-result matching remain unchanged. A memory-blocked live
search with no results has its own empty-state explanation in Arabic and English,
including when only live search was selected.

The default `RESOURCE_STRICT_MODE=true` keeps the API lightweight. No weights or
PyTorch runtime are imported into FastAPI. A cache miss starts one offline
sentiment worker, waits for exit, then starts one NER worker. Each worker uses
the existing FP32 model, exact input, and token limits; two-item Torch micro-batches
are unchanged. Task-level 72-hour caches preserve a completed stage if the next
stage is deferred. Complete result caches and stored archive analysis remain
usable without a worker. No completed archive analysis is repeated for this change.

One priority-aware coordinator and cross-process file lease serialize Qwen,
NLP workers and managed SearXNG sessions. Cached reads bypass this slot. Archive
work uses short logical slices (up to ten items, two-item inference micro-batches),
yields between stages to waiting interactive work, and starts on the first
scheduled tick rather than competing with startup RSS collection. Successful
stages commit before the next stage. Memory deferrals retry later without the
six-hour inference-error backoff; existing article status rows are the durable
archive queue. The time budget is soft at stage boundaries, not a guarantee that
a cold worker completes within 60 seconds.

On this machine a disposable sentiment worker measured **709 MiB peak resident**
memory, while its parent stayed about **61 MiB** and had no imported `torch` module.
That worker exited successfully; reference FP32 labels, entity spans, and confidence
values matched (probability tolerance 0.0001). The already-completed NER stage was
reused from its task cache rather than repeated. The later refinement's real
single-model NER check measured **710 MiB peak RSS** with its worker exiting cleanly
(`reports/nlp-refinement-smoke.json`). Resource budgets are conservative admission
settings, not guarantees or newly measured peaks for all services.

Default admission budgets reserve 512 MiB of system headroom in addition to
768 MiB for a new NLP/Qwen task or 1,152 MiB for cold WSL/SearXNG startup. An already
running external search service has a smaller incremental allowance. If memory
is insufficient, work fails fast with `memory_pressure`: no model is loaded and
alternative queries do not repeat the denied workload. Busy slots may queue for
up to 30 seconds. Worker lifetime is bounded to 90 seconds per stage; the browser
allows up to five minutes for cold/queued analysis. Worker watchdogs monitor
available memory and the private-memory cap; cancellation/timeouts terminate and
wait for the owned process tree before releasing the AI slot.

In strict managed mode, **do not run the manual SearXNG keeper for normal use**.
A configured sleeping source remains selectable. PulseMe starts its Ubuntu service
on a cache miss and stops the service/keeper it owns at the end of the search
session. It never terminates a WSL distro or unrelated user session. WSL kernel
memory may remain until Windows reclaims it; strict mode cannot promise immediate
VM memory release. Existing externally started services are left running.

If Ollama is stopped, PulseMe can start the installed local daemon. It limits its
owned daemon to one loaded model/parallel request, requests two CPU threads, and
unloads Qwen after expansion. An owned daemon is then stopped; an external daemon
is not terminated. An unconfirmed unload blocks competing inference until release
is confirmed. No account, cloud inference, additional download, or paid service
is involved in these lifecycle operations.

The single real browser run of strict mode reached its memory-admission guard:
minimum available RAM **682 MiB**, archive search and RSS ingestion worked, but
Qwen/SearXNG were not admitted and live NLP was not attempted. The full concurrent
flow is **not verified as passing** on the current host workload. Its earlier
50-second generic timeout exposed an error-reporting issue; that has been changed
to fail-fast, explicit resource reasons and covered by focused tests. The real
flow was not repeated after that correction.

Keep production `next start` and one Uvicorn worker for normal use; development
compilation/builds should not run alongside inference. Global WSL caps/reclamation
and unrelated desktop applications were not changed. Closing unnecessary apps
may be required even though the laptop has 8 GB installed RAM.

Future model adapters can register a measured peak with the same coordinator and
use the shared slot/disposable-worker lifecycle. No Computer Vision model, runtime,
analysis table, or pipeline has been implemented.

Evidence: [`reports/strict-resource-check.json`](reports/strict-resource-check.json),
[`reports/strict-e2e-browser.json`](reports/strict-e2e-browser.json),
[`reports/strict-e2e-memory.json`](reports/strict-e2e-memory.json),
and [`reports/strict-low-ram.md`](reports/strict-low-ram.md).

## How search works

**The free local pipeline is connected:** SearXNG under Ubuntu/WSL2 supplies live
news results, alongside the RSS archive. Qwen runs locally through Ollama; see
[`ops/searxng/README.md`](ops/searxng/README.md) for controls, test evidence,
and the limitations found during testing.

Connected-pipeline live results and verification are documented in
[`reports/local-pipeline.md`](reports/local-pipeline.md).

1. On startup and every 15 minutes, the scheduler collects **all topics** from
   enabled RSS feeds into the archive. Searches do not wait for a feed refresh.
2. `POST /api/v1/search` preserves the user's original topic. In topic mode,
   Qwen may add up to two validated, closely related search phrases. Exact-phrase
   mode never expands. A slow/offline model falls back to the original query.
3. SearXNG searches the internet for news, and SQLite FTS5 searches the saved RSS
   articles. The original query comes first; live searches are capped at three
   queries total. An external outage leaves archive results usable.
4. Results are deduplicated by canonical URL, content hash, and identical long
   normalized headlines. Phrase/title matches receive more weight than excerpt
   or body matches; recency and a small publisher repetition penalty refine the
   order. Similar but differently worded stories are not semantically clustered.
5. The existing policy-aware scraper enriches permitted results, reusing stored
   RSS extractions and a separate canonical-URL cache. Restricted pages keep
   their search/feed snippets and original links.
6. Final ranking uses the **original topic**, not the generated phrases. An
   expanded-only match receives a smaller bonus and must retain the original
   topic's lexical anchors. This is a conservative lexical check, not semantic
   understanding or a guarantee that Qwen will generate useful synonyms.
7. Each result identifies its publication date and whether it came from the
   archive or live discovery. Unknown publication dates stay unknown.

Topic mode requires all meaningful terms of a keyword entry, in any order.
Exact-phrase mode requires the normalized phrase. Additional keyword chips are
explicit OR alternatives. Arabic letter variants and diacritics are normalized;
Latin terms such as `AI` match whole tokens. Query expansion is optional and
visible in the UI; it does not silently replace the original topic. Simple
Arabic word-prefix anchors guard against drift; there is no full Arabic stemmer.

GDELT is disabled by default and absent from the user-facing source picker.

### Publication dates and timeline coverage

Dates carry provenance: `rss`, `publisher`, `search`, `search_relative`, or
`unknown`. API results include `date_is_estimated`, `date_precision`, the
original date label, its observation time, and a separate `modified_at` value.

Search time labels such as “منذ 9 ساعة” are interpreted relative to the time the
result was fetched and explicitly marked **Approx.** They are not recalculated
as if freshly observed when a cached result is reused. Missing or incomplete
dates remain unknown; discovery time, HTTP modification headers, dates embedded
in URLs, and dates mentioned in article bodies are not substituted for publication.

Known RSS dates can be reused for an identical canonical URL. Permitted publisher
pages can contribute structured `datePublished`, publication meta tags, or an
explicit article publication `<time>` element. `dateModified` stays separate.
RSS dates are not overwritten; separately stored publisher dates are used when
the original date is absent. Existing successful extractions are not automatically
scraped again solely to backfill dates.

Newest/oldest sorting uses available dates, including clearly marked estimates,
and puts unknown dates last. Timeline charts exclude estimated dates by default;
users can opt in. Date-coverage counts show reported, estimated, and undated
articles so the chart's limitations remain visible. Dates are displayed and
grouped in UTC with a Gregorian calendar, consistently across server and browser.

The date/cache migration is additive. It preserves the original RSS publication
field and adds publisher evidence plus cached date provenance. Discovery cache
keys are versioned so older dateless responses are refreshed normally.

See [`reports/date-and-hydration.md`](reports/date-and-hydration.md) for live
recovery results and browser verification.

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

Development output uses `.next-dev`; production builds use `.next`, preventing
build checks from replacing a running dev server's client artifacts. If an old
browser tab reports a hydration mismatch after a frontend update, restart
`npm run dev` and perform a hard refresh (`Ctrl+Shift+R`) to load matching HTML
and client modules. Arabic and restored English locale rendering are checked
without disabling SSR or suppressing component hydration warnings.

Use `http://localhost:3000/?debug=1` to reveal the developer-only diagnostics
panel. It is hidden during normal use and includes per-source counts plus the
visible articles' relevance score and matched field.

The results view sorts by relevance by default. Users can switch to newest or
oldest, choose topic or exact-phrase matching, and explicitly add related keyword
suggestions (including `AI`). The website and live-search cards show “requires
setup” until configured. The first feed refresh may take a little time; the UI
reports when the archive is still being refreshed.

### Start the free local pipeline

From `C:\Users\HP\Desktop\Opinify\Pulsme`, run this in its own PowerShell terminal:

```powershell
.\ops\searxng\start.ps1
```

**Leave that terminal open.** WSL can shut down when there is no foreground user
session even while systemd services are enabled. This helper waits for SearXNG
to become ready and keeps the session alive; Ctrl+C releases it. Opening Ubuntu
and leaving its terminal open also works.

Keep Ollama running with `qwen2.5:0.5b` installed, then start/restart FastAPI and
the frontend normally. The source picker checks local search readiness, selects
available sources by default, and offers a refresh button if Ubuntu was started
after the page loaded. No paid API key is required.

Search expansion, queries used, discovery-cache hits, and enrichment outcomes
are visible at `?debug=1`. The UI also shows the related queries actually searched.

### Optional legacy Brave provider

Create a server-side `.env` using `.env.example`, then set:

```dotenv
SEARCH_PROVIDER=brave
BRAVE_SEARCH_API_KEY=your_key_here
SEARCH_TIMEOUT_SECONDS=10
SEARCH_MAX_EXTERNAL_RESULTS=20
```

Use a Brave subscription that supports its News Search endpoint:
`https://api.search.brave.com/res/v1/news/search`. Restart the backend after
changing settings. Never put this key in `NEXT_PUBLIC_*` or frontend files.

In Brave mode, without a key the archive still works and live search requires setup.
The adapter is tested with mocked responses, but **live Arabic coverage has not
been verified with an account key**. Evaluate it against representative Arabic
queries before treating it as a dependable production source. Provider calls
are bounded by the total discovery timeout, with no automatic retry.

Live results and extraction outcomes use two separate SQLite caches created
automatically at startup: `discovery_cache` (five-minute default lifetime) and
`web_enrichment_cache` (successful extraction reused; failed/skipped attempts
deferred for the configured retry window). They do not become collected RSS
records or change existing article bodies, hashes, or provenance. The RSS archive
continues to grow independently. Publisher images are only fetched by the browser
when displayed; the backend stores image URLs and performs no image analysis.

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
| `SEARCH_PROVIDER` | `searxng` | Free local discovery; optional explicit legacy `brave` mode |
| `SEARXNG_BASE_URL` | `http://localhost:8888` | Local news-search endpoint |
| `SEARXNG_TIME_RANGE` | `month` | Requested provider date window; missing dates remain unknown |
| `SEARCH_MAX_QUERIES` | `3` | Original query first, then manual alternatives and model phrases |
| `SEARCH_CACHE_SECONDS` | `300` | Provider-result cache lifetime |
| `QUERY_EXPANSION_ENABLED` | `true` | Enable optional local model suggestions |
| `OLLAMA_MODEL` | `qwen2.5:0.5b` | Existing local model, never downloaded automatically |
| `QUERY_EXPANSION_TIMEOUT_SECONDS` | `20` | Model/queue timeout; original-query fallback |
| `QUERY_EXPANSION_MAX_QUERIES` | `2` | Maximum accepted model suggestions |
| `SEARCH_ENRICHMENT_MAX_PAGES` | `2` | Maximum approved pages requested per user search |
| `SEARCH_ENRICHMENT_TIMEOUT_SECONDS` | `10` | Total publisher-fetch budget per search |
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
Extracted text stays separate in storage and is not added to the RSS FTS index.
Search responses prefer available extracted text for reading/ranking and classify
it as an unverified extract, never verified full content. The UI can display a
main image URL when available. No NLP or image-analysis model is involved.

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
`topic` optionally identifies the original topic separately from editable keyword
alternatives. `expand_query` defaults to true; set it false to skip Qwen.
`match_mode` is `topic` (default) or `phrase`; `max_results` defaults to 100
(maximum 200). The response has `articles`, per-source diagnostics, status,
and `archive_refreshing`. Articles include `origin`, `relevance_score`, and
`matched_in`. An empty successful search is distinct from source failure.
The response also reports `original_topic`, `queries_used`, `expansion`,
`discovery_cache_hit`, and `enrichment_counts` for transparent diagnostics.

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
