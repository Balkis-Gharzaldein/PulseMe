# Preliminary human-labelled evaluation

The user supplied annotations for all ten frozen evaluation images. Images **06,
07 and 08** were explicitly ambiguous and are excluded from all scored metrics.
Their supplied labels remain preserved. Image 08's blank face count remains
unlabelled, not zero. No inference, prompt tuning or threshold changes were run.

## Results

FP32 and CPU-compatible INT8 produced identical processed results on the seven
non-ambiguous cases.

| Metric | FP32 | INT8 |
|---|---:|---:|
| Scored images | 7 | 7 |
| Correct category decisions / all scored images | 3/7 (42.9%) | 3/7 (42.9%) |
| Decisive interpretation coverage | 3/7 (42.9%) | 3/7 (42.9%) |
| Abstentions (uncertain) | 4/7 | 4/7 |
| Macro-F1 over represented classes | 0.375 | 0.375 |
| Neutral F1 (5 reference cases) | 0.75 | 0.75 |
| Negative F1 (2 reference cases) | 0 | 0 |
| Exact frontal-face count | 5/7 | 5/7 |
| Mean absolute face-count error | 0.429 faces/image | 0.429 faces/image |

Abstentions count as non-correct in the overall accuracy above. The three decisive
decisions were all correct, but **3/3 on a selectively covered subset is not evidence
of 100% general accuracy**. There are no positive-labelled reference images, so
positive-class performance cannot be assessed. Macro-F1 excludes the unsupported
positive class, as recorded by its null F1 in `evaluation.json`.

## Per-image FP32 findings

| Image | Human sentiment | Processed decision | Raw closest category | Human faces | Detected faces |
|---|---|---|---|---:|---:|
| 01 | Neutral | Neutral | Neutral | 0 | 0 |
| 02 | Negative | Uncertain | Neutral | 0 | 0 |
| 03 | Negative | Uncertain | Positive | 2 | 0 |
| 04 | Neutral | Uncertain | Positive | 0 | 1 |
| 05 | Neutral | Neutral | Neutral | 1 | 1 |
| 09 | Neutral | Uncertain | Negative | 2 | 2 |
| 10 | Neutral | Neutral | Neutral | 0 | 0 |

The false positive on 04 and two missed faces on 03 account for the total absolute
face-count error of three. These counts describe the Haar detector, not facial
expression or identity.

## Themes

Human references include destruction on 02 and protest on 03. Neither was emitted
at the frozen preliminary thresholds: **0/1 recall for each**. No themes were
emitted on the scored cases, so theme precision is undefined, not 100%.
The other theme classes have no positive reference examples.

## Interpretation and next refinement

The evaluation exposes a quality limitation, not an inference/runtime failure.
The current model is conservative but does not yet separate negative news images
reliably in this sample. Simply lowering the abstention margin would not fix 02/03:
their raw closest categories are neutral/positive respectively.

Before changing thresholds, inspect the original images alongside the exact 224px
CLIP crops, review the image-type and prompt scores, and inspect face sizes/profiles
for 03/04. Any prompt/detector tuning should use development examples, followed by
new independently labelled evaluation examples. Reusing these seven examples to
tune and then claim held-out improvement would overstate quality.

FP32 stays the default. INT8's memory/speed advantage is real, but identical
processed scores here do not prove equivalence or adequate classification quality.
Ten images (seven scored, two represented sentiment classes) are preliminary only.

Evidence: `labels.csv`, frozen `manifest.json`/images, saved `predictions.json`,
and machine-readable `evaluation.json` in this directory.
