"""Create ten reproducible, human-unlabelled evaluation examples; never infer labels."""
import asyncio
import csv
import hashlib
import html
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'backend'))
from app.config import Settings  # noqa: E402
from app.services.image_fetch import fetch_image  # noqa: E402
from app.services.resources import get_resources  # noqa: E402
from app.services.vision_engine import decode_image  # noqa: E402


async def main():
    destination = ROOT/'reports/cv-evaluation'
    manifest_path = destination/'manifest.json'
    if manifest_path.exists():
        print('Evaluation set already exists; human labels and images preserved.')
        return
    destination.mkdir(exist_ok=True)
    (destination/'images').mkdir(exist_ok=True)
    with sqlite3.connect((ROOT/'pulseme.db').as_uri()+'?mode=ro', uri=True) as connection:
        connection.row_factory = sqlite3.Row
        selected = []
        used = set()
        for publisher, count in [('BBC Arabic', 4), ('France 24 Arabic', 4),
                                 ('Tech-WD', 1), ('ArabHardware', 1)]:
            rows = connection.execute('SELECT id,source_name,canonical_url,main_image_url '
                'FROM articles WHERE source_name=? AND main_image_url IS NOT NULL ORDER BY id DESC',
                (publisher,)).fetchall()
            kept = 0
            for row in rows:
                if row['main_image_url'] in used:
                    continue
                selected.append(dict(row))
                used.add(row['main_image_url'])
                kept += 1
                if kept >= count:
                    break
    if len(selected) != 10:
        raise RuntimeError('need_ten_image_candidates')
    settings = Settings().model_copy(update={'resource_strict_mode': True,
                                            'resource_queue_seconds': 0})
    entries = []
    async with get_resources(settings).slot('image_validation'):
        async with asyncio.timeout(48):
            for index, row in enumerate(selected, 1):
                data, mime = await fetch_image(row['main_image_url'], settings)
                image, validation = decode_image(data, settings.vision_max_pixels)
                image.close()
                extension = {'JPEG': 'jpg', 'PNG': 'png', 'WEBP': 'webp'}.get(
                    validation['format'], 'img')
                filename = f'images/{index:02}.{extension}'
                (destination/filename).write_bytes(data)
                entry = dict(id=f'{index:02}', publisher=row['source_name'],
                    article_url=row['canonical_url'], image_url=row['main_image_url'],
                    sha256=hashlib.sha256(data).hexdigest(), local_file=filename,
                    validation=validation, content_type=mime)
                entries.append(entry)
                print(f'evaluation image {index}/10 validated', flush=True)
    manifest_path.write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding='utf-8')
    labels = destination/'labels.csv'
    if not labels.exists():
        with labels.open('w', newline='', encoding='utf-8-sig') as stream:
            writer = csv.DictWriter(stream, fieldnames=['id', 'human_sentiment', 'human_themes',
                'human_face_count', 'ambiguous', 'notes'])
            writer.writeheader()
            writer.writerows(dict(id=entry['id']) for entry in entries)
    cards = ''.join(f'<article><h2>Image {entry["id"]} · {html.escape(entry["publisher"])}</h2>'
        f'<img src="{entry["local_file"]}" alt="Evaluation image {entry["id"]}">'
        f'<p>Row {entry["id"]} in labels.csv</p></article>' for entry in entries)
    page = ('<!doctype html><html lang="en"><meta charset="utf-8">'
        '<title>PulseMe CV evaluation</title>'
        '<style>body{font-family:system-ui;margin:24px;line-height:1.6;background:#f6f7fb}'
        'main{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:16px}'
        'article{background:white;padding:16px;border-radius:16px}img{width:100%;height:280px;'
        'object-fit:contain}code{background:#e4f7f5;padding:3px}</style>'
        '<h1>10-image preliminary CV evaluation</h1><p>Label the image, not the headline. '
        'No model predictions or suggested labels are shown. Edit <code>labels.csv</code>.</p>'
        '<p>human_sentiment: positive / neutral / negative. human_themes: semicolon-separated '
        'celebration;destruction;conflict;protest;calm. Use none for no theme, '
        'or leave blank if not annotated. '
        'human_face_count: optional frontal-face count. ambiguous: yes / no.</p>'
        '<p>Only these ten evaluation originals are retained for reproducibility. '
        'Production image analysis does not retain image files.</p><main>'+cards+'</main></html>')
    (destination/'index.html').write_text(page, encoding='utf-8')
    print(json.dumps(dict(images=len(entries), bytes=sum(x['validation']['bytes'] for x in entries),
        human_labels='pending', gallery=str(destination/'index.html'))))


if __name__ == '__main__':
    asyncio.run(main())
