"""Resume the CPU wheel in bounded ranges; retain bytes across interruptions."""
import hashlib
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import requests

directory = Path(tempfile.gettempdir()) / 'opencode'
directory.mkdir(exist_ok=True)
index = requests.get('https://download.pytorch.org/whl/cpu/torch/', timeout=120).text
href = next(h for h in re.findall(r'href="([^"]+)"', index)
            if 'torch-2.8.0%2Bcpu-cp311-cp311-win_amd64.whl#' in h)
url, expected = href.split('#sha256=')
path = directory / 'torch-2.8.0+cpu-cp311-cp311-win_amd64.whl'
total = None
while True:
    start = path.stat().st_size if path.exists() else 0
    if total is not None and start == total:
        break
    try:
        with requests.get(url + f'?offset={start}', headers={
                'Range': f'bytes={start}-{start+4*1024*1024-1}'},
                stream=True, timeout=(60, 300)) as response:
            response.raise_for_status()
            cr = response.headers.get('Content-Range', '')
            if response.status_code != 206 or not cr.startswith(f'bytes {start}-'):
                raise ValueError(f'Unexpected range {cr}')
            total = int(cr.split('/')[-1])
            with path.open('ab') as stream:
                for block in response.iter_content(256*1024):
                    stream.write(block)
        print(f'{path.stat().st_size}/{total}', flush=True)
    except Exception as exc:
        print(str(exc), flush=True)
        time.sleep(5)
with path.open('rb') as stream:
    assert hashlib.file_digest(stream, 'sha256').hexdigest() == expected
print('Wheel SHA-256 verified', flush=True)
subprocess.run([sys.executable, '-m', 'pip', 'install', str(path)], check=True)
