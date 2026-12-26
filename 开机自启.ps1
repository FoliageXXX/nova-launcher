# 开机自启开关
#   开启：右键本文件 -> 使用 PowerShell 运行
#   取消：powershell -ExecutionPolicy Bypass -File "开机自启.ps1" -Remove

param([switch]$Remove)

$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$exe  = if (Test-Path (Join-Path $here "Nova.exe")) { Join-Path $here "Nova.exe" }
        else { Join-Path $env:LOCALAPPDATA "Programs\Nova\Nova.exe" }
$key  = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run"
$name = "Nova"

if ($Remove) {
    Remove-ItemProperty -Path $key -Name $name -ErrorAction SilentlyContinue
    Write-Host "已取消开机自启。" -ForegroundColor Green
} else {
    if (-not (Test-Path $exe)) {
        Write-Host "找不到 Nova.exe：$exe" -ForegroundColor Red
        Read-Host "按回车退出"; exit 1
    }
    New-ItemProperty -Path $key -Name $name -Value "`"$exe`"" -PropertyType String -Force | Out-Null
    Write-Host "已设置开机自启：$exe" -ForegroundColor Green
    Write-Host "（只进入后台，不弹窗；按 Ctrl+Alt+Space 唤出界面）" -ForegroundColor DarkGray
}
Start-Sleep -Seconds 2
