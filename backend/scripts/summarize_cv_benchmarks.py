"""Summarize saved measurements without rerunning any inference."""
import json
import math
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def distribution(values):
    ordered = sorted(values)
    return dict(mean=statistics.mean(values), median=statistics.median(values),
                p95_nearest_rank=ordered[math.ceil(.95*len(ordered))-1], maximum=max(values))


def main():
    source = ROOT/'reports/cv-evaluation/predictions.json'
    records = json.loads(source.read_text(encoding='utf-8'))
    metrics = {}
    by_precision = {}
    for precision in ('fp32', 'int8'):
        rows = [row for row in records if row['precision'] == precision]
        by_precision[precision] = {row['id']: row for row in rows}
        metrics[precision] = dict(images=len(rows),
            worker_seconds=distribution([r['metrics']['total_seconds'] for r in rows]),
            load_seconds=distribution([r['timings']['load_seconds'] for r in rows]),
            inference_seconds=distribution([r['timings']['inference_seconds'] for r in rows]),
            peak_rss_mib=distribution([r['metrics']['peak_rss_mib'] for r in rows]),
            non_abstained=sum(r.get('sentiment') is not None for r in rows),
            face_detection_completed=sum(r.get('face_status') == 'success' for r in rows))
    agreement = face_agreement = interpreted_agreement = 0
    drift = []
    for key, a in by_precision['fp32'].items():
        b = by_precision['int8'][key]
        agreement += max(a['similarities'], key=a['similarities'].get) == max(
            b['similarities'], key=b['similarities'].get)
        interpreted_agreement += a.get('sentiment') == b.get('sentiment')
        face_agreement += a['face_count'] == b['face_count']
        drift.extend(abs(a['similarities'][label]-b['similarities'][label])
                     for label in a['similarities'])
    evaluation_path = ROOT/'reports/cv-evaluation/evaluation.json'
    human_status = 'pending labels.csv; numerical agreement is not accuracy'
    if evaluation_path.exists():
        evaluation = json.loads(evaluation_path.read_text(encoding='utf-8'))
        human_status = (f'preliminary evaluation complete: {evaluation["fp32"]["n"]} scored, '
                        f'{evaluation["ambiguous_excluded"]} ambiguous excluded; '
                        'see evaluation.json')
    report = dict(metrics=metrics, cases=len(by_precision['fp32']),
        top_label_agreement_cases=agreement,
        interpreted_label_agreement_cases=interpreted_agreement,
        face_count_agreement_cases=face_agreement, maximum_sentiment_score_drift=max(drift),
        human_evaluation=human_status,
        default_precision='fp32', os_file_cache='warm between independent processes')
    (ROOT/'reports/cv-benchmark-summary.json').write_text(json.dumps(report, indent=2),
                                                       encoding='utf-8')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
