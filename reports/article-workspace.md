# Desktop article analysis workspace

## Delivered UI

The approved reference guides the desktop card widths, 28px gutter, navy/teal
palette, pale background, rounded panels, icon hierarchy, tinted summary callout,
three metric tiles, theme pills, article tabs and expandable technical table.
Existing PulseMe logo/wordmark and functional navigation are preserved. Illustrative
reference content, similarity values and the seven-person count are not used.

**View analysis** opens a focused workspace inside the existing Next.js page.
**Back to results** preserves query, publisher/source/language filters, sorting and
scroll position. Search content stays mounted but hidden. The selected article is
derived from the shared result state, so completed analysis updates both workspace
and analytics. Opening the workspace does not run a model.

Arabic has the article on the right and insights on the left; English mirrors it.
Original article text remains in its original language. The image is contained
inside the reference-style frame rather than clipped to invent a different scene.
Available source text is not labelled as a certified complete article.

Article text, existing Arabic NLP, and image/crop views are keyboard-accessible
tabs. Crop outlines use recorded normalized source coordinates, not guessed
geometry. Technical details start closed, retain their state during language
switching, and expose scrollable keyboard-focusable score lists. Desktop widths
1536px and 1280px were checked; mobile/tablet optimization is outside this stage.

## Grounded language

`visual-context.ts` derives language-neutral evidence codes. `visual-labels.ts`
renders the selected-language explanation. No generated English sentence is saved
and reused in Arabic, and no captioning LLM/heavier model is introduced.

The explanation links an actual supported scene/theme to topic signals in the
article headline/excerpt. For example, laboratory cues can link to explicit food
testing/research context, but a headline alone cannot manufacture a laboratory,
specialists, equipment, names or people counts. Generic words such as Arabic
"treatment" alone do not establish a healthcare story.

Supported scene-only, graphic/product, tone-only, text/image agreement/contrast,
uncertain, missing, unsuitable, failed and pending cases have different localized
wording. Weak evidence produces an honest limited explanation, rather than
repetitive invented detail. These associations illustrate context; they do not
verify reporting or describe individuals' actual emotions.

## Recorded technical contract

Fresh worker results record CLIP name/revision, prompt SHA/version, ONNX Runtime
version/providers, precision and CPU device; all tone/theme/type/scene similarities;
rankings and actual applied thresholds; Haar/OpenCV configuration, raw detection
count, accepted boxes/count; original dimensions/format; preprocessing mode,
resize dimensions, exact viewed region, normalization and retained source area;
load/preprocessing/inference/face/worker timings and analysis timestamp.

The API schema no longer drops the worker's timing/preprocessing fields. It adds
the current request time and cache-hit state separately. A cached inference's
original recorded timings are not presented as a newly executed inference.
Missing legacy metadata displays **Not recorded**, not the currently installed
runtime version. New model/processing fingerprints mark older results stale and
refresh only on explicit user action. Original cached raw outputs are not deleted.

## Quality refinement and freeze

Higher-resolution ranking uses publisher-supplied dimensions and available
`srcset`, RSS media/enclosures/thumbnails, or full search-image fields. It does not
guess larger CDN URLs or bypass existing publisher restrictions. Valid existing
archive URLs are preserved; a source offering only 240px thumbnails still has a
real quality limitation, shown in the UI.

The same CLIP ViT-B/32 weights are used. Versioned prompt ensembles now include
broader news affect, disaster, healthcare, work, agriculture, research and sport,
plus a distinct likely-scene taxonomy. Themes use an absolute score and margin
over a generic-photo prototype, rather than being suppressed by a high Neutral
sentiment score. Scene selection has its own score/margin and an unknown outcome.
All scores remain cosine similarities, not calibrated probabilities.

Old examples are development data only. Center crop and aspect-preserving padding
were compared on five old examples (ten checkpointed component runs). The wildfire
example became Negative with a disaster scene. Padding added a questionable
conflict tag, so standard center crop remains the candidate default; its actual
viewed area is transparent in technical/crop views.

Haar development added bounded small-image enlargement, histogram equalization,
confidence-ordered overlap suppression and bundled eye checks for weak/tiny
candidates. The protest example changed from 0 to 1 accepted face (4 raw candidates)
and still misses a labelled face. A duplicate detection on the two-person photo
was removed (3 raw to 2 accepted). This is not proof of general improvement.

**Annotation discrepancy:** old image 04 visibly contains a portrait face but its
human face count is 0. That label remains untouched; it must be confirmed before
using it to tune a detector toward zero. Printed faces/portraits and partial faces
also need a consistent annotation policy. Haar counts detections, not actual people.

The candidate is frozen in `workspace-candidate-freeze.json`, including:

- Revision `6b7c523703ae26e39be4b03774966f8571c7f523`, FP32, center crop.
- Prompt bank `news-context-v2`, SHA beginning `38a2a98622f5`.
- Processing `clip-context-haar-nms-v4`, adaptive Haar.
- Tone margin 0.015; theme score 0.23/margin 0.01 over generic photo;
  scene score 0.23/margin 0.015.
- Exact core code hashes and freeze timestamp before holdout collection/scoring.

No further prompt/threshold tuning was performed after the freeze. Frontend copy,
metadata collection and layout changes do not change model decisions.

## Fresh 15-image evaluation: completed on an authorised unbalanced subset

`reports/workspace-evaluation/index.html` contains 15 decoded candidate images,
their provenance/SHA-256 manifest and the user's annotations. Existing experimental
URLs/exact hashes are excluded. Exact-hash freshness does not prove absence of
all resized/re-encoded near-duplicates; manual review remains necessary.

Metadata searches initially yielded five celebration candidates and no results
for the two other narrow queries. A broader request timed out and was stopped.
Configured RSS metadata supplied the remaining candidates, prioritizing larger
available photos; connection failures were checkpointed/skipped. Selection topics
are not human sentiment labels and are hidden in the gallery. Source/topic
selection can introduce bias in such a small dataset.

The original target was **5 Positive / 5 Neutral / 5 Negative**, but the actual
annotations were 4/7/4. The user explicitly authorised an unbalanced preliminary
evaluation excluding ambiguous images 02, 05, 06 and 09. The scored set is **11
images: 3 Positive / 6 Neutral / 2 Negative**. No sentiment was changed to force
a quota. The default strict balanced protocol remains available; the opt-in
amendment is recorded in the result. The original ten-image experiment is preserved.

`evaluate_workspace_holdout.py` checks freeze/code hashes, exact IDs/count/balance,
and immutable image hashes before loading a worker. It uses frozen parameters,
one FP32 image at a time, bounded time/memory, and per-case checkpoints. Results
reuse the existing evaluator for uncertainty-aware sentiment, optional themes and
face-count metrics. Blank optional labels are unassessed, not negative truth.
The authorised run used `labels-corrected.csv` because the original CSV was busy;
the submitted CSV is preserved. It produced **2/11 correct decisions (18.2%),
9 abstentions, macro-F1 0.1667, face-count MAE 0.70 on 10 known counts**, and no
correct emitted reference themes. The similarity-based suitability gate suppressed
seven images and warrants development review. The frozen candidate was not tuned.
Detailed results and dataset-aware comparison:
[`workspace-evaluation/results.md`](workspace-evaluation/results.md).

## Verification completed

- Full backend suite: **234 passed** (includes image ranking, API schemas, raw-data
  preservation, cached-result handling, score projection and balance gates).
- Grounded/localized frontend helper tests: **6 passed** across targeted runs.
- Production Next.js build and TypeScript: passed.
- Ruff: passed after script-only formatting corrections.
- Actual production frontend + API desktop check: passed at 1536px/1280px, no API
  interception. One explicit FP32 request on the old wildfire image recorded
  real new metadata, Negative tone/disaster scene and zero detected faces.
- Opening the workspace: zero inference. Language changes, all tabs and technical
  expansion: zero additional inference. Exactly one inference request total.
- Technical details start closed and persist open on locale change. RTL/LTR columns
  mirror; original Arabic article text remains Arabic in English UI. Back preserves
  the publisher filter and query. No page errors or horizontal overflow.
- Worker peak **457 MiB**, total **3.36s**; request **11.38s** including image retrieval.
  Existing 768 MiB admission allowance, 512 MiB reserve, two ONNX threads, isolated
  workers and existing shared heavy-work slot remain unchanged. No new dependency,
  retraining, full-archive reanalysis or facial-expression model was introduced.

Evidence: `workspace-desktop.json`, `workspace-development.json`,
`workspace-ar-desktop.png`, `workspace-ar-technical.png`,
`workspace-en-desktop.png`, `workspace-en-1280.png`, and the freeze/holdout manifests.
Temporary API/frontend/browser processes were closed after verification.

## Remaining limitations

This is a small-model visual interpretation, not detailed object/role captioning.
Some scenes and tones remain uncertain; low resolution, text overlays and crop
loss affect results. Haar still misses partial/small faces and can detect printed
faces. Improved old development examples are not independent quality evidence.
The new unbalanced evaluation exposes low coverage and poor theme discrimination;
it does not establish independent improvement or generalization. Any further
development needs versioned changes and new independent evaluation before
promotion of prompt/threshold/INT8 choices.

## Text Analysis restoration — December 2026

The **Text analysis** tab now presents a 60% Text Insights / 40% article-context
desktop grid. Arabic puts context on the right; English mirrors it. The focal
extractive summary uses the existing local heuristic and is explicitly labelled
as extractive. It is available even when model inference is pending or deferred.
All six returned key terms remain visible alongside the article. Context includes
publisher, publication date/estimate, author, language, result origin, reading time
and the original source link.

The insights card includes a selected-article **Analyze text / Refresh text
analysis** action, all three sentiment probabilities in a compact donut and bars,
and all PER/ORG/LOC/MISC categories. Every returned entity group is rendered;
expansion shows its variants, mention count, mean mention probability and each
individual mention's text, confidence and recorded offsets. Empty categories are
distinguished from unavailable or pending NER. Probabilities are not presented as
measured accuracy, and the lead/snippet/token scope remains explicit.

Collapsed technical details expose the complete returned scores, raw and optional
word spans, processed groups, processing/model version, fingerprint, timestamp,
source/cache state, task errors, prepared input snapshot and original stored
payload when available. Legacy missing fields remain missing. The prepared
snapshot can exceed the smaller model-specific token windows; the UI says so.

### Selected-result API and execution

- `GET /api/v1/analysis/article/{id}` reads the existing saved result and snapshot
  with the current entity presentation, without inference or raw-data rewriting.
- `POST /api/v1/analysis/article/{id}` explicitly analyzes only that article.
  Unchanged complete durable results and eligible cache hits are reused before
  warming a model. New results use the existing worker/cache and archive persistence
  path, with a 110-second endpoint deadline. Busy/unavailable requests do not
  replace stored results.
- `POST /api/v1/analysis/live/read` reads the current text-level cache without
  inserting an article or acquiring an inference slot. Selected live analysis uses
  the existing `/analysis/live` action with one item.
- Opening a workspace performs a read-only lookup. Result updates are guarded
  against newer searches and overlapping reads; foreground NLP/image actions use
  a shared immediate exclusion guard. Existing server resource limits still apply.

### Restoration verification

- Targeted backend analysis/entity suite: **25 passed**, using fake engines for new
  inference/persistence paths, including no-warm cache reuse and stale snapshots.
- Frontend NLP helpers: **5 passed**; existing workspace helpers: **6 passed**.
- Production Next.js build / TypeScript and targeted Ruff checks: passed.
- Real production frontend/API browser check at **1536px and 1280px** passed,
  with no API interception or new model inference. Article 718 rendered all nine
  projected groups and all four categories, three class probabilities, expandable
  individual mentions and the saved input snapshot. Insights width fraction was
  **0.6000**. Both languages mirrored correctly with no page errors or horizontal
  overflow; original article text remained in Arabic.
- Opening/tabs/language/details caused **zero analysis POSTs**. One explicit
  Refresh POST reused the permanent archive result. Its original raw JSON hash
  remained identical. Back preserved the search query.
- Frozen CV core hashes still match `workspace-candidate-freeze.json`.

Evidence: `text-workspace.json`, `text-workspace-ar.png`, `text-workspace-en.png`,
and `text-workspace-en-1280.png`. Temporary verification servers/browser processes
were stopped after the check. Fresh real NLP inference was not repeated for this
UI restoration; selected fresh-inference behavior was checked with a fake engine.
