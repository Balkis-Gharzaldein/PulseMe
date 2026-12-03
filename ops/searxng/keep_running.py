"""Keep a real foreground WSL session open; systemd alone does not prevent idle shutdown."""

import argparse
import json
import time
from urllib.error import URLError
from urllib.request import urlopen


def main(seconds=None):
    for _ in range(30):
        try:
            with urlopen("http://127.0.0.1:8888/config", timeout=2) as response:
                if json.load(response).get("engines"):
                    break
        except (URLError, ValueError):
            time.sleep(1)
    else:
        raise SystemExit("Local search did not become ready. Check its Ubuntu service logs.")
    print("SearXNG ready: http://localhost:8888", flush=True)
    print("Keep this terminal open. Press Ctrl+C to release the WSL session.", flush=True)
    try:
        if seconds is not None:
            time.sleep(seconds)
            return
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        print("Local search session closed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, help="Optional bounded duration for smoke tests")
    main(parser.parse_args().seconds)
