"""Resumable one-time setup, followed by independent SHA-256 verification."""
import argparse
import hashlib
import os
import sys
import time
from pathlib import Path

os.environ.setdefault('HF_HUB_DISABLE_XET', '1')
os.environ.setdefault('HF_HUB_DOWNLOAD_TIMEOUT', '300')
os.environ.setdefault('HF_HUB_ETAG_TIMEOUT', '120')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.arabic_nlp import MODEL_DIR, MODELS  # noqa: E402


def main(check_only=False, selected=None):
    from huggingface_hub import snapshot_download
    from transformers import AutoConfig, AutoTokenizer

    checks = {
        'sentiment': (436389169,
                      'c5b4c8f013bbd83ca703ddb09467099b6a605a5eceadc48a9e24e670b35f8751'),
        'ner': (436407625, 'dfb59a2841a507a07e123b6e5f23d241a625fa506952953a368b274c57e27f16'),
    }
    for task, (repo, revision) in MODELS.items():
        if selected and task not in selected:
            continue
        directory = MODEL_DIR / task / revision
        size, expected = checks[task]
        weights = directory / 'pytorch_model.bin'
        if not weights.exists() and not check_only:
            resume_weights(repo, revision, directory, size, expected)
        for attempt in range(1, 1 if check_only else 9):
            try:
                print(f'{task}: resume attempt {attempt}/8 (300s read timeout)', flush=True)
                snapshot_download(repo_id=repo, revision=revision, local_dir=directory,
                                  max_workers=1, allow_patterns=[
                                      'pytorch_model.bin', '*.json', 'vocab.txt', 'README.md'])
                break
            except Exception as exc:
                print(f'{task}: {exc}; partial files preserved', flush=True)
                if attempt == 8:
                    raise
                time.sleep(5)
        path = directory / 'pytorch_model.bin'
        size, expected = checks[task]
        if path.stat().st_size != size:
            raise RuntimeError(f'{task}: unexpected file size')
        digest = hashlib.sha256()
        with path.open('rb') as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b''):
                digest.update(block)
        if digest.hexdigest() != expected:
            raise RuntimeError(f'{task}: SHA-256 mismatch; file preserved for investigation')
        config = AutoConfig.from_pretrained(directory, local_files_only=True)
        tokenizer = AutoTokenizer.from_pretrained(directory, local_files_only=True)
        tokens = tokenizer('وزارة الزراعة في القاهرة')
        assert tokens['input_ids'] and config.id2label
        print(f'{task}: VERIFIED {size} bytes; SHA-256 {expected}; '
              f'offline config/tokenizer OK; labels={config.id2label}', flush=True)


def resume_weights(repo, revision, directory, total, digest):
    """Bounded HTTP ranges avoid long CDN streams; retain original HF partials."""
    import requests

    folder = directory / '.cache' / 'huggingface' / 'download'
    folder.mkdir(parents=True, exist_ok=True)
    existing = list(folder.glob(f'*.{digest}.incomplete'))
    partial = existing[0] if existing else folder / f'weights.{digest}.incomplete'
    while (offset := partial.stat().st_size if partial.exists() else 0) < total:
        end = min(total - 1, offset + 4 * 1024 * 1024 - 1)
        for attempt in range(8):
            try:
                url = (f'https://huggingface.co/{repo}/resolve/{revision}/pytorch_model.bin'
                       f'?download=true&resume={offset}&attempt={int(time.time())}')
                with requests.get(url, headers={'Range': f'bytes={offset}-{end}'},
                                  stream=True, timeout=(60, 300)) as response:
                    response.raise_for_status()
                    if response.status_code != 206 or not response.headers.get(
                            'Content-Range', '').startswith(f'bytes {offset}-'):
                        raise RuntimeError('CDN ignored resume range; existing bytes preserved')
                    with partial.open('ab') as stream:
                        for block in response.iter_content(256 * 1024):
                            stream.write(block)
                print(f'{repo}: {partial.stat().st_size}/{total} bytes', flush=True)
                break
            except Exception as exc:
                print(f'Range retry: {exc}', flush=True)
                if attempt == 7:
                    raise
                # Bytes already appended remain usable; update the next range.
                offset = partial.stat().st_size if partial.exists() else 0
                end = min(total-1, offset+4*1024*1024-1)
    check = hashlib.sha256()
    with partial.open('rb') as stream:
        for block in iter(lambda: stream.read(1024*1024), b''):
            check.update(block)
    if check.hexdigest() != digest:
        raise RuntimeError('Checksum mismatch; partial file retained')
    partial.replace(directory / 'pytorch_model.bin')

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--check', action='store_true', help='Offline verification only')
    parser.add_argument('--sentiment', action='store_true')
    parser.add_argument('--ner', action='store_true')
    args = parser.parse_args()
    selected = [task for task in MODELS if getattr(args, task)]
    main(args.check, selected)
