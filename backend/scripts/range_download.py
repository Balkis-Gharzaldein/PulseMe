"""Small resumable HTTP-range helper shared by optional CV setup commands."""
import hashlib
import time


def digest(path):
    value = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1048576), b''):
            value.update(block)
    return value.hexdigest()


def download(client, url, target, total, expected, deadline):
    if target.exists():
        if target.stat().st_size != total or digest(target) != expected:
            raise RuntimeError(f'{target.name}: existing checksum mismatch')
        print(f'{target.name}: verified', flush=True)
        return True
    partial = target.with_suffix(target.suffix+'.part')
    while (offset := partial.stat().st_size if partial.exists() else 0) < total:
        if time.monotonic() >= deadline:
            print(f'{target.name}: paused {offset}/{total}', flush=True)
            return False
        end = min(total-1, offset+8*1048576-1)
        separator = '&' if '?' in url else '?'
        with client.stream('GET', f'{url}{separator}offset={offset}',
                           headers={'Range': f'bytes={offset}-{end}'}) as response:
            response.raise_for_status()
            if response.status_code != 206 or response.headers.get(
                    'content-range') != f'bytes {offset}-{end}/{total}':
                raise RuntimeError('unexpected_download_range')
            received = 0
            with partial.open('ab') as output:
                for block in response.iter_bytes():
                    if received+len(block) > end-offset+1:
                        raise RuntimeError('range_size_mismatch')
                    output.write(block)
                    received += len(block)
                    if time.monotonic() >= deadline:
                        print(f'{target.name}: paused {offset+received}/{total}', flush=True)
                        return False
        print(f'{target.name}: {offset+received}/{total}', flush=True)
    if partial.stat().st_size != total or digest(partial) != expected:
        raise RuntimeError('download_checksum_mismatch')
    partial.rename(target)
    print(f'{target.name}: SHA-256 verified', flush=True)
    return True
