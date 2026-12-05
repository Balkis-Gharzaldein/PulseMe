# Frozen-candidate preliminary evaluation — user-authorised unbalanced subset

## Protocol and annotation preservation

The user explicitly approved scoring the **11 non-ambiguous images**, instead of
forcing a balanced 15-image set. Submitted sentiments are 4 Positive / 7 Neutral /
4 Negative. Images **02, 05, 06 and 09** remain ambiguous and were excluded from
all scored tasks, leaving **3 Positive / 6 Neutral / 2 Negative**.

Approved formatting only:

- IDs padded to 01–15.
- Theme `non` corrected to `none` (assessed absence of a supported theme).
- Image 03 face count `____` corrected to blank/unknown, never zero.
- Image 04 face count **0**, ambiguous **no**, as explicitly confirmed.
- Every other sentiment, ambiguous flag, face count and note was preserved.

`labels.csv` was filesystem-busy during the write. The evaluator therefore used
**`labels-corrected.csv`**, with the exact submitted text preserved in
`labels-submitted.csv`; the locked original was not forced or overwritten.

The normal strict balanced evaluation remains the default. This run used explicit
`--allow-unbalanced --labels-file labels-corrected.csv` and records the amended
protocol, label checksum and excluded IDs in `evaluation.json`.

Core code hashes matched the original freeze. Pinned model weights, prompts,
thresholds, precision, crop strategy and detector configuration were not changed.
Only 11 eligible images were inferred, once each; no excluded image was scored.
No network downloads, retraining or full-archive analysis were performed.

## Sentiment results

| Metric | Current frozen FP32 candidate |
|---|---:|
| Eligible images | 11 |
| Correct deployed decisions | **2/11 (18.2%)** |
| Decisive interpretation coverage | **2/11 (18.2%)** |
| Abstentions | **9/11 (81.8%)** |
| Wrong decisive category assignments | 0 |
| Macro-F1 across all three represented classes | **0.1667** |
| Positive F1 / support | 0 / 3 |
| Neutral F1 / support | 0.50 / 6 |
| Negative F1 / support | 0 / 2 |

Abstentions count as non-correct overall. The two returned Neutral categories were
correct, but **2/2 conditional correctness is not 100% general accuracy**. All
Positive and Negative cases were uncertain; most Neutral cases were uncertain too.

| Human class | Predicted Positive | Neutral | Negative | Uncertain |
|---|---:|---:|---:|---:|
| Positive (3) | 0 | 0 | 0 | 3 |
| Neutral (6) | 0 | 2 | 0 | 4 |
| Negative (2) | 0 | 0 | 0 | 2 |

## Per-image results

| New image ID | Human tone | Deployed decision | Raw closest category | Human frontal faces | Detected faces |
|---|---|---|---|---:|---:|
| 01 | Neutral | Neutral | Neutral | 0 | 0 |
| 03 | Negative | Uncertain | Positive | Unknown | 0 (not scored) |
| 04 | Neutral | Neutral | Neutral | 0 | 0 |
| 07 | Positive | Uncertain | Positive | 2 | 1 |
| 08 | Negative | Uncertain | Neutral | 0 | 0 |
| 10 | Neutral | Uncertain | Positive | 0 | 0 |
| 11 | Neutral | Uncertain | Neutral | 1 | 0 |
| 12 | Positive | Uncertain | Neutral | 2 | 0 |
| 13 | Positive | Uncertain | Positive | 0 | 0 |
| 14 | Neutral | Uncertain | Neutral | 1 | 4 |
| 15 | Neutral | Uncertain | Negative | 0 | 0 |

The raw closest category agrees with the human label on **6/11 (54.5%)**. This is
a diagnostic nearest-prototype statistic, not deployed accuracy: the frozen policy
abstains on most of these cases. It must not replace the 18.2% result above.

### Main abstention mechanism

- **07, 08, 10, 11, 13, 14 and 15:** suitability was unestablished (`null`), with
  `placeholder` the highest-scoring image type. The gate suppressed tone/themes.
  This is not evidence that those news images are genuine placeholders.
  Some of these cases also have low sentiment margins; the gates overlap and
  should not be interpreted as seven errors caused solely by image-type gating.
- **03 and 12:** suitability was accepted, but the top-two sentiment margin was
  below 0.015.
- **07 and 13** had the correct Positive raw category and margins above 0.015,
  but suitability gating still suppressed their decisions. Conversely, removing
  that gate indiscriminately would also expose wrong assignments such as 08's
  Neutral closest category. No gate/threshold was changed during this evaluation.

## Themes and face counts

Annotated themes: celebration (2), sports (4), professional_work (2). Their recall
was **0/2, 0/4 and 0/2**, respectively. None of these themes was emitted.

The sole emitted theme was **`protest` on image 03**. The human label was `none`
with the explicit note "Memorial march, not necessarily a protest." This is a
false positive: protest precision is 0, and recall is undefined because there are
no positive protest references. Other non-emitted theme precisions are undefined,
not perfect. `memorial` is not supported by the frozen theme bank and was not
silently mapped to protest/celebration or added after observing the holdout.

Frontal-face counting completed technically on all 11 images, but only **10** have
known human counts. Image 03 is excluded from face metrics. Exact count matches:
**6/10 (60%)**; total absolute error: **7**; MAE: **0.70 faces/image**.

| Image | Error |
|---|---|
| 07 | 1 detected vs 2 labelled: one missed |
| 11 | 0 vs 1: one missed |
| 12 | 0 vs 2: two missed |
| 14 | 4 vs 1: three extra detections |

Exact count agreement is not detection precision/recall or an identity/person
count. Scene accuracy was not scored because scene ground truth was not supplied.

## Comparison with the previous evaluation

The previous FP32 evaluation is preserved in `../cv-evaluation/evaluation.json`.
Its FP32/INT8 processed outcomes were identical; this current run evaluates the
frozen FP32 candidate only and makes no new INT8 quality claim.

| Item | Previous | Current |
|---|---|---|
| Candidate images | 10 | 15 |
| Scored images | 7 | 11 |
| Ambiguous exclusions | 3 (06, 07, 08) | 4 (02, 05, 06, 09) |
| Human class counts P / N / Neg | 0 / 5 / 2 | 3 / 6 / 2 |
| Correct decisions / coverage | 3/7 (42.9%) | 2/11 (18.2%) |
| Abstentions | 4/7 | 9/11 |
| Macro-F1 | 0.375 over 2 represented classes | 0.1667 over 3 represented classes |
| Exact face counts | 5/7 (71.4%) | 6/10 (60%) |
| Face-count MAE | 0.429 | 0.700 |

These are **not matched-image before/after results**. Exact image hashes are
disjoint. Previous scored sources were BBC (4), France 24 (1), Tech-WD (1), and
ArabHardware (1). Current sources are France 24 (4), Tech-WD (2), BBC (1), and four
separate sports/news publishers (one each). The subjects, resolutions, overlays,
class proportions and annotation coverage differ. The old set had destruction/
protest references; current negative cases concern memorial-related imagery and
have no supported theme annotation.

The same CLIP weights underpin both, but between the previous evaluation and the
new freeze, prompt ensembles, theme taxonomy/rules, likely-scene processing and
Haar post-processing were revised. Those revisions were completed before this
fresh evaluation and held fixed throughout it. The prior macro-F1 excludes its
unrepresented Positive class; current macro-F1 includes all three classes. The
previous face annotations also have a recorded unresolved discrepancy on their
image 04 (a different image from the newly confirmed product image 04).

An always-Neutral diagnostic baseline would match 5/7 previously and 6/11 now,
but would never abstain. Neither dataset is large or representative enough to
attribute numeric differences solely to model changes or claim generalization.

## Conclusion and next development priorities

The technical pipeline completed normally, but the **current frozen policy is
not sufficiently reliable as an automatic visual sentiment/theme classifier** on
this small unbalanced sample. Low interpretation coverage and suitability
suppression are major bottlenecks; theme discrimination and Haar count errors
remain. There is no held-out improvement claim.

Next development should investigate the image-type/suitability gate separately
from technical validity, audit low-resolution/crop effects and memorial-domain
confusion, and review face detections with consistent printed/partial-face rules.
Any new prompts, eligibility rules or thresholds require a new version and new
independent evaluation examples. Do not retune this holdout and report the result
as independent improvement.

Evidence: `evaluation.json`, `comparison.json`, `predictions.json`,
`labels-corrected.csv`, original `labels-submitted.csv`, and the unchanged freeze.
