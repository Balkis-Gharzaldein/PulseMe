"""Bounded, resumable pinned ONNX downloads. Safe to resume after the time budget."""
import argparse
import hashlib
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.vision_spec import ARTIFACTS, MODEL_DIR, REPO, REVISION  # noqa: E402


def digest(path):
    result = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1048576), b''):
            result.update(chunk)
    return result.hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--budget', type=int, default=40)
    parser.add_argument('--only', nargs='+', choices=list(ARTIFACTS),
                        default=['vision_fp32', 'text'])
    args = parser.parse_args()
    started = time.monotonic()
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    with httpx.Client(timeout=httpx.Timeout(10, connect=5), follow_redirects=True,
                      trust_env=False) as client:
        tokenizer = MODEL_DIR/'tokenizer.json'
        if not tokenizer.exists():
            response = client.get(f'https://huggingface.co/{REPO}/resolve/{REVISION}/tokenizer.json')
            response.raise_for_status()
            tokenizer.write_bytes(response.content)
        for name in args.only:
            remote, total, expected = ARTIFACTS[name]
            target = MODEL_DIR/(name+'.onnx')
            if target.exists():
                if target.stat().st_size != total or digest(target) != expected:
                    raise RuntimeError(f'{name}: existing artifact checksum mismatch')
                print(f'{name}: verified', flush=True)
                continue
            partial = target.with_suffix('.part')
            download_url = None
            while (offset := partial.stat().st_size if partial.exists() else 0) < total:
                if time.monotonic()-started >= args.budget:
                    print(f'{name}: paused at {offset}/{total}; resume same command', flush=True)
                    return
                end = min(total-1, offset+8*1048576-1)
                url = download_url or (
                    f'https://huggingface.co/{REPO}/resolve/{REVISION}/{remote}?offset={offset}')
                headers = {'Range': f'bytes={offset}-{end}'}
                with client.stream('GET', url, headers=headers) as response:
                    if response.status_code == 429:
                        print(f'{name}: rate limited; Retry-After='
                              f'{response.headers.get("retry-after", "not supplied")}; '
                              'partial file preserved; stop and cool down', flush=True)
                    response.raise_for_status()
                    download_url = str(response.url)  # Reuse CDN; do not resolve each range at HF.
                    expected_range = f'bytes {offset}-{end}/{total}'
                    if response.status_code != 206 or response.headers.get(
                            'content-range') != expected_range:
                        raise RuntimeError('unexpected_download_range')
                    received = 0
                    with partial.open('ab') as output:
                        for chunk in response.iter_bytes():
                            if received+len(chunk) > end-offset+1:
                                raise RuntimeError('range_size_mismatch')
                            output.write(chunk)
                            received += len(chunk)
                            if time.monotonic()-started >= args.budget:
                                print(f'{name}: paused at {offset+received}/{total}', flush=True)
                                return
                print(f'{name}: {offset+received}/{total}', flush=True)
            if partial.stat().st_size != total or digest(partial) != expected:
                raise RuntimeError(f'{name}: download checksum mismatch')
            partial.rename(target)
            print(f'{name}: SHA-256 verified', flush=True)
        tokenizer = MODEL_DIR/'tokenizer.json'
        if not tokenizer.exists():
            response = client.get(f'https://huggingface.co/{REPO}/resolve/{REVISION}/tokenizer.json')
            response.raise_for_status()
            tokenizer.write_bytes(response.content)
    print('Selected artifacts complete; prompt embeddings are generated separately.', flush=True)


if __name__ == '__main__':
    main()
