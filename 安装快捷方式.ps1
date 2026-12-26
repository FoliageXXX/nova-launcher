# 安装 Nova 快捷方式（桌面 + 开始菜单）
# 用法：右键本文件 -> 使用 PowerShell 运行

$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$exe  = if (Test-Path (Join-Path $here "Nova.exe")) { Join-Path $here "Nova.exe" } else { $null }
if (-not $exe) {
    $exe = Join-Path $env:LOCALAPPDATA "Programs\Nova\Nova.exe"
}
if (-not (Test-Path $exe)) {
    Write-Host "找不到 Nova.exe，请把它放在与脚本相同的目录，或安装到 $env:LOCALAPPDATA\Programs\Nova" -ForegroundColor Red
    Read-Host "按回车退出"
    exit 1
}

$shell = New-Object -ComObject WScript.Shell
$targets = @(
    (Join-Path ([Environment]::GetFolderPath("Desktop")) "Nova.lnk"),
    (Join-Path ([Environment]::GetFolderPath("Programs")) "Nova.lnk")
)
foreach ($lnkPath in $targets) {
    $lnk = $shell.CreateShortcut($lnkPath)
    $lnk.TargetPath       = $exe
    $lnk.WorkingDirectory = Split-Path -Parent $exe
    $lnk.IconLocation     = "$exe,0"
    $lnk.Description      = "Nova 启动器 — 一个界面装下全机软件"
    $lnk.WindowStyle      = 1
    $lnk.Save()
    Write-Host "已创建：$lnkPath" -ForegroundColor Green
}
Write-Host ""
# 换过图标的 exe 重装后，Windows 常常还显示旧图标（图标缓存在 C:\Users\<你>\AppData\Local\Microsoft\Windows\Explorer）
# 这一步让资源管理器重建缓存；如果开始菜单仍是旧图标，注销一次或手动清 iconcache*.db 即可
& ie4uinit.exe -show 2>$null
Write-Host "完成。之后直接双击桌面 Nova，或在任意窗口按 Ctrl+Alt+Space 唤出。" -ForegroundColor Cyan
Start-Sleep -Seconds 2
