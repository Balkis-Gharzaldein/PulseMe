# Local SearXNG for PulseMe (Ubuntu / WSL2)

Installed and tested on this PC on 2026-11-29. The PulseMe pipeline now connects
this service to local Qwen query expansion, RSS search, and permitted enrichment.

## Open it

From the project root, run `.\ops\searxng\start.ps1` in a dedicated PowerShell
terminal and **leave it open**, then visit:

**http://localhost:8888**

The `pulseme-searxng` systemd service starts automatically when Ubuntu starts,
but systemd services alone do not prevent WSL's idle shutdown. The helper keeps
a foreground user session open. Alternatively, leave an Ubuntu terminal open.
No Windows startup task or hidden permanent background session is installed.
Use Ctrl+C to release the helper, or `stop.ps1` to stop just the search service.

No paid provider, subscription, account, or credit card is used. It still needs
your internet connection and depends on upstream search availability.

## What was installed

- Official source: <https://github.com/searxng/searxng>
- Source revision: `254cb81591b13db0814f1dd2f38e20143839681a`
- Version: `2026.11.29+254cb81`
- Source and isolated Python environment: `/home/wsl/searxng` and its `.venv`
- Private configuration: `/home/wsl/.config/pulseme-searxng/settings.yml`
- Generated random secret stays in that private configuration, outside Git.
- Service: `/etc/systemd/system/pulseme-searxng.service`
- Server: Granian, one worker, running as the unprivileged `wsl` user.
- A local Redis-compatible cache is provided by Ubuntu's `redis-server`.
- Search listens on `127.0.0.1:8888`; Redis on loopback port 6379.
- JSON output is enabled for the future FastAPI integration.

The final instance is **news-focused**, using the free Bing News engine. The
default homepage search and explicit `news` category both use this engine.
This is not a separately purchased Microsoft/Bing API subscription.

## Verification

Final Windows-to-WSL live tests:

| Arabic query | Default search | News category |
| --- | ---: | ---: |
| أخبار الزراعة | 9 | 10 |
| أخبار الصحة | 10 | 10 |
| أخبار التعليم | 10 | 10 |
| الذكاء الاصطناعي | 10 | 10 |
| أخبار المياه | 10 | 10 |

All ten final requests returned HTTP success with no reported upstream engine
errors. They took approximately 2.4–3.2 seconds each. Results are candidate
links/snippets, not guaranteed relevant articles: one agriculture result, for
example, was a publisher's category page. The installation alone does not provide
PulseMe's planned relevance checking, scraping, query expansion or deduplication.

A one-month date filter was requested. Publication dates were absent from the
tested result objects, so these counts **do not establish newest-first ordering**
or verify every article's age. Missing dates must remain unknown in integration.

The homepage, Arabic RTL stylesheet, and JavaScript all returned HTTP 200.
Service memory was approximately 69 MiB after testing, excluding Redis and WSL
overhead; memory use will vary.

Evidence:

- [`../../reports/searxng-live-test-final.json`](../../reports/searxng-live-test-final.json)
- [`../../reports/searxng-live-test.json`](../../reports/searxng-live-test.json)

The initial multi-engine test returned news results but no general web results:
DuckDuckGo returned CAPTCHA checks, Brave's response format failed to parse, and
Bing general returned no results for the tested queries. Those general engines
were removed from the final configuration. No CAPTCHA solving, proxy rotation,
or engine-access bypass was attempted. Future availability is not guaranteed;
RSS will remain important when the service is connected to PulseMe.

## Controls from Windows PowerShell

```powershell
# Start (also starts Ubuntu if needed)
wsl -d Ubuntu -u root --exec systemctl start pulseme-searxng.service

# Check status
wsl -d Ubuntu --exec systemctl status pulseme-searxng.service --no-pager

# Stop just the search service
wsl -d Ubuntu -u root --exec systemctl stop pulseme-searxng.service

# Restart after editing private settings
wsl -d Ubuntu -u root --exec systemctl restart pulseme-searxng.service

# Recent logs
wsl -d Ubuntu --exec journalctl -u pulseme-searxng.service -n 60 --no-pager
```

From an Ubuntu terminal, the equivalent controls are
`sudo systemctl start|stop|restart pulseme-searxng.service`. Do not expose this
private instance publicly without a separate deployment configuration.

## Repeat the live tests

From the PulseMe project root in PowerShell:

```powershell
& .\.venv\Scripts\python.exe ops/searxng/test_search.py `
  --output reports/my-searxng-test.json
```

Tests issue live upstream searches sequentially, with three seconds between
requests. They save up to ten candidate results per query and report engine
errors, even when the SearXNG HTTP endpoint returns 200.

## Reproduce the native installation

These are installation steps for another Ubuntu 24.04 / Python 3.12 machine.
They are already complete on this PC.

Inside Ubuntu:

```bash
sudo apt-get update
sudo apt-get install -y --no-install-recommends git ca-certificates python3-venv \
  python3-dev build-essential libxml2-dev libxslt1-dev libffi-dev libssl-dev redis-server
git -c http.version=HTTP/1.1 clone --depth 1 https://github.com/searxng/searxng.git ~/searxng
python3 -m venv ~/searxng/.venv
~/searxng/.venv/bin/python -m pip install --upgrade pip setuptools wheel
~/searxng/.venv/bin/python -m pip install -r ~/searxng/requirements.txt granian
~/searxng/.venv/bin/python -m pip install --no-deps --no-build-isolation -e ~/searxng
~/searxng/.venv/bin/pybabel compile -d ~/searxng/searx/translations
```

The clone follows upstream's current revision; future revisions may change
requirements or engine behavior. Review and test them rather than assuming the
results above will always apply.

From Windows PowerShell, configure this project's managed service:

```powershell
wsl -d Ubuntu -u root --exec python3 `
  /mnt/c/Users/HP/Desktop/Opinify/Pulsme/ops/searxng/configure_local.py --user wsl
wsl -d Ubuntu -u root --exec systemctl daemon-reload
wsl -d Ubuntu -u root --exec systemctl enable --now pulseme-searxng.service
```

Adjust the project path and Ubuntu username on another PC. The configurator
preserves an existing private settings file and secret; edit that private file
explicitly to change engines after installation. The tracked `settings.yml` is
a template, not the active file. It contains only a placeholder secret.
