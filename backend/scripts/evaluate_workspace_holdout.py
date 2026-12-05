"""Evaluate a frozen candidate; unbalanced/ambiguity exclusion requires explicit opt-in."""
import argparse
import asyncio
import csv
import hashlib
import json
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'backend'))
from app.config import Settings  # noqa: E402
from app.services.resources import get_resources  # noqa: E402
from app.services.vision_service import VisionService, project_result  # noqa: E402
from app.services.vision_spec import THEMES, version_for  # noqa: E402
from scripts.evaluate_cv import evaluate  # noqa: E402


def validate_labels(rows, expected_ids, *, allow_unbalanced=False):
    if len(rows) != 15 or len({row['id'] for row in rows}) != 15 or {
            row['id'] for row in rows} != set(expected_ids):
        return dict(status='label_ids_mismatch')
    missing = [row['id'] for row in rows if row.get('human_sentiment', '').strip().lower()
               not in {'positive', 'neutral', 'negative'}]
    if missing:
        return dict(status='awaiting_human_labels', missing=missing)
    invalid_flags = [row['id'] for row in rows if row.get('ambiguous', '').strip().lower()
                     not in {'yes', 'no', ''}]
    if invalid_flags:
        return dict(status='invalid_ambiguity_flags', ids=invalid_flags)
    ambiguous = [row['id'] for row in rows if row.get('ambiguous', '').strip().lower() == 'yes']
    if ambiguous and not allow_unbalanced:
        return dict(status='human_review_required', ambiguous=ambiguous)
    usable = [row for row in rows if row['id'] not in ambiguous]
    if not usable:
        return dict(status='no_non_ambiguous_cases')
    counts = Counter(row['human_sentiment'].strip().lower() for row in usable)
    if not allow_unbalanced and counts != dict(positive=5, neutral=5, negative=5):
        return dict(status='human_balance_mismatch', actual=dict(counts),
                    required=dict(positive=5, neutral=5, negative=5))
    return dict(status='ready', balance=dict(counts),
        submitted_balance=dict(Counter(row['human_sentiment'].strip().lower() for row in rows)),
        scored_ids=[row['id'] for row in usable], excluded_ambiguous=ambiguous,
        protocol='preliminary_unbalanced_exclude_ambiguous' if allow_unbalanced else 'balanced_15')


async def main(budget, *, allow_unbalanced=False, labels_file='labels.csv'):
    directory = ROOT/'reports/workspace-evaluation'
    freeze_path = ROOT/'reports/workspace-candidate-freeze.json'
    freeze = json.loads(freeze_path.read_text(encoding='utf-8'))
    for filename, expected in freeze['code_sha256'].items():
        if hashlib.sha256((ROOT/filename).read_bytes()).hexdigest() != expected:
            raise RuntimeError('candidate_changed_after_freeze')
    manifest = json.loads((directory/'manifest.json').read_text(encoding='utf-8'))
    if manifest['freeze_version'] != freeze['model_version']:
        raise RuntimeError('holdout_candidate_mismatch')
    if Path(labels_file).name != labels_file:
        raise ValueError('labels_file_must_be_a_csv_basename_in_evaluation_directory')
    label_path = directory/labels_file
    with label_path.open(encoding='utf-8-sig', newline='') as stream:
        labels = list(csv.DictReader(stream))
    status = validate_labels(labels, [row['id'] for row in manifest['images']],
                             allow_unbalanced=allow_unbalanced)
    if status['status'] != 'ready':
        print(json.dumps(status, indent=2))
        return
    for row in labels:
        row['human_sentiment'] = row['human_sentiment'].strip().lower()
    scored_labels = [row for row in labels if row['id'] in status['scored_ids']]
    for row in scored_labels:
        themes = {value.strip().lower() for value in row.get('human_themes', '').split(';')
                  if value.strip()}
        if themes-{'none'}-set(THEMES) or ('none' in themes and len(themes) > 1):
            raise ValueError(f'invalid_human_themes: {row["id"]}')
        count = row.get('human_face_count', '').strip()
        if count and (not count.isdigit() or int(count) < 0):
            raise ValueError(f'invalid_human_face_count: {row["id"]}')
    print(json.dumps(dict(protocol=status['protocol'], scored=len(scored_labels),
        class_distribution=status['balance'], excluded=status['excluded_ambiguous'])), flush=True)
    settings = Settings().model_copy(update=dict(freeze['parameters'],
        resource_strict_mode=True, resource_queue_seconds=0, vision_worker_seconds=35))
    if version_for(settings) != freeze['model_version']:
        raise RuntimeError('frozen_runtime_parameters_mismatch')
    output = directory/'predictions.json'
    records = json.loads(output.read_text(encoding='utf-8')) if output.exists() else []
    service, resources = VisionService(settings), get_resources(settings)
    started = time.monotonic()
    for image in manifest['images']:
        if image['id'] not in status['scored_ids']:
            continue
        data = (directory/image['file']).read_bytes()
        if hashlib.sha256(data).hexdigest() != image['sha256']:
            raise RuntimeError('holdout_image_changed')
        if any(row['id'] == image['id'] and row['model_version'] == freeze['model_version']
               and row['image_sha256'] == image['sha256'] for row in records):
            continue
        remaining = budget-(time.monotonic()-started)
        if remaining < 8:
            completed = sum(row['id'] in status['scored_ids'] for row in records)
            print(f'{completed}/{len(scored_labels)} scored predictions checkpointed; resume only '
                  'unfinished cases.')
            return
        async with asyncio.timeout(min(remaining, 40)):
            async with resources.slot('vision'):
                raw = await service.run_child(data, resources, False)
        if raw['status'] != 'analyzed':
            raise RuntimeError(raw.get('worker_error', raw.get('reason')))
        result = dict(project_result(raw, settings), id=image['id'], image_sha256=image['sha256'],
                      model_version=freeze['model_version'])
        result.pop('embedding', None)
        records.append(result)
        pending = output.with_suffix('.pending.json')
        pending.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding='utf-8')
        pending.replace(output)
        print(f'Frozen prediction for image {image["id"]} saved', flush=True)
    selected = {row['id']: row for row in records
                if row['model_version'] == freeze['model_version']}
    report = evaluate(scored_labels, selected, themes=THEMES)
    report.update(model_version=freeze['model_version'], frozen_at=freeze['frozen_at'],
        human_balance=status['balance'], submitted_balance=status['submitted_balance'],
        total_images=len(labels), scored_ids=status['scored_ids'],
        ambiguous_excluded=len(status['excluded_ambiguous']),
        excluded_ambiguous_ids=status['excluded_ambiguous'],
        evaluation_protocol=status['protocol'],
        balanced=status['balance'] == dict(positive=5, neutral=5, negative=5),
        labels_file=labels_file,
        human_labels_sha256=hashlib.sha256(label_path.read_bytes()).hexdigest(),
        independent_fresh_holdout=True, parameters=freeze['parameters'])
    (directory/'evaluation.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--budget', type=int, default=45)
    parser.add_argument('--allow-unbalanced', action='store_true')
    parser.add_argument('--labels-file', default='labels.csv')
    args = parser.parse_args()
    asyncio.run(main(args.budget, allow_unbalanced=args.allow_unbalanced,
                     labels_file=args.labels_file))
