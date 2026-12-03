"""Live Arabic smoke test; records actual results and upstream engine failures."""

import argparse
import json
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen

QUERIES = ["أخبار الزراعة", "أخبار الصحة", "أخبار التعليم", "الذكاء الاصطناعي", "أخبار المياه"]


def run(base_url: str, output: Path, categories: list[str]) -> None:
    if not output.parent.is_dir():
        raise SystemExit("Report directory must exist")
    records = []
    for category in categories:
        for query in QUERIES:
            before = time.monotonic()
            arguments = {"q": query, "language": "ar", "format": "json", "time_range": "month"}
            if category != "default":
                arguments["categories"] = category
            params = urlencode(arguments)
            record = {"query": query, "category": category}
            try:
                with urlopen(f"{base_url.rstrip('/')}/search?{params}", timeout=60) as response:
                    payload = json.load(response)
                results = payload.get("results", [])
                record.update(
                    status="ok", count=len(results),
                    unresponsive_engines=payload.get("unresponsive_engines", []),
                    results=[{key: row.get(key) for key in (
                        "title", "url", "engine", "engines", "publishedDate", "content"
                    )} for row in results[:10]],
                )
            except (HTTPError, URLError, TimeoutError, ValueError) as exc:
                record.update(status="failed", count=0, error=str(exc))
            record["duration_seconds"] = round(time.monotonic() - before, 2)
            records.append(record)
            print(json.dumps({key: value for key, value in record.items() if key != "results"},
                             ensure_ascii=True))
            time.sleep(3)
    report = {"generated_at": datetime.now(UTC).isoformat(), "base_url": base_url,
              "records": records}
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://localhost:8888")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--categories", nargs="+", default=["default", "news"])
    args = parser.parse_args()
    run(args.base_url, args.output, args.categories)
