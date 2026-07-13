$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$Url = "http://127.0.0.1:8765/ui/"
$Health = "http://127.0.0.1:8765/api/health"

function Test-Server {
  try {
    Invoke-RestMethod -Uri $Health -TimeoutSec 1 | Out-Null
    return $true
  }
  catch {
    return $false
  }
}

if (-not (Test-Server)) {
  $Command = "cd /d `"$Root`" && python app.py"
  Start-Process `
    -FilePath "cmd.exe" `
    -ArgumentList @("/c", $Command) `
    -WorkingDirectory $Root `
    -WindowStyle Hidden

  $Deadline = (Get-Date).AddSeconds(10)
  while ((Get-Date) -lt $Deadline) {
    if (Test-Server) { break }
    Start-Sleep -Milliseconds 300
  }
}

if (-not (Test-Server)) {
  throw "Local application server did not start."
}

Start-Process $Url
