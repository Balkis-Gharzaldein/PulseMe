$ErrorActionPreference = "Stop"
& wsl.exe -d Ubuntu -u root --exec systemctl stop pulseme-searxng.service
if ($LASTEXITCODE -ne 0) { throw "Could not stop the SearXNG service." }
"Local search stopped. Press Ctrl+C in its start terminal to close the managed WSL session."
