param(
  [string]$Theme = "dawn",
  [string]$Out = "",
  [int]$Width = 1504,
  [int]$Height = 901,
  [int]$Scale = 2
)

$ErrorActionPreference = "Stop"
$edge = "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
$inst = Join-Path $env:LOCALAPPDATA "NovaLauncher\instance.json"
if (-not (Test-Path $inst)) { throw "Nova not running: instance.json missing" }
$port = (Get-Content $inst -Raw | ConvertFrom-Json).port

if (-not $Out) { $Out = Join-Path $env:TEMP ("nova-" + $Theme + ".png") }
Remove-Item $Out -Force -ErrorAction SilentlyContinue

$profile = Join-Path $env:TEMP "nova-headless-profile"
New-Item -ItemType Directory -Force -Path $profile | Out-Null

$cli = @(
  "--headless=new", "--disable-gpu", "--hide-scrollbars",
  "--no-first-run", "--no-default-browser-check",
  "--force-device-scale-factor=$Scale",
  "--screenshot=$Out",
  "--window-size=$Width,$Height",
  "--user-data-dir=$profile",
  "http://127.0.0.1:$port/?theme=$Theme&anim=0"
)

# NOTE: do not add --virtual-time-budget on this machine, Edge then writes no file at all.
$ok = $false
for ($i = 1; $i -le 3; $i++) {
  & $edge @cli *> $null
  for ($k = 0; $k -lt 16; $k++) {
    Start-Sleep -Milliseconds 500
    if ((Test-Path $Out)) {
      if ((Get-Item $Out).Length -gt 200000) { $ok = $true; break }
    }
  }
  if ($ok) { break }
  Remove-Item $Out -Force -ErrorAction SilentlyContinue
}

if (-not $ok) { throw ("screenshot failed: " + $Out) }
Write-Output ("OK " + $Out + " " + (Get-Item $Out).Length)
