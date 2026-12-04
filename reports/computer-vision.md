# PulseMe on-demand Computer Vision pipeline

## Implementation status

The five stages are implemented and independently checked: image acquisition,
validation, CLIP/Haar processing, low-RAM orchestration/cache, and bilingual
article/dashboard integration. Facial-expression recognition and FER+ remain
deferred. No model is retrained, no paid API is used, and no full-archive visual
reprocessing is scheduled.

**The ten-image preliminary human evaluation is complete.** The user's annotations
are saved separately from FP32/INT8 predictions. Three ambiguous images are excluded,
leaving seven scored cases: three correct Neutral decisions and four abstentions,
including both negative examples. Numerical agreement below is not accuracy.
See [`cv-evaluation/results.md`](cv-evaluation/results.md) for the quality findings.

## 1. Image acquisition

- RSS media images, image enclosures, thumbnails and embedded feed image URLs are
  retained with provenance, through cleaning, insertion and API schemas.
- Canonical-URL duplicate ingestion fills only missing image metadata. Existing
  nonempty image URLs, article text, hashes and NLP results are preserved.
- SearXNG `img_src`, thumbnail and related image fields are mapped when available.
  Only article-associated results are used; generic image search is not substituted.
- Existing policy-aware publisher metadata extraction is reused. Its allowlist,
  robots/access checks remain in place. A text-extraction failure or skipped
  publisher must not erase an already supplied RSS/search image.
- One bounded current-feed refresh improved archive coverage from **98/1,170
  (8.38%) to 135/1,170 (11.54%)**, with zero new article rows and no page crawling.

| Publisher | Archived articles | Image URLs after refresh |
|---|---:|---:|
| BBC Arabic | 101 | 22 |
| France 24 Arabic | 245 | 8 |
| Tech-WD | 102 | 98 |
| ArabHardware | 60 | 7 |
| DW Arabic | 177 | 0 |
| Al Jazeera Arabic | 485 | 0 |

Older feed items absent from current feeds were not crawled. DW/Al Jazeera feed
samples did not provide images. Policy restrictions were not bypassed.
`cv-before.sqlite3` is a local pre-migration backup. `cv-acquisition.json` records
the before/after counts and exact checksum confirming unchanged original
article/NLP fields and preserved previous image URLs.

A new real SearXNG probe returned **10 news results, 9 associated thumbnails** and
no engine failures. These are often small Bing thumbnails (about 234×132), not
guaranteed full-resolution publisher originals. See `cv-searxng-images.json`.

## 2. Validation and persistence

FastAPI issues an `image_key` for known article/image associations. The CV API
accepts that key, not an arbitrary URL-to-fetch request. Live associations use
nullable article IDs and do not create archive articles.

Downloads use a 10-second total bound, public URL/IP checks, checked-IP connection
pinning with original TLS SNI/Host, redirect revalidation, and a 5 MB byte ceiling.
Decoding occurs in the worker: actual format, dimensions, complete pixel decode,
EXIF orientation, 12-megapixel limit and minimum 64px side. Low resolution,
low detail and first-frame animation handling are explicit flags. BBC thumbnails
are allowed with a low-resolution warning rather than incorrectly discarded.

Technical validity is separate from analytical suitability. CLIP image-type
prompts identify likely photos, graphics, products, logos and placeholders.
Uncertain/suspected unsuitable cases are not automatically treated as Neutral.
These are preliminary heuristics/model interpretations, not a guaranteed logo or
placeholder detector. Duplicate image bytes are identified by SHA-256; this is
exact-content detection, not a claim of complete near-duplicate detection.

New additive tables:

- `article_images`: source associations, provenance, validation state/reason,
  content hash and check time.
- `vision_cache`: raw scores, optional image embedding, detector output and metrics,
  keyed by image hash, pinned model/precision, prompts and processing version.

URL validation freshness defaults to 24h and result validity to 72h. A broken URL
cannot be made available by an old model cache; transient fetch failures get a
short retry cooldown. Model failures preserve successful image validation.
Threshold-derived presentation is recomputed from stored raw similarities.
Production image files and face crops are not retained.

## 3. Models and platform compatibility

CLIP ViT-B/32 conversion: `Xenova/clip-vit-base-patch32`, revision
`6b7c523703ae26e39be4b03774966f8571c7f523`, derived from OpenAI CLIP (MIT).
Artifacts are resumable and SHA-256 verified. English prompt ensembles are encoded
once with the matching text encoder; runtime only loads the vision encoder.
The projected 512-dimensional features are normalized and compared by cosine
similarity. No softmax percentage is presented as calibrated visual confidence.

Standard CLIP preprocessing is a 224px center crop with the checkpoint mean/std.
This can lose context in wide images and is explicitly described in the UI.
Themes are multi-label with a no-clear-theme outcome. Similar sentiment scores
produce an uncertain interpretation, not a forced Neutral label.

OpenCV Haar frontal-face detection runs on the resized full image (longest side
at most 800px), grayscale, scaleFactor 1.1, minNeighbors 5, minSize 24×24, one
OpenCV thread. The result is a detected-frontal-face count, not person identity,
total people, facial expression, or actual emotion. Failures stay null, not zero.

Issues discovered and resolved on this Windows/Anaconda host:

1. ONNX Runtime 1.32 crashed at import; 1.23.2 exposed a DLL initialization failure.
   Anaconda loaded VC runtime 14.27 while System32 had 14.51. The workers preload
   the existing system runtime DLLs locally. No Windows files, global PATH,
   applications or drivers were modified; Torch is not used as a preload workaround.
2. OpenCV 5.1 removed `CascadeClassifier`. The runtime is pinned to headless
   **4.13.0.92**, retaining the required Haar API.
3. The supplied INT8 graph used unsupported `ConvInteger`. A separate CPU-compatible
   candidate quantizes constant MatMul/Gemm weights, per-channel/reduced range,
   and preserves convolution in FP32. The original artifact is not overwritten.

Runtime dependencies: ONNX Runtime 1.23.2, OpenCV headless 4.13.0.92, Pillow 13.0.0.
ONNX 1.19.1 is setup-only. Existing NumPy 2.4.6 was preserved. `pip check` passed.

## 4. Resource and cache policy

The existing priority-aware coordinator/file lease now has vision and lightweight
validation profiles. One image is processed at a time, CPU only, with two ONNX
threads, one inter-op thread and one OpenCV thread. Models are lazy-loaded inside
disposable processes. Cache hits bypass the heavy-work slot. Parent/orphan,
available-RAM and private-memory watchdogs and cancellation cleanup are retained.

The API never imports Torch, ONNX Runtime, OpenCV or Pillow for inference.
Compressed bytes are capped and passed through pipes; model workers have no DB
or network access. Only the parent persists metadata/results.

Default CV admission: **768 MiB task allowance + 512 MiB reserve = 1,280 MiB free**.
Worker bound 45s; total request bound about 55s; browser bound 60s. Memory denial
is explicit and immediate. Busy work is bounded. No limits were reduced to force
a failed combined-flow test to pass.

Prompt setup measured **2.55s / 422 MiB peak RSS**. One-time INT8 conversion measured
**21.16s / 1,285 MiB peak RSS** and now uses a separate conservative setup profile
requiring about 2 GiB free. This conversion is not part of ordinary image analysis.

### Ten-image technical benchmark

Independent single-image processes; OS file cache is warm between runs. The
nearest-rank p95 of ten observations is the sample maximum, not a population SLA.

| Measurement | FP32 | CPU-compatible INT8 |
|---|---:|---:|
| Images | 10 | 10 |
| Mean worker time | 1.985s | 1.579s |
| Worker p95 | 2.337s | 2.268s |
| Mean model load | 0.696s | 0.325s |
| Mean image-encoder inference | 0.068s | 0.034s |
| Maximum peak RSS | 473.5 MiB | 233.9 MiB |
| Completed face counting | 10/10 | 10/10 |
| Decisive sentiment interpretations | 4/10 | 4/10 |

Raw top-category agreement: **8/10**. Processed interpretations including
abstention agreed **10/10**; face counts agreed **10/10**. Maximum sentiment-score
drift: **0.01008**. These do not establish classification or face-count accuracy.
**FP32 remains the default**. Human evaluation found identical processed outcomes
for FP32/INT8 on seven scored images, but both missed the negative examples/themes;
this is not evidence of sufficient quality or general equivalence.
See `cv-benchmark-summary.json` and `cv-evaluation/predictions.json`.

## 5. UI and end-to-end checks

Articles expose an on-demand Analyze image action, provenance/validation,
resolution/suitability warnings, three raw similarity scores, themes and face
counts. The dashboard reuses lightweight SVG charts and shows unique-image
sentiment, theme/face distributions, publisher availability → validation → analysis
coverage, and categorical text/visual comparison for valid pairs. Duplicate images
are not counted as multiple distinct images/faces. Article comparisons remain
article-based. Unanalysed/uncertain/failed cases are not silently Neutral.

Arabic/English support follows the existing dictionary/design system. Language
changes do not repeat inference. Text/visual disagreement is not described as proof
of misleading reporting; NLP probabilities are never averaged with CLIP scores.

### Actual archived-image end-to-end result

Real production frontend + FastAPI, no API interception: normal RSS search,
BBC thumbnail, download/decode, FP32 inference, Haar, UI update and cache repeat
**passed**. The repeat started no worker and entered no heavy-work slot.
API RSS was **92.7 → 101.8 MiB**; runtime imports remained empty in the API;
worker peak was **444 MiB**. English/Arabic mobile switching passed with no page
errors or horizontal overflow. The image's tone was uncertain and was correctly
excluded from a forced category. See `cv-e2e.json`, `cv-ui-en.png`,
`cv-ui-ar-mobile.png`.

### Actual live-search result and remaining hardware limitation

The real API returned **10 live articles / 9 image candidates**, source success,
and kept the archive at **1,170 rows**. The following image-analysis request was
**deferred by the RAM guard** after WSL/SearXNG ran. No model was loaded for it,
no automatic retry was performed, and the reserve was not lowered. Therefore,
full live-thumbnail inference under that combined desktop/WSL workload is **not
verified as passing**. WSL kernel memory can linger after the owned search service
stops; PulseMe does not terminate shared WSL distributions to reclaim it.
See `cv-live-e2e.json`. Once sufficient RAM is free, the issued live image reference
can be retried without promoting the article to the archive.

## Verification and manual evaluation

- Full backend suite: **224 passed**. Four added cache-state/timeout/annotation cases passed
  in a focused follow-up. Successful full-suite tests were not repeated.
- Frontend visual analytics: **4 passed**; production build and TypeScript passed.
- Ruff and dependency consistency passed.
- Actual CPU worker comparison and 20/20 dataset predictions completed.
- Archived real browser/API flow passed; combined live flow stopped at memory
  admission as described above.

Ten actual images from BBC (4), France 24 (4), Tech-WD (1), ArabHardware (1) are in
`reports/cv-evaluation`. Only these **1.36 MB evaluation originals** are retained,
so annotations and predictions refer to identical bytes. Their URLs, source and
SHA-256 are recorded. The gallery hides headlines/predictions to reduce label bias.
`labels.csv` now contains the user's human annotations; model predictions were
not substituted for reference labels. Images 06, 07 and 08 are excluded as ambiguous.
For themes, use `none` for an annotated absence; a blank theme/face field is
unlabelled and excluded from that metric, rather than fabricated negative truth.

`python backend/scripts/evaluate_cv.py` reports confusion,
macro-F1 with class support, interpretation coverage/abstention, theme precision/
recall, and optional frontal-face-count MAE. The current evaluation reports 42.9%
overall correct decisions, 42.9% interpretation coverage, represented-class
macro-F1 0.375, face-count MAE 0.429 and zero recall for the two annotated themes.
No positive sentiment examples were provided. These results are preliminary and
do not justify a calibrated accuracy/generalization claim.

Other limitations: small thumbnails and center crops lose context; CLIP can follow
written text or training biases; low-detail/logo flags are imperfect; exact-byte
hashes do not catch all resized/re-encoded duplicates; Haar misses small/profile/
occluded faces. No FER+, expression recognition or person identification is included.
