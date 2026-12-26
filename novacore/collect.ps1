param([Parameter(Mandatory=$true)][string]$OutPath)

$ErrorActionPreference = 'SilentlyContinue'
$ProgressPreference    = 'SilentlyContinue'

$result = [ordered]@{
    generated  = (Get-Date).ToString('o')
    lnk        = New-Object System.Collections.ArrayList
    shellapps  = New-Object System.Collections.ArrayList
    uninstall  = New-Object System.Collections.ArrayList
    apppaths   = New-Object System.Collections.ArrayList
}

# ---- 1. Start Menu shortcuts -------------------------------------------
$roots = @(
    (Join-Path $env:ProgramData 'Microsoft\Windows\Start Menu\Programs'),
    (Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs')
)
$shell = New-Object -ComObject WScript.Shell

foreach ($root in $roots) {
    if (-not (Test-Path -LiteralPath $root)) { continue }
    $files = Get-ChildItem -LiteralPath $root -Recurse -File -Force | Where-Object { $_.Extension -eq '.lnk' }
    foreach ($f in $files) {
        $target = ''; $argline = ''; $workdir = ''; $icon = ''; $desc = ''
        try {
            $sc      = $shell.CreateShortcut($f.FullName)
            $target  = [string]$sc.TargetPath
            $argline = [string]$sc.Arguments
            $workdir = [string]$sc.WorkingDirectory
            $icon    = [string]$sc.IconLocation
            $desc    = [string]$sc.Description
        } catch { }
        [void]$result.lnk.Add([pscustomobject]@{
            path     = $f.FullName
            target   = $target
            args     = $argline
            workdir  = $workdir
            icon     = $icon
            desc     = $desc
            modified = $f.LastWriteTimeUtc.ToString('o')
        })
    }
}

# ---- 2. shell:AppsFolder (classic + UWP/Store apps) --------------------
try {
    $sa = Get-StartApps
    foreach ($a in $sa) {
        [void]$result.shellapps.Add([pscustomobject]@{ name = [string]$a.Name; appid = [string]$a.AppID })
    }
} catch { }

# ---- 3. Installed programs (uninstall registry) ------------------------
$uninstKeys = @(
    'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*',
    'HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*',
    'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*'
)
foreach ($k in $uninstKeys) {
    $items = Get-ItemProperty -Path $k -ErrorAction SilentlyContinue
    foreach ($it in $items) {
        if (-not $it.DisplayName) { continue }
        if ($it.SystemComponent -eq 1) { continue }
        if ($it.ParentKeyName) { continue }
        if ($it.ReleaseType -eq 'Security Update' -or $it.ReleaseType -eq 'Update Rollup' -or $it.ReleaseType -eq 'Hotfix') { continue }
        [void]$result.uninstall.Add([pscustomobject]@{
            name      = [string]$it.DisplayName
            version   = [string]$it.DisplayVersion
            publisher = [string]$it.Publisher
            icon      = [string]$it.DisplayIcon
            location  = [string]$it.InstallLocation
            key       = [string]$it.PSChildName
            uninstall = [string]$it.UninstallString
            system    = ($k -like '*HKLM*')
        })
    }
}

# ---- 4. App Paths ------------------------------------------------------
$apKeys = @(
    'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths',
    'HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\App Paths',
    'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths'
)
foreach ($base in $apKeys) {
    Get-ChildItem -LiteralPath $base -ErrorAction SilentlyContinue | ForEach-Object {
        $props = Get-ItemProperty -LiteralPath $_.PSPath -ErrorAction SilentlyContinue
        $exe = $null
        if ($props) { $exe = $props.'(default)' }
        if (-not $exe) { $exe = $props.'Path' }
        [void]$result.apppaths.Add([pscustomobject]@{
            key = $_.PSChildName
            exe = [string]$exe
            dir = [string]$props.Path
        })
    }
}

# ---- 5. Icon entry repair ---------------------------------------------
# Some installers point DisplayIcon at a test/sample binary inside the install
# directory (unit-test exe, sample app), or at Steam's hashed <appid>.ico cache.
# Neither carries the product icon, so the launcher ends up drawing the generic
# Windows page icon. Only for those clearly-suspicious entries we look inside
# InstallLocation for the real entry point and use that instead.
$badNameRx    = '(?i)(unittest|unit_test|benchmark|sampl|demo|(^|[_\-\s.])tests?([_\-\s.0-9]|$))'
$hashIconRx   = '(?i)^[0-9a-f]{24,}\.(ico|png|jpe?g)$'
$helperNameRx = '(?i)(unins|uninstall|setup|install|update|updater|repair|crash|crashpad|report|helper|diag|eula|readme|redist|service|daemon|benchmark|unittest|sample|demo|notification)'

function Get-NameTokens([string]$name) {
    $t = [regex]::Replace($name.ToLower(), '[^a-z0-9]+', ' ')
    $out = New-Object System.Collections.ArrayList
    foreach ($w in $t.Split(' ')) {
        if ($w.Length -ge 3 -and $w -notmatch '^(the|and|for|pro|plus|beta|alpha|x64|x86|app|apps|edition|version|setup|steam|steamapps)') {
            [void]$out.Add($w)
        }
    }
    return $out
}

function Repair-IconEntry($entry) {
    $iconRaw = ([string]$entry.icon).Trim().Trim('"')
    if (-not $iconRaw) { return }
    $iconPath = [regex]::Replace($iconRaw, ',\s*-?\d+\s*$', '').Trim().Trim('"')
    $bn = [System.IO.Path]::GetFileName($iconPath)
    if (-not $bn) { return }
    $isHashIcon = [regex]::IsMatch($bn, $hashIconRx)
    $bad = $isHashIcon -or ($bn.ToLower().EndsWith('.exe') -and [regex]::IsMatch($bn, $badNameRx))
    if (-not $bad) { return }

    $loc = ([string]$entry.location).Trim().Trim('"')
    if (-not $loc -or -not (Test-Path -LiteralPath $loc)) {
        $loc = Split-Path -Parent $iconPath
    }
    if (-not $loc -or -not (Test-Path -LiteralPath $loc)) { return }

    $tokens = Get-NameTokens ([string]$entry.name)
    if ($tokens.Count -eq 0) { return }
    $cands = @(Get-ChildItem -LiteralPath $loc -Recurse -Depth 2 -File -Filter *.exe -ErrorAction SilentlyContinue |
               Where-Object { $_.Length -gt 20000 -and $_.FullName -ne $iconPath } |
               Select-Object -First 400)
    $best = $null; $bestScore = -999
    foreach ($c in $cands) {
        $cbn = $c.BaseName.ToLower()
        if ([regex]::IsMatch($cbn, $helperNameRx)) { continue }
        if ([regex]::IsMatch($cbn, $badNameRx)) { continue }
        $score = 0
        foreach ($tk in $tokens) {
            if ($cbn.Contains($tk)) { $score += 50 }
        }
        if ($score -eq 0) { continue }
        $parent = Split-Path -Parent $c.FullName
        if ($parent.TrimEnd('\') -eq $loc.TrimEnd('\')) { $score += 20 } else { $score -= 5 }
        $score += [Math]::Min(15, [int]([Math]::Log10([double]$c.Length + 1) * 2))
        if ($score -gt $bestScore) { $bestScore = $score; $best = $c }
    }
    if ($best -and $bestScore -ge 60) {
        $entry.icon = $best.FullName + ',0'
    }
}

foreach ($e in $result.uninstall) { Repair-IconEntry $e }

$json = $result | ConvertTo-Json -Depth 6 -Compress
[System.IO.File]::WriteAllText($OutPath, $json, (New-Object System.Text.UTF8Encoding($false)))
