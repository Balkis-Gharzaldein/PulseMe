"""Compare saved evaluation cohorts and diagnose outputs without rerunning inference."""
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def main():
    directory = ROOT/'reports/workspace-evaluation'
    current = read_json(directory/'evaluation.json')
    previous = read_json(ROOT/'reports/cv-evaluation/evaluation.json')['fp32']
    frozen = read_json(ROOT/'reports/workspace-candidate-freeze.json')
    unchanged = all(hashlib.sha256((ROOT/name).read_bytes()).hexdigest() == expected
                    for name, expected in frozen['code_sha256'].items())
    assert unchanged and current['parameters'] == frozen['parameters']
    with (directory/current['labels_file']).open(encoding='utf-8-sig', newline='') as stream:
        labels = {row['id']: row for row in csv.DictReader(stream)}
    with (directory/'labels-submitted.csv').open(encoding='utf-8-sig', newline='') as stream:
        submitted = list(csv.DictReader(stream))
    for original in submitted:
        identifier = original['id'].zfill(2)
        corrected = labels[identifier]
        assert corrected['human_sentiment'] == original['human_sentiment']
        assert corrected['ambiguous'] == ('no' if identifier == '04' else original['ambiguous'])
        expected_face = '' if identifier == '03' else (
            '0' if identifier == '04' else original['human_face_count'])
        assert corrected['human_face_count'] == expected_face
        assert corrected['human_themes'] == ('none' if original['human_themes'] == 'non'
                                             else original['human_themes'])
        assert corrected['notes'] == original['notes']
    records = {row['id']: row for row in read_json(directory/'predictions.json')}
    manifest = read_json(directory/'manifest.json')
    images = {row['id']: row for row in manifest['images']}
    old_images = read_json(ROOT/'reports/cv-evaluation/manifest.json')
    with (ROOT/'reports/cv-evaluation/labels.csv').open(
            encoding='utf-8-sig', newline='') as stream:
        old_ids = {row['id'] for row in csv.DictReader(stream)
                   if row.get('ambiguous', '').strip().lower() != 'yes'}
    cohort = []
    exact = face_cases = raw_top_correct = 0
    suitability_ids, margin_only_ids = [], []
    for identifier in current['scored_ids']:
        row, record = labels[identifier], records[identifier]
        rank = sorted(record['similarities'], key=record['similarities'].get, reverse=True)
        raw_top_correct += rank[0] == row['human_sentiment']
        face_label = row['human_face_count'].strip()
        error = None
        if face_label and record.get('face_status') == 'success':
            error = abs(int(face_label)-record['face_count'])
            exact += error == 0
            face_cases += 1
        if record.get('sentiment') is None:
            (suitability_ids if record.get('suitable') is not True else margin_only_ids).append(
                identifier)
        cohort.append(dict(id=identifier, human_sentiment=row['human_sentiment'],
            decision=record.get('sentiment') or 'uncertain', raw_closest_category=rank[0],
            sentiment_margin=record['similarities'][rank[0]]-record['similarities'][rank[1]],
            image_type=record.get('image_type'), suitable=record.get('suitable'),
            human_themes=row['human_themes'], themes=record['themes'],
            human_faces=int(face_label) if face_label else None,
            detected_faces=record.get('face_count'), absolute_face_error=error,
            publisher=images[identifier]['publisher']))
    previous_predictions = {row['id']: row for row in read_json(
        ROOT/'reports/cv-evaluation/predictions.json') if row['precision'] == 'fp32'}
    with (ROOT/'reports/cv-evaluation/labels.csv').open(
            encoding='utf-8-sig', newline='') as stream:
        old_labels = list(csv.DictReader(stream))
    old_exact = sum(int(row['human_face_count']) == previous_predictions[row['id']]['face_count']
        for row in old_labels if row['id'] in old_ids and row['human_face_count'].strip()
        and previous_predictions[row['id']].get('face_status') == 'success')
    old_scored = [row for row in old_images if row['id'] in old_ids]
    fresh_scored = [images[key] for key in current['scored_ids']]
    overlap = {row['sha256'] for row in fresh_scored} & {row['sha256'] for row in old_images}
    assert not overlap
    report = dict(freeze_unchanged_verified=True, model_parameters_unchanged=True,
        approved_annotation_corrections_verified=True,
        exact_hash_overlap_with_previous=0, current=current, previous_fp32=previous,
        per_image=cohort,
        previous_dataset=dict(total_images=10, scored_images=7, ambiguous_excluded=3,
            class_distribution=dict(positive=0, neutral=5, negative=2),
            publishers=dict(Counter(row['publisher'] for row in old_scored)),
            exact_face_counts=old_exact),
        current_dataset=dict(total_images=15, scored_images=11, ambiguous_excluded=4,
            class_distribution=current['human_balance'],
            publishers=dict(Counter(row['publisher'] for row in fresh_scored)),
            exact_face_counts=exact, known_face_counts=face_cases),
        diagnostics=dict(raw_nearest_category_matches=raw_top_correct,
            raw_nearest_category_cases=len(cohort),
            suitability_gate_abstentions=suitability_ids,
            sentiment_margin_only_abstentions=margin_only_ids,
            scenes_human_scored=False,
            caveat='Different images, class distributions, themes and processing versions; '
                   'this is not a controlled before/after quality comparison.'))
    (directory/'comparison.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(dict(freeze_unchanged=unchanged, current_dataset=report['current_dataset'],
        previous_dataset=report['previous_dataset'], diagnostics=report['diagnostics']), indent=2))


if __name__ == '__main__':
    main()
