param(
  [string]$Theme = "dawn",
  [int]$Wait = 30
)

# Opens a real-GPU app window, waits for the in-page probe, reads result from the window title.
$edge = "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
$inst = Join-Path $env:LOCALAPPDATA "NovaLauncher\instance.json"
if (-not (Test-Path $inst)) { throw "Nova not running" }
$port = (Get-Content $inst -Raw | ConvertFrom-Json).port
$out = Join-Path $env:TEMP ("perf2-" + $Theme + ".txt")

$profile = Join-Path $env:TEMP ("nova-perf-" + [Guid]::NewGuid().ToString("N").Substring(0, 8))
$args = @(
  ("--app=http://127.0.0.1:" + $port + "/?perf=1&theme=" + $Theme),
  "--window-size=1520,940",
  "--window-position=30,30",
  ("--user-data-dir=" + $profile),
  "--no-first-run", "--no-default-browser-check",
  "--disable-sync", "--disable-extensions"
)
Start-Process -FilePath $edge -ArgumentList $args | Out-Null

$title = ""
$deadline = (Get-Date).AddSeconds($Wait)
while ((Get-Date) -lt $deadline) {
  Start-Sleep -Seconds 2
  foreach ($w in Get-Process msedge -ErrorAction SilentlyContinue) {
    if ($w.MainWindowTitle -and $w.MainWindowTitle.StartsWith("PERF")) {
      $title = $w.MainWindowTitle
      break
    }
  }
  if ($title) { break }
}

foreach ($proc in Get-CimInstance Win32_Process -Filter "Name='msedge.exe'") {
  if ($proc.CommandLine -and $proc.CommandLine.Contains($profile)) {
    Stop-Process -Id $proc.ProcessId -Force -ErrorAction SilentlyContinue
  }
}
Start-Sleep -Seconds 1
Remove-Item $profile -Recurse -Force -ErrorAction SilentlyContinue

$title | Out-File $out
Write-Output ("perf " + $Theme + " -> " + $title)
