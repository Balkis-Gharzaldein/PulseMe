# Run in a dedicated terminal and leave it open while using local search.
$ErrorActionPreference = "Stop"
& wsl.exe -d Ubuntu -u root --exec systemctl start pulseme-searxng.service
if ($LASTEXITCODE -ne 0) { throw "Could not start the SearXNG service." }
$helper = Join-Path $PSScriptRoot "keep_running.py"
$linuxHelper = (& wsl.exe -d Ubuntu --exec wslpath -u $helper).Trim()
if ($LASTEXITCODE -ne 0) { throw "Could not resolve the WSL helper path." }
& wsl.exe -d Ubuntu --exec python3 $linuxHelper
