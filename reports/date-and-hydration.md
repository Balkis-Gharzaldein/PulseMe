# Publication dates and hydration verification

## Hydration investigation

The supplied diff showed server markup containing the Qwen expansion checkbox
while the client expected the older keywords heading. The checkbox is rendered
unconditionally in the current component, making stale/mixed client output a
plausible explanation. The exact reported mismatch did not reproduce in a clean
browser profile, so it is not attributed conclusively to locale or date formatting.

Development and production artifacts now use separate directories (`.next-dev`
and `.next`). This prevents production build checks from replacing development
client artifacts. A frontend restart and hard refresh are needed for an already
open tab using old modules.

A separate, reproducible locale bug was fixed: development Strict Mode could
write the default Arabic preference before stored English had finished loading.
Locale persistence now waits until storage initialization completes. The first
server/client render still uses the same Arabic state, and restored preferences
are applied afterward. Date rendering now uses an explicit UTC/Gregorian format.

No SSR disabling or extra hydration-warning suppression was added.

## Real-browser checks

Microsoft Edge was driven through Playwright with isolated Arabic and English
profiles and the browser timezone set to `America/Los_Angeles`.

- Both stored locales restored correctly.
- The expansion checkbox hydrated in both languages.
- No hydration errors were reported, including after a production build while
  the development server remained active.
- A UTC date at midnight stayed on November 28 rather than shifting to November 27.
- Estimated dates displayed an explicit Approx./تقريباً label.
- Unknown dates sorted last for both newest and oldest ordering.
- The timeline excluded estimates by default; opting in added them.

UI checks used controlled API fixtures with reported, estimated, and unknown
dates. Evidence: [`hydration-date-ui.json`](hydration-date-ui.json).

## Live date recovery

Bing News responses were found to include Arabic relative-time labels in
`metadata`, while `publishedDate` was empty. The adapter now parses these labels
conservatively instead of discarding them. Each estimate retains its raw label,
precision, and observation time. Unrelated publisher names and article-body
references are not used as publication evidence.

Final real API trial, with Ollama and SearXNG running:

| Topic | Articles | Reported dates | Estimated dates | Unknown |
| --- | ---: | ---: | ---: | ---: |
| الزراعة | 17 | 0 | **15** | 2 |
| التعليم | 20 | **6** | **11** | 3 |
| الذكاء الاصطناعي | 45 | **35** | **8** | 2 |

Reported dates and estimates are deliberately not described as equivalent.
The remaining unknowns stay unknown. Publication metadata recovered from allowed
publisher pages is separately supported and regression-tested; no new publisher
permissions or scraping bypasses were introduced for this date-recovery trial.

The repeated agriculture search reused cached dates with the same observation
times. All 731 archive rows remained present before and after the API trial.
Evidence: [`date-recovery-trial.json`](date-recovery-trial.json).

## Storage and analysis changes

- Three additive article fields preserve publisher evidence separately from
  original RSS dates: `publisher_published_at`, `publisher_modified_at`, and
  `publisher_date_precision`.
- The extraction cache gains publication/modification values and date provenance.
  Its migration is idempotent and preserves previous extracted text/status.
- An unknown or estimated cached value cannot erase a reported publication date.
- Canonical-URL matches can reuse saved RSS dates before deduplication/ranking.
- Publisher `dateModified` is never used as `datePublished`.
- Estimated dates have a smaller recency bonus. Chronological sorting still uses
  the estimate when available and marks it as such.
- Timeline coverage counts distinguish reported, estimated, and undated items;
  estimates require explicit opt-in to appear in the chart.
- Successfully extracted publisher pages are not forcibly fetched again to
  recover dates; new permitted fetches capture date metadata alongside text/images.

## Verification

- Backend regression tests cover relative Arabic/English labels, incomplete and
  future dates, JSON-LD/meta/time publication context, date/cache precedence,
  unchanged original RSS dates, and additive legacy-cache migration.
- Frontend type checking and production build passed.
- Backend lint and **164 tests** passed, including 28 publication-recovery cases
  alongside the existing ingestion/search regression suite.
