# Strict Low-RAM implementation

## Implemented lifecycle

- FastAPI keeps configuration, caches, persistence and orchestration; no PyTorch
  imports or resident NLP weights in strict mode.
- Disposable single-model sentiment/NER processes, sequential task stages and
  two-item Torch micro-batches. Workers exit after each logical batch.
- FP32 model revisions, preprocessing, token limits and full-cache fingerprints
  are unchanged. No archive re-analysis or destructive migration was needed.
- Independent 72-hour task caches retain a completed stage across deferral/failure.
- A priority-aware resource slot and file lease coordinate Qwen, NLP and managed
  SearXNG across API/CLI processes. Cached results bypass the slot.
- No eager model warmup. Archive scheduling starts at its normal interval;
  background stages yield to interactive work and resource deferrals do not get
  the six-hour inference-error backoff.
- Qwen requests `keep_alive=0`, bounded CPU threads and an explicitly confirmed
  release. Only a daemon started by PulseMe is stopped.
- Managed local SearXNG wakes on search and releases its owned service/keeper
  afterward. Existing external services and WSL sessions are not terminated.
- Cancellation, timeout and parent failure release disposable model processes;
  worker watchdogs stop on reserve/private-memory pressure.
- Unregistered future workload profiles are denied until a budget is supplied.
  No Computer Vision pipeline was added.

## Actual focused lifecycle check

Evidence: `strict-resource-check.json`.

An initial sentiment stage failed under its 45-second cold-worker deadline; NER
completed. Error diagnostics were improved and the bound increased to 90 seconds.
Only the incomplete sentiment stage was retried; successful NER output was cached.

- Parent resident memory before/after: **60.1 / 61.1 MiB**.
- Available system RAM before: **1,301.6 MiB**.
- Sentiment worker load: **16.32 seconds**; total work **16.66 seconds**.
- Sentiment peak resident memory: **708.9 MiB**.
- Sentiment private committed memory at completion: **1,018.9 MiB**.
- Parent observed operation: **18.63 seconds**, including subprocess overhead.
- Lowest available RAM: **711.7 MiB**.
- Worker exited, coordinator had no active profile/child afterward, and `torch`
  was absent from the parent's loaded modules.
- Existing FP32 sentiment labels/probabilities and NER surface spans matched.
- Repeating the request started **zero child processes**.

The single-model NER memory peak was not separately re-measured. This check
establishes lifecycle and output compatibility, not news-domain accuracy.

## Single real browser attempt

Evidence: `strict-e2e-browser.json`, `strict-e2e-memory.json`.

No API interception or replay was used. Production Next.js and one FastAPI worker
were started for this check. The browser submitted one Arabic renewable-energy
search with local expansion/live sources enabled.

- Outcome: **stopped_memory_admission**.
- Lowest available RAM: **682.4 MiB**.
- Archive search returned one matching article; no page/hydration errors.
- RSS scheduler successfully collected from **all eight feeds**, storing 81 new
  articles and recognizing 83 duplicates. This was normal collection, not backfill.
- **No Qwen model, SearXNG VM or NLP worker was started by this attempt** because
  the admission budgets could not be met.
- The test ended and its backend/frontend processes shut down. No automatic
  retry of the full flow was performed.

The original denial waited inside the queue and appeared as a generic timeout
(50.6 seconds for search). This was corrected: memory denial now fails immediately,
preserves `memory_pressure` in API/UI diagnostics, and breaks out of alternative
query attempts. Focused tests cover that correction; the real attempt was not
repeated. This report does not claim that the full all-service flow passed.

## Resource settings and trade-offs

- Shared system reserve: **512 MiB**.
- New NLP/Qwen peak admission allowance: **768 MiB**, plus reserve.
- Cold SearXNG/WSL allowance: **1,152 MiB**, plus reserve.
- Already running search service: smaller incremental allowance.
- Busy-slot queue: **30 seconds**; memory denial: immediate.
- Worker bound: **90 seconds per stage**; UI request limit: **five minutes**.

These are admission policies, not measured resident peaks for every profile.
Cold loading is slower than retaining weights. WSL may retain VM/kernel memory
after the managed service stops, and global desktop workloads still determine
whether a task can be admitted. No global WSL limits, swap settings, precision,
input length, scraping permissions, or unrelated application processes were changed.

## Verification

The full backend suite passed **181 tests** after the worker/service refactor.
The final **32 focused tests** passed after the error-reporting correction,
covering fail-fast memory reporting and archive fallback
without repeating denied live queries. The production frontend build, TypeScript,
dependency consistency and lint passed for the final changes. Historical
NLP/backfill/browser reports remain intact; new evidence is stored separately.

### Read-only stored-data audit

Evidence: `strict-data-audit.json`.

All **852 original articles** in the pre-NLP backup still exist. Article content,
canonical/source URLs, titles, and publication fields are unchanged. A strict
all-column comparison did detect two differences: `last_scraping_attempt` on IDs
92 and 93 advanced from November 29 to December 1, before this strict-mode run.
These are normal scraper retry timestamps, not a content change, and were not
rolled back. There were **zero foreign-key errors** and **zero leftover NLP worker
processes**. The current database contains 1,031 articles, 942 sentiment records
and 6,840 entity mentions, including normal scheduled additions since the backup.
