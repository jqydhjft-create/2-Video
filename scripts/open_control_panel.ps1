$ErrorActionPreference = "Stop"

# Legacy compatibility entrypoint. Prefer scripts/open_app.ps1.
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
& (Join-Path $ScriptDir "open_app.ps1")
