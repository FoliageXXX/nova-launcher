param(
  [int]$Seconds = 10,
  [string]$Tag = "sample"
)

$out = Join-Path $env:TEMP ("gpu-" + $Tag + ".txt")
$profile = Join-Path $env:LOCALAPPDATA "NovaLauncher\window"

# Nova 的界面渲染发生在它自己启动的那批 msedge 进程里（Nova.exe 只是本地服务）
$pids = @()
foreach ($p in Get-CimInstance Win32_Process -Filter "Name='msedge.exe'") {
  if ($p.CommandLine -and $p.CommandLine.Contains($profile)) { $pids += $p.ProcessId }
}

$mine = @()
$all = @()
$rounds = [Math]::Max(3, [int]($Seconds / 2))
for ($i = 0; $i -lt $rounds; $i++) {
  try {
    $c = Get-Counter '\GPU Engine(*)\Utilization Percentage' -ErrorAction Stop
    foreach ($s in $c.CounterSamples) {
      $v = [double]$s.CookedValue
      if ($v -le 0) { continue }
      $name = $s.InstanceName
      if ($name -notmatch 'engtype_3D') { continue }
      $all += $v
      foreach ($id in $pids) {
        if ($name -match ("pid_" + $id + "_")) { $mine += $v; break }
      }
    }
  } catch { }
  Start-Sleep -Seconds 2
}

function Stats($arr) {
  if ($arr.Count -eq 0) { return "n=0" }
  $m = $arr | Measure-Object -Average -Maximum -Sum
  return ("n={0} avg={1:N2} max={2:N2}" -f $m.Count, $m.Average, $m.Maximum)
}

"" | Out-File $out
("edge_pids=" + ($pids -join ",")) | Out-File $out -Append
("nova_gpu3D: " + (Stats $mine)) | Out-File $out -Append
("all_gpu3D : " + (Stats $all)) | Out-File $out -Append
Write-Output ("written " + $out)
