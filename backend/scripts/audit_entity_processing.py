"""Read-only before/after audit; never loads weights or updates article/cache rows."""
import hashlib
import json
import sqlite3
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'backend'))

from app.services.entity_processing import PROCESSING_VERSION, present_analysis  # noqa: E402


def main():
    connection = sqlite3.connect((ROOT/'pulseme.db').as_uri()+'?mode=ro', uri=True)
    try:
        connection.execute('BEGIN')
        rows = connection.execute(
            'SELECT article_id, result, text_snapshot FROM article_analysis ORDER BY article_id'
        ).fetchall()
        before, after, stats = Counter(), Counter(), Counter()
        examples, captured = [], set()
        for article_id, raw, text in rows:
            result = json.loads(raw)
            unchanged = json.dumps(result, sort_keys=True)
            projected = present_analysis(result, text)
            assert json.dumps(result, sort_keys=True) == unchanged
            before.update(entity['text'] for entity in result.get('entities', []))
            for group in projected['entity_groups']:
                after[group['text']] += group['mention_count']
            stats.update(projected['entity_processing'])
            for entity in result.get('entities', []):
                surface = entity['text']
                if surface in {'Cl', 'a', 'ude', 'إن', 'يا'} and surface not in captured:
                    captured.add(surface)
                    start, end = entity['start_char'], entity['end_char']
                    examples.append(dict(article_id=article_id, raw_entity=entity,
                        context=text[max(0, start-20):end+20],
                        displayed_entities=[e['text'] for e in projected['entity_groups']]))
        raw_digest = hashlib.sha256(json.dumps(rows, ensure_ascii=False).encode()).hexdigest()
        report = dict(processing_version=PROCESSING_VERSION, archive_analysis_rows=len(rows),
            raw_entity_spans=sum(before.values()), processed_mentions=sum(after.values()),
            statistics=dict(stats), raw_results_preserved=True, database_opened_read_only=True,
            raw_snapshot_sha256=raw_digest,
            problematic_surfaces={s: dict(before=before[s], after=after[s])
                                  for s in ['CI', 'Cl', 'a', 'ude', 'إن', 'يا']},
            examples=examples, torch_imported='torch' in sys.modules)
        try:
            from tokenizers import BertWordPieceTokenizer

            vocab = ROOT/'backend/.models/ner/40b8059a6f3bfbb49d64038e131f49b93cc37417/vocab.txt'
            tokenizer = BertWordPieceTokenizer(str(vocab), lowercase=False, strip_accents=False)
            encoded = tokenizer.encode('إنفيديا Claude CI Li AI إن يا')
            report['tokenizer_probe'] = dict(tokens=encoded.tokens, offsets=encoded.offsets,
                                             word_ids=encoded.word_ids)
        except (ImportError, OSError):
            report['tokenizer_probe'] = 'local tokenizer unavailable'
        output = ROOT/'reports/nlp-refinement-audit.json'
        assert output.parent.is_dir()
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        summary = {k: v for k, v in report.items() if k not in {'examples', 'tokenizer_probe'}}
        print(json.dumps(summary, ensure_ascii=True, indent=2))
    finally:
        connection.close()


if __name__ == '__main__':
    main()
