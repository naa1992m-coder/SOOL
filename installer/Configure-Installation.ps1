[CmdletBinding()]
param([Parameter(Mandatory=$true)][string]$AppDirectory,
      [string]$ManifestPath,
      [string]$ManifestSha256,
      [ValidateSet('preflight','configure','uninstall')][string]$Stage)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
try {
    . (Join-Path $PSScriptRoot 'Install-Core.ps1')
    $AppDirectory = [IO.Path]::GetFullPath($AppDirectory.TrimEnd('\'))
    $nativeArchitecture = if ($env:PROCESSOR_ARCHITEW6432) { $env:PROCESSOR_ARCHITEW6432 } else { $env:PROCESSOR_ARCHITECTURE }
    if ($nativeArchitecture -ine 'AMD64' -or [Environment]::OSVersion.Version.Build -lt 17763) {
        throw 'يلزم Windows 10 (1809 أو أحدث) أو Windows 11 بنواة x64.'
    }
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = [Security.Principal.WindowsPrincipal]::new($identity)
    if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw 'شغّل المثبت بصلاحية المسؤول.' }
    foreach ($forbidden in @($env:WINDIR,[IO.Path]::GetPathRoot($AppDirectory),$env:ProgramFiles,$env:ProgramW6432,${env:ProgramFiles(x86)})) {
        if ($forbidden -and ($AppDirectory -ieq $forbidden.TrimEnd('\') -or ($forbidden -ieq $env:WINDIR -and $AppDirectory.StartsWith($forbidden.TrimEnd('\')+'\',[StringComparison]::OrdinalIgnoreCase)))) {
            throw 'اختر مجلد تطبيق مستقلًا للتثبيت (مثل C:\Program Files\AIK3).'
        }
    }
    $running = @(Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe' OR Name='llama-server.exe'" | Where-Object {
        $_.ExecutablePath -and $_.ExecutablePath.StartsWith($AppDirectory + '\', [StringComparison]::OrdinalIgnoreCase)
    })

    if ($Stage -eq 'preflight') {
        if ($AppDirectory.Length -gt 150) { throw 'اختر مسار تثبيت أقصر.' }
        Test-AIK3Destination $AppDirectory
        if ($running.Count -gt 0) { throw 'أغلق تطبيق ك3 قبل متابعة التثبيت.' }
        $drive = [IO.DriveInfo]::new([IO.Path]::GetPathRoot($AppDirectory))
        if ($drive.AvailableFreeSpace -lt 3GB) { throw 'المساحة الحرة غير كافية؛ يلزم 3 جيجابايت على الأقل.' }
        $null = New-Item -ItemType Directory -Path $AppDirectory -Force
        [IO.File]::WriteAllText((Join-Path $AppDirectory '.aik3-managed-install'),'AIK3 managed installation v1')
        Write-Output 'AIK3_PREFLIGHT_OK'
        exit 0
    }

    $manifest = Read-AIK3Manifest $ManifestPath $ManifestSha256
    $marker = Join-Path $AppDirectory '.aik3-managed-install'
    if (-not (Test-Path -LiteralPath $marker -PathType Leaf) -or [IO.File]::ReadAllText($marker).Trim() -cne 'AIK3 managed installation v1') {
        throw 'مجلد التطبيق لا يحمل علامة التثبيت المعروفة؛ لم تتغير ملفاته.'
    }

    if ($Stage -eq 'uninstall') {
        if ($running.Count -gt 0) {
            $running | ForEach-Object { try { Stop-Process -Id $_.ProcessId -Force } catch {} }
            Start-Sleep -Seconds 2
        }
        $kept = @(Remove-AIK3OwnedFiles $AppDirectory $manifest)
        foreach ($spec in Get-AIK3FirewallRules $AppDirectory) {
            $rule = Get-NetFirewallRule -Name $spec.Name -ErrorAction SilentlyContinue
            if ($rule -and ($rule | Get-NetFirewallApplicationFilter).Program -ieq $spec.Program -and $rule.Action -eq 'Block') {
                $rule | Remove-NetFirewallRule
            }
        }
        Write-Output ('AIK3_UNINSTALL_OK; modified files retained: ' + $kept.Count)
        exit 0
    }

    # ---------------- configure
    if ($running.Count -gt 0) { throw 'أغلق تطبيق ك3 قبل إكمال التثبيت.' }
    Test-AIK3InstalledFiles $AppDirectory $manifest
    Write-Output 'AIK3_FILES_OK'
    $python = Join-Path $AppDirectory 'Python\python.exe'
    $probe = & $python -B -E -s -X utf8 -c "import sys,struct,sqlite3,pymupdf,docx,pptx,openpyxl,PIL,arabic_reshaper,bidi; assert sys.version_info[:2]==(3,12) and struct.calcsize('P')==8; c=sqlite3.connect(':memory:'); c.execute('create virtual table t using fts5(x)'); print('AIK3_RUNTIME_OK')" 2>&1
    if ($LASTEXITCODE -ne 0 -or ($probe -join "`n") -notmatch 'AIK3_RUNTIME_OK') { throw ("لم تجتز بيئة التشغيل المحلية فحص المكتبات.`n" + ($probe -join "`n")) }
    Write-Output 'AIK3_RUNTIME_OK'
    $engine = Join-Path $AppDirectory 'runtime\llama\llama-server.exe'
    $null = Test-AIK3EngineVersion -Executable $engine
    Write-Output 'AIK3_ENGINE_OK'

    # Offline isolation: block the app's processes from reaching any address except loopback.
    $fwOk = $false
    try {
        $svc = Get-Service MpsSvc -ErrorAction Stop
        $fwOk = ($svc.Status -eq 'Running')
    } catch { $fwOk = $false }
    if ($fwOk) {
        foreach ($spec in Get-AIK3FirewallRules $AppDirectory) {
            $rule = Get-NetFirewallRule -Name $spec.Name -ErrorAction SilentlyContinue
            if ($rule) { $rule | Remove-NetFirewallRule }
            $null = New-NetFirewallRule -Name $spec.Name -DisplayName $spec.Name -Group 'AIK3 Offline' -Program $spec.Program `
                -Direction $spec.Direction -Action Block -Profile Any -Enabled True -RemoteAddress $script:AIK3RemoteRanges
        }
        Write-Output 'AIK3_FIREWALL_OK'
    } else {
        Write-Output 'AIK3_FIREWALL_SKIPPED'
    }
    Write-Output 'AIK3_SETUP_OK'
    exit 0
} catch {
    # the installer window shows this line and its own error dialog
    Write-Output ('ERROR: ' + $_.Exception.Message)
    exit 1
}
