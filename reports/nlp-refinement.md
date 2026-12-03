# Final Arabic NLP and analytics refinement

## Scope and data preservation

CAMeLBERT model IDs/revisions, FP32 precision, input selection, FastAPI/SQLite/
Next.js, and the disposable-worker resource policy are unchanged. No training,
model download, database migration, cache purge, or full-archive reanalysis was
performed. The inference fingerprint intentionally stays unchanged.

Raw `entities`, sentiment probabilities, article text, offsets and saved analysis
remain available. New results may also contain `word_entities`. The API constructs
`entity_groups` and `entity_processing` under processing version
`entities-v1-word-boundaries` on **every read**, including full-cache hits and saved
archive results. Cached display metadata is regenerated rather than trusted.
The frontend renders these groups, not legacy raw fragments. Restart the backend
and frontend and refresh the page to use this presentation for old results.

The audit opened SQLite with `mode=ro` and confirmed projection did not mutate
loaded raw result objects. Snapshot SHA-256 and examples are in
[`nlp-refinement-audit.json`](nlp-refinement-audit.json). The normal application
scheduler continued collecting/analysing pending records during this work; the
audit figures below belong to one consistent 1,043-record snapshot.

## Root causes and fixes

### NER

The installed case-sensitive BERT WordPiece vocabulary encodes:

- `إنفيديا` → `إن`, `##فيد`, `##يا` (one tokenizer word ID).
- `Claude` → `Cl`, `##a`, `##ud`, `##e` (one word ID).
- `CI`, `Li`, `AI` also split into multiple pieces.

`PERS → PER` mapping was already correct. Source offsets matched their text slices;
the problem was accepting token-level BIO spans that ended **inside words**.
The observed `Cl` is capital C plus lowercase l, which can look like `CI`.
There were no literal `CI` spans in the audited archive.

New inference keeps original token-span output and additionally averages the
**complete BIO probability distribution, including O**, by tokenizer word ID
before BIO decoding. This prevents a single entity-labelled subpiece from
overriding mostly non-entity evidence. Specials/padding are excluded and exact
source offsets are retained. Existing truncated final words are rejected from the
display rather than expanded into text the model did not see.

Legacy caches lack token logits. Their read-time view only coalesces touching,
same-type fragments within a word. It does not fill unlabelled gaps, merge
conflicting types, or invent missing characters. Remaining internal fragments,
invalid offsets, isolated particles, punctuation/numeric-only spans, and isolated
lowercase letters are omitted. Whole short names/acronyms such as `Li`, `AI`,
`CI`, and `علي` are retained in regression tests; this is not a blanket
minimum-three-character filter. Common attached Arabic clitics and trailing
diacritics are handled explicitly.

Normalization uses NFKC, whitespace, Arabic diacritic/tatweel removal and case
folding. It does **not** equate ة/ه, ى/ي, hamza spellings, definite articles,
surname/full-name forms, or cross-language aliases. Groups are keyed by entity
type plus this conservative key. Exact duplicate spans count once; repeated
mentions at different offsets remain counted. Original spellings are retained
as variants.

### Before/after evidence

| Archived display surface | Raw occurrences | Current display occurrences |
|---|---:|---:|
| `Cl` fragment | 9 | 0 |
| `a` fragment | 3 | 0 |
| `ude` fragment | 2 | 0 |
| `إن` fragment | 41 | 0 |
| `يا` fragment | 38 | 0 |

Across 7,370 raw spans, 1,600 touching fragments were coalesced and 931 invalid/
incomplete candidates omitted, leaving **4,839 valid display mentions**. Fewer
display mentions do not mean raw results were deleted: subword pieces should not
have been counted as separate mentions. Article badges render each group once
with a `×N` count. Dashboard frequencies separately show mentions and unique
articles. Synthetic example: three `محمد` mentions in one article plus two in
another = **five mentions, two articles**, not five articles.

### Sentiment and coverage

Sentiment inference is unchanged. The card exposes headline-only, excerpt,
content-lead, extracted-lead, or unknown text scope; existing token-limit wording
states up to 200 sentiment tokens and the configured NER limit (default 256),
from at most 4,000 prepared characters. Full-article analysis is not assumed.
Model probability is explicitly distinct from measured accuracy/calibration.

Previously, busy/unavailable statuses could enter NER coverage because only four
excluded statuses were checked. Coverage now requires a completed/partial result
and no error for that task. Complete, partial, pending/deferred (including stale),
skipped and failed articles are shown separately for **loaded results only**.
Failed/skipped archive records with no saved payload retain their actual status
instead of appearing as pending. A failure matching the current text/model
fingerprint also takes precedence over an older stale saved result, without
deleting that result. Failed NER never appears as neutral sentiment;
successful partial task output remains usable.

### Key terms

The old split expression excluded combining marks, splitting vocalised Arabic
words. It also lost punctuation/article boundaries and could manufacture bigrams
across them. The new scanner keeps Unicode marks inside words and tracks boundary
segments. It recognises uppercase short acronyms, additional Arabic reporting/
function-word variants, and two-word expressions. Repeated three-word expressions
and common named-expression heads (e.g. `المملكة العربية السعودية`) are retained.
Identical components entirely accounted for by a longer expression are suppressed.
Exact duplicate text fields are not counted twice. Scanning and candidate
deduplication are linear; final ranking sorts the candidate terms (O(T log T)).
No linguistic model/dependency was added.

Examples covered by tests:

- `الذَّكاءُ الاصْطناعيُ` stays a whole expression, not diacritic-separated pieces.
- Two orthographic occurrences of that phrase become one term with count 2.
- `القاهرة.\nإن يا قال من في\nالرياض` produces city terms, not a cross-sentence phrase.
- `المملكة العربية السعودية` stays a three-word expression; `AI` is retained.

## Analytics and layout

No chart library was installed in the project, so the refinement uses small
native SVG components and existing PulseMe colours/cards rather than adding a
runtime dependency. The donut has a count/percentage legend and a proper empty
state. The three-series line chart uses UTC publication dates, excludes estimated
dates by default, and retains an explicit estimate opt-in. It shows the latest
14 dated buckets, with an accessible daily-count table. Single-point and missing-
date cases do not require fabricated data. Mobile axis labels stay at 12px and
line widths do not scale below readability.

Entities are grouped by People / Organizations / Locations / Other, with mention
and article frequencies. Cards use isolated bidirectional text, wrapped dates,
more readable spacing, and task-specific partial-state messages. Navigation is
sticky in normal flow; ResizeObserver measures its height for anchor offsets.
Arabic typography removes Latin-style uppercase letter spacing. Browser checks
measured **32px clearance** below navigation in English/Arabic desktop and Arabic
mobile, with no horizontal overflow.

## Verification results

- Full backend run: **203 passed, one new assertion failed** because it expected
  correctly reconstructed `Claude` to be discarded. That assertion was corrected
  and its case passed on a focused rerun. Three subsequently added failure/skip/
  stale-attempt coverage cases also passed. **207 current backend cases are covered across
  these runs**; the successful 203 cases were not unnecessarily repeated.
- `npm run test:nlp`: **5 passed** (Arabic marks, expression boundaries,
  deduplication, short acronyms, coverage states, mention/article frequency).
- Ruff: passed.
- Production frontend build with TypeScript: passed.
- Bilingual browser checks: English 1366px, Arabic 1366px, Arabic 390px; no page
  errors, clean partial/empty states, correct badge counts, navigation clearance,
  and no horizontal overflow. A final mobile-only check validated the 12px axis
  fix. These use real read-only archive samples plus deliberately simulated
  status variants, not an all-service live-search accuracy evaluation.
- Real offline NER component check: **passed** with the pinned model and one
  disposable CPU worker. Load **9.14s**, total **9.33s**, peak RSS **710.4 MiB**,
  private committed memory **1,021 MiB**. Parent imported no Torch; worker exited
  and resource slot/child PID were cleared. No article/cache writes occurred.
  Complete spans included `إنفيديا NVIDIA`, `OpenAI`, `القاهرة`, and `محمد علي`.

Evidence: `nlp-refinement-audit.json`, `nlp-refinement-smoke.json`,
`nlp-refinement-browser.json`, `nlp-refinement-mobile-chart.json`, and screenshots
`nlp-refinement-en-1366.png`, `nlp-refinement-ar-1366.png`, `nlp-refinement-ar-390.png`.

## Remaining limitations

- This fixes structural/post-processing problems, not all semantic model errors.
  Legacy company names can still be misclassified as locations. We do not
  silently change their types or infer a full name from a surname.
- Old caches cannot recover missing token logits. Ambiguous fragments are hidden,
  so some genuine entities may be omitted; new inference has the richer word view.
- The real sample still missed some legitimate names/acronyms. Keeping short
  entities when recognised does not guarantee that the model recognises them.
- Key terms are conservative statistical expressions, not a syntactic parser;
  unusual clitics, spelling and context can still produce imperfect terms.
- There is no labelled Arabic-news evaluation set, so no accuracy/F1 improvement
  is claimed. Confidence values are not calibrated accuracy estimates.
- One model-worker measurement is not proof that all services fit simultaneously
  into 8 GB. Existing admission limits, two CPU threads and disposable workers
  remain necessary.
