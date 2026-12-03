"""Configure an already-installed native WSL SearXNG as an unprivileged service.

Run with Ubuntu's root account after installing dependencies and the virtualenv.
The generated secret stays in the Ubuntu user's private config, outside Git.
"""

import argparse
import os
import pwd
import secrets
from pathlib import Path

MARKER = "# Managed by PulseMe local SearXNG setup"


def configure(user: str) -> None:
    if os.geteuid() != 0:
        raise SystemExit("Run this configuration step as root inside Ubuntu")
    account = pwd.getpwnam(user)
    home = Path(account.pw_dir)
    source = home / "searxng"
    executable = source / ".venv/bin/granian"
    if not executable.is_file():
        raise SystemExit(f"Install SearXNG and Granian first: {executable}")
    config_root = home / ".config"
    if not config_root.exists():
        config_root.mkdir(mode=0o700)
        os.chown(config_root, account.pw_uid, account.pw_gid)
    config_dir = config_root / "pulseme-searxng"
    config_dir.mkdir(parents=True, exist_ok=True)
    os.chown(config_dir, account.pw_uid, account.pw_gid)
    config_dir.chmod(0o700)
    settings_path = config_dir / "settings.yml"
    if not settings_path.exists():
        template = Path(__file__).with_name("settings.yml").read_text(encoding="utf-8")
        settings_path.write_text(
            template.replace("__LOCAL_SECRET__", secrets.token_hex(32)), encoding="utf-8"
        )
        os.chown(settings_path, account.pw_uid, account.pw_gid)
        settings_path.chmod(0o600)
    else:
        print("Keeping existing private settings and secret")
    unit = Path("/etc/systemd/system/pulseme-searxng.service")
    if unit.exists() and MARKER not in unit.read_text(encoding="utf-8"):
        raise SystemExit("An unmanaged service already exists; leaving it unchanged")
    command = (
        f"{executable} --interface wsgi --host 127.0.0.1 --port 8888 "
        "--workers 1 --runtime-threads 1 --blocking-threads 2 searx.webapp:app"
    )
    unit.write_text(f"""{MARKER}
[Unit]
Description=PulseMe local SearXNG search
After=network-online.target redis-server.service
Requires=redis-server.service

[Service]
Type=simple
User={account.pw_name}
Group={account.pw_gid}
WorkingDirectory={source}
Environment=HOME={home}
Environment=SEARXNG_SETTINGS_PATH={settings_path}
ExecStart={command}
Restart=on-failure
RestartSec=5
UMask=0077
NoNewPrivileges=true
PrivateTmp=true

[Install]
WantedBy=multi-user.target
""", encoding="utf-8")
    unit.chmod(0o644)
    print(f"Configured {unit.name} for unprivileged user {user}")
    print("Search URL: http://localhost:8888 (loopback only)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--user", required=True)
    configure(parser.parse_args().user)
