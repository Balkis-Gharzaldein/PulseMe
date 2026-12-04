"""Bounded actual live-search-to-CV check; owns only its temporary API process."""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
import psutil

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'backend'))
from app.services.managed_nlp import stop_tree  # noqa: E402


def article_count():
    with sqlite3.connect((ROOT/'pulseme.db').as_uri()+'?mode=ro', uri=True) as connection:
        return connection.execute('SELECT COUNT(*) FROM articles').fetchone()[0]


def main():
    started = time.monotonic()
    if any(c.status == 'LISTEN' and c.laddr.port == 8001 for c in psutil.net_connections('tcp')):
        raise RuntimeError('test_port_in_use')
    temporary = Path(tempfile.gettempdir())/'opencode'
    assert temporary.is_dir()
    before = article_count()
    report = dict(archive_articles_before=before, query='الذكاء الاصطناعي')
    with (temporary/'cv-live-api.log').open('wb') as log:
        process = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'app.main:app',
            '--app-dir', 'backend', '--host', '127.0.0.1', '--port', '8001'], cwd=ROOT,
            stdout=log, stderr=log, stdin=subprocess.DEVNULL,
            env=dict(os.environ, ANALYSIS_ENABLED='false', SCHEDULER_ENABLED='false',
                     VISION_PRECISION='fp32', RESOURCE_STRICT_MODE='true',
                     LOCAL_SERVICE_STARTUP_SECONDS='12', SEARCH_TIMEOUT_SECONDS='8'))
        try:
            with httpx.Client(timeout=5, trust_env=False) as client:
                ready = False
                for _ in range(20):
                    try:
                        if client.get('http://127.0.0.1:8001/health').status_code == 200:
                            ready = True
                            break
                    except httpx.HTTPError:
                        pass
                    time.sleep(.25)
                if not ready:
                    raise RuntimeError('startup_deadline')
                response = client.post('http://127.0.0.1:8001/api/v1/search', timeout=35,
                    json=dict(keywords=[report['query']], sources=['web_search'],
                              expand_query=False, max_results=10))
                response.raise_for_status()
                data = response.json()
                candidates = [row for row in data['articles'] if row.get('main_image_url')
                              and row.get('visual', {}).get('image_key')]
                report.update(source_results=data['source_results'],
                              live_articles=len(data['articles']), image_candidates=len(candidates))
                if not candidates:
                    report['outcome'] = 'no_eligible_live_image'
                else:
                    chosen = candidates[0]
                    remaining = max(1, 50-(time.monotonic()-started))
                    response = client.post('http://127.0.0.1:8001/api/v1/vision/analyze',
                        timeout=min(35, remaining),
                        json=dict(image_key=chosen['visual']['image_key']))
                    response.raise_for_status()
                    visual = response.json()
                    report.update(article_url=chosen['canonical_url'],
                        image_source=chosen['image_source'], visual=visual,
                        outcome='passed' if visual['status'] in {
                            'analyzed', 'cached'} else 'blocked')
        except Exception as exc:
            report.update(outcome='blocked_or_failed', reason=f'{type(exc).__name__}: {exc}')
        finally:
            stop_tree(process.pid)
            process.wait(timeout=5)
    report['archive_articles_after'] = article_count()
    assert report['archive_articles_after'] == before, 'live news must remain cache-only'
    (ROOT/'reports/cv-live-e2e.json').write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                              encoding='utf-8')
    print(json.dumps(report, ensure_ascii=True, indent=2))


if __name__ == '__main__':
    main()
