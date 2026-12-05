"""Preliminary evaluation only; never generates or guesses missing human labels."""
import csv
import json
from pathlib import Path

LABELS = ('positive', 'neutral', 'negative')
THEMES = ('celebration', 'destruction', 'conflict', 'protest', 'calm')


def evaluate(rows, predictions, themes=THEMES):
    confusion = {label: {p: 0 for p in (*LABELS, 'uncertain')} for label in LABELS}
    covered = correct = 0
    errors = []
    theme_cases = 0
    theme_counts = {theme: dict(tp=0, fp=0, fn=0) for theme in themes}
    for row in rows:
        predicted = predictions[row['id']]
        label = predicted.get('sentiment') or 'uncertain'
        confusion[row['human_sentiment']][label] += 1
        covered += label != 'uncertain'
        correct += label == row['human_sentiment']
        annotation = row.get('human_themes', '').strip().lower()
        if annotation:  # Blank is unlabelled, not a fabricated "no themes" reference.
            theme_cases += 1
            gold_themes = set() if annotation == 'none' else {
                value.strip() for value in annotation.split(';') if value.strip()}
            if gold_themes-set(themes):
                raise ValueError('unknown_human_theme')
            detected = set(predicted.get('themes', []))
            for theme, counts in theme_counts.items():
                counts['tp'] += theme in gold_themes and theme in detected
                counts['fp'] += theme not in gold_themes and theme in detected
                counts['fn'] += theme in gold_themes and theme not in detected
        if row.get('human_face_count', '').strip() and predicted.get('face_status') == 'success':
            errors.append(abs(int(row['human_face_count'])-predicted['face_count']))
    per_class = {}
    for label in LABELS:
        true_positive = confusion[label][label]
        support = sum(confusion[label].values())
        predicted_count = sum(confusion[gold][label] for gold in LABELS)
        per_class[label] = dict(support=support,
            f1=2*true_positive/(support+predicted_count) if support+predicted_count else None)
    scores = [value['f1'] for value in per_class.values() if value['f1'] is not None]
    theme_metrics = {}
    for theme, counts in theme_counts.items():
        tp, fp, fn = counts['tp'], counts['fp'], counts['fn']
        theme_metrics[theme] = dict(precision=tp/(tp+fp) if tp+fp else None,
            recall=tp/(tp+fn) if tp+fn else None, support=tp+fn)
    return dict(n=len(rows), accuracy=correct/len(rows) if rows else None,
        interpretation_coverage=covered/len(rows) if rows else 0,
        macro_f1=sum(scores)/len(scores) if scores else None, per_class=per_class,
        confusion=confusion, face_count_mae=sum(errors)/len(errors) if errors else None,
        face_count_cases=len(errors), theme_cases=theme_cases,
        themes=theme_metrics, preliminary_only=True)


def main():
    root = Path(__file__).resolve().parents[2]/'reports/cv-evaluation'
    with (root/'labels.csv').open(encoding='utf-8-sig', newline='') as stream:
        labels = list(csv.DictReader(stream))
    for row in labels:
        row['human_sentiment'] = row['human_sentiment'].strip().lower()
    missing = [row['id'] for row in labels if row['human_sentiment'] not in LABELS
               and row.get('ambiguous', '').strip().lower() != 'yes']
    if missing:
        print(json.dumps(dict(status='awaiting_human_labels', missing=missing)))
        return
    records = json.loads((root/'predictions.json').read_text(encoding='utf-8'))
    usable = [row for row in labels if row['human_sentiment'] in LABELS and
              row.get('ambiguous', '').strip().lower() != 'yes']
    if not usable:
        raise RuntimeError('no_labelled_non_ambiguous_cases')
    result = {}
    for precision in ('fp32', 'int8'):
        selected = {row['id']: row for row in records if row['precision'] == precision}
        if any(row['id'] not in selected for row in usable):
            raise RuntimeError('predictions_incomplete')
        result[precision] = evaluate(usable, selected)
    result['ambiguous_excluded'] = len(labels)-len(usable)
    (root/'evaluation.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
