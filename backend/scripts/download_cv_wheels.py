"""Resume large binary wheels outside the workspace; installs nothing."""
import tempfile
import time
from pathlib import Path

import httpx
from range_download import download

VERSIONS = {'onnx': '1.19.1', 'opencv-python-headless': '4.13.0.92', 'pillow': '13.0.0'}


def main():
    root = Path(tempfile.gettempdir())/'opencode'
    assert root.is_dir()
    target = root/'cv-wheels'
    target.mkdir(exist_ok=True)
    deadline = time.monotonic()+40
    with httpx.Client(timeout=httpx.Timeout(10, connect=5), trust_env=False) as client:
        for name, version in VERSIONS.items():
            data = client.get(f'https://pypi.org/pypi/{name}/{version}/json')
            data.raise_for_status()
            wheel = next(x for x in data.json()['urls'] if x['filename'].endswith(
                'win_amd64.whl') and ('cp311' in x['filename'] or 'abi3' in x['filename']))
            if not download(client, wheel['url'], target/wheel['filename'], wheel['size'],
                            wheel['digests']['sha256'], deadline):
                return


if __name__ == '__main__':
    main()
