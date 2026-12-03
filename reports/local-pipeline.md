# Connected local news pipeline — live verification

## Implemented flow

Original topic -> optional local Qwen suggestions -> SearXNG news + RSS archive
-> canonical URL/hash/headline deduplication -> cached, permitted publisher
extraction -> original-topic ranking -> bilingual PulseMe results.

Default discovery uses the locally installed SearXNG instance. There is no paid
API fallback. The existing Brave adapter remains available only if explicitly
selected in backend configuration.

## Actual API test results

The script exercised `GET /api/v1/search/sources` and `POST /api/v1/search`
through FastAPI, using the real Ollama model and real SearXNG service. Ingestion
was disabled for this verification so background collection did not affect it.

| Original topic | Qwen phrase accepted | RSS results shown | Internet results shown | Total | Duration |
| --- | --- | ---: | ---: | ---: | ---: |
| الزراعة | الزراعة الحديثة | 0 | 15 | **15** | 8.625 s |
| التعليم | التعليم العالي | 6 | 17 | **23** | 2.578 s |
| الذكاء الاصطناعي | الذكاء الاصطناعي في مجالات مختلفة | 28 | 12 | **40** | 2.641 s |
| الزراعة, repeated | Reused previous phrase | 0 | 15 | **15** | **0.094 s** |

All four final responses completed successfully. The agriculture test demonstrates
that an empty RSS archive match no longer prevents internet discovery. The repeated
request hit the discovery and expansion caches and reused extraction/policy state.

Evidence: [`local-pipeline-trial-final.json`](local-pipeline-trial-final.json).
It contains query provenance, source diagnostics, cache flags, enrichment counts,
and the first ten ranked candidate links per request. Counts reflect the test
snapshot and will vary as news/search indexes change.

Qwen was asked for up to two suggestions; the conservative validator accepted
one per topic in this run. It rejects duplicates, translations of Arabic topics,
instruction-like output, unsafe operators, and phrases lacking the original
topic's lexical anchors. This small model and lexical validation do not guarantee
semantic relevance. Direct matches retain priority in ranking.

## Scraping and dates

The existing allowlist/robots/rate-limit pipeline is reused. Unapproved or
restricted publishers remain visible through their available links and snippets;
they are not silently discarded. No additional publisher hosts were approved.
Previously extracted RSS content can be reused without requesting the page again.

In these final searches the enrichment stage predominantly skipped unapproved
publishers or reused cached state; it did not claim fresh full-text extraction
from those sites. Successful publisher extraction and one-fetch caching are also
covered by the controlled integration tests and the earlier live enrichment report.

Missing SearXNG publication dates remain null, and extracted content is never
labelled verified complete. Selecting a provider date window does not establish
that every returned item has a verified publication date or is newest-first.

## Data and resilience

- The archive had **578 articles before and after** this API trial.
- A read-only comparison against the pre-pipeline backup confirmed that every
  article's ID, original body, excerpt, and content hash remained unchanged.
- Two additive SQLite tables, `discovery_cache` and `web_enrichment_cache`, are
  created automatically at startup. Live metadata is not inserted as RSS articles.
- Discovery results expire after five minutes by default. Successful publisher
  extraction is reused; failed/skipped attempts observe the existing retry window.
- SQLite leases prevent concurrent live searches from claiming the same extraction
  cache entry. Original RSS content/hash fields are not updated by the search cache.
- Qwen failure leaves original-query search usable; SearXNG failure leaves RSS
  usable; publisher extraction failure leaves snippets/links usable.
- Exact-phrase mode does not use model expansion.

The first trial, retained in `local-pipeline-trial.json`, demonstrated RSS fallback
while local search was offline. Investigation showed WSL's idle shutdown was
stopping its systemd service when no Ubuntu user session was open. The final
verification kept a foreground WSL session open, as the supplied startup helper
does. No upstream search restrictions were bypassed.

## Startup

From the project root, in a dedicated PowerShell terminal:

```powershell
.\ops\searxng\start.ps1
```

Leave it open. Keep Ollama running, then start/restart FastAPI and the frontend.
Refresh the source picker if the page was opened before SearXNG became ready.
The web source reports actual local-service readiness instead of requesting an
API key. The query-expansion checkbox and related-query chips are visible in the
UI; detailed model/cache/enrichment diagnostics are available with `?debug=1`.

## Checks

- **136 backend tests passed**, including 13 new local-pipeline tests.
- Ruff passed for `backend` and `ops/searxng`.
- Frontend TypeScript checking and optimized production build passed.

Key implementation files:

- `backend/app/services/query_expansion.py`
- `backend/app/services/searxng_discovery.py`
- `backend/app/services/search_service.py`
- `backend/app/services/search_enrichment.py`
- `backend/app/services/local_search_health.py`
- `backend/app/database/search_cache.py`, `models.py`
- `backend/app/schemas/search.py`, `api/routes/search.py`, `config.py`
- `backend/tests/test_local_pipeline.py`
- `backend/scripts/pipeline_trial.py`
- `frontend/src/components/app/PulseMeApp.tsx`
- Existing search/source/explorer/debug components and AR/EN dictionary
- `ops/searxng/start.ps1`, `stop.ps1`, `keep_running.py`
- `.env.example` and the project/setup documentation
