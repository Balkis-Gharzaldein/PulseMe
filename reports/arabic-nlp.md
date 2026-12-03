# Arabic NLP implementation and measured results

## Completed

- Local, offline CAMeL-Lab sentiment and NER, pinned revisions and verified weights.
- Optional CPU dependency installation; pre-download plus guarded background warmup.
- Additive article status fields and `article_sentiment`, `article_entities`,
  `article_analysis`, `analysis_cache` tables.
- Resumable backfill, periodic bounded archive processing, six-hour retry backoff,
  stale-input/model detection, and cross-process model lease.
- Shared inference lock, cancellation-safe thread offload, independent task errors.
- Top-ten live analysis API/button, no live article insertion, 72-hour text cache.
- Search/article analysis responses, bilingual dashboard coverage/distribution,
  entity summaries, confidence, per-article detail, and sentiment-over-time counts.

## Benchmarks

CPU: Intel i7-1065G7, four physical cores, eight logical processors; total RAM
7.8 GiB; Windows; Python 3.11.4; torch 2.8.0+cpu; Transformers 4.57.6.
Two PyTorch CPU threads. Each mode runs in an isolated process, not concurrently.
Models load from disk; this is not a network/download benchmark.

| Metric, 256-token NER configuration | FP32 | INT8 |
| --- | ---: | ---: |
| Load seconds | 9.61 | 11.30 |
| Loaded working set, MiB | 1,133 | 1,279 |
| Peak working set, MiB | 1,221 | 1,341 |
| Peak private committed memory, MiB | 1,996 | 2,098 |
| 20 real articles, batch two: articles/sec | 5.04 | 13.21 |
| Batch-amortized per-article p95, seconds | 0.323 | 0.119 |
| Long-text batch two: articles/sec | 1.48 | 3.35 |

The peak includes loading, real inputs, and a batch-four long-input probe.
Amortized p95 divides each batch latency by its size; it is not request p95.
Sentiment always truncates at 200 tokens; NER uses the configured cap.

At a 512-token NER cap, real-input batch-two throughput was 3.58/sec FP32 and
9.55/sec INT8; peak working sets were 1,269 and 1,350 MiB. Full-length batch-four
FP32 inference took 5.23 seconds. Available system RAM fell to 213 MiB during
that run, so 512 tokens is not the default on this machine.

Raw evidence: `nlp-benchmark-fp32-256.json`, `nlp-benchmark-int8-256.json`,
`nlp-benchmark-fp32-512.json`, `nlp-benchmark-int8-512.json`.

### Choice and quality caveat

FP32 at 256 tokens is the default. INT8 was faster but did not lower the measured
Windows loading/working-set peak and missed محمد (PER) in a smoke probe where
FP32 detected it. Both correctly classified simple positive and negative probes
and found القاهرة (LOC). These probes establish functionality, not accuracy or
macro-F1. No human-labeled news evaluation set was available; raw confidence is
not calibrated correctness. No accuracy guarantee is claimed for news sentiment.

## Archive backfill

- Original archive: **852 rows**.
- **846 successful analyses; 6 explicit skips**.
- **846 sentiment rows; 5,996 entity mentions**.
- **266.16 seconds** (4 minutes 26 seconds), excluding model loading.
- A subsequent run did no inference on the completed archive (0.15-second scan).
- Original non-analysis article fields had identical SHA-256 before and after:
  `e05692ef8ba064e50637739125d3800f80dc9be71b43cec4e485ff69cad9fb22`.
- Pre-migration backup: ignored `reports/nlp-before.sqlite3`.

Evidence: `nlp-trial.json` (initial processing), `nlp-live-trial.json` (resume proof).

## Real API/cache checks

With SearXNG unavailable initially, seven genuine previously saved search payloads
were analyzed through the API; the report explicitly labels those inputs as saved.
Then SearXNG was started and **ten fresh Arabic agriculture results** were captured.
WSL consumed enough RAM that model warmup was deferred, as intended. That temporary
search session was released before inference. Thus discovery and inference were
verified sequentially, not as a successful simultaneous-all-services stress test.

- First ten-result API call: **1.827 seconds**, five model batches, ten analyzed.
- Repeated identical call: **0.018 seconds**, **zero model calls**, ten cache hits.
- Archive search: 36 returned AI articles, all 36 had stored sentiment attached.
- API contract rejects more than ten items and excessively long fields.

Evidence: `nlp-searxng-input.json`, `nlp-live-trial.json`.

## Browser checks

Microsoft Edge via Playwright, isolated AR/EN profiles, America/Los_Angeles timezone.
The UI replayed actual API trial responses; it did not invent model predictions.
Each locale verified a 46-article result set (36 archive, ten live), top-ten-only
submission, dashboard coverage increasing from 36 to 46, repeated cached display,
per-article scope, and no page/hydration errors. These are UI tests, not an
additional end-to-end hardware throughput benchmark.

Evidence: `nlp-browser.json`, `nlp-ui-fixture.json`.

## Resource limitations

Inference has system-free-memory and process-private-memory guards between batches.
Model loading is deferred below 1,536 MiB available; inference below 512 MiB available.
Guards cannot preempt a running PyTorch kernel or guarantee zero OS paging.
With several other applications, Ollama and WSL, all-service concurrent operation
may be deferred. Cache hits and saved article analysis remain available without
loading another model copy. CLI backfill should use the API mode if it is running.

No paid APIs, new scraping permissions, computer vision, or ranking changes were used.
