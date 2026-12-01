[CmdletBinding()]
param([Parameter(Mandatory=$true)][string]$AppDirectory,
      [string]$ManifestPath,
      [string]$ManifestSha256,
      [ValidateSet('preflight','configure','uninstall')][string]$Stage)
$ErrorActionPreference = 'Stop'
# When launched from PowerShell 7 the inherited PSModulePath hides Windows PowerShell 5.1's own modules.
$env:PSModulePath = @(
    (Join-Path $env:ProgramFiles 'WindowsPowerShell\Modules'),
    (Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\Modules')
) -join ';'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$script:LogFile = Join-Path ([IO.Path]::GetTempPath()) 'AIK3-setup.log'
function Write-AIK3Log([string]$Message) {
    Write-Output $Message
    try { [IO.File]::AppendAllText($script:LogFile, ('[{0}] {1}: {2}' -f (Get-Date -Format s), $Stage, $Message) + [Environment]::NewLine, [Text.UTF8Encoding]::new($false)) } catch {}
}
try {
    Write-AIK3Log ('start; dir=' + $AppDirectory + '; ps=' + $PSVersionTable.PSVersion + '; arch=' + $env:PROCESSOR_ARCHITECTURE)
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
    # Any process started from the app folder (the app itself, its engine, or an older AIK3 build)
    # is ours: close it so its files can be replaced. Nothing outside the folder is touched.
    function Get-AIK3Running {
        @(Get-CimInstance Win32_Process | Where-Object {
            $_.ExecutablePath -and $_.ExecutablePath.StartsWith($AppDirectory + '\', [StringComparison]::OrdinalIgnoreCase) -and
            $_.Name -notlike 'uninstall*' -and $_.ProcessId -ne $PID
        })
    }
    $running = Get-AIK3Running
    if ($running.Count -gt 0) {
        Write-AIK3Log ('closing running app processes: ' + (($running | ForEach-Object { $_.Name + '#' + $_.ProcessId }) -join ', '))
        $running | ForEach-Object { try { Stop-Process -Id $_.ProcessId -Force -ErrorAction Stop } catch {} }
        for ($i = 0; $i -lt 10 -and (Get-AIK3Running).Count -gt 0; $i++) { Start-Sleep -Milliseconds 500 }
        $running = Get-AIK3Running
    }

    if ($Stage -eq 'preflight') {
        if ($AppDirectory.Length -gt 150) { throw 'اختر مسار تثبيت أقصر.' }
        Test-AIK3Destination $AppDirectory
        if ($running.Count -gt 0) { throw ('تعذر إغلاق تطبيق ك3 العامل حاليًا (' + (($running | ForEach-Object { $_.Name }) -join '، ') + '). أعد تشغيل الجهاز ثم شغّل المثبّت.') }
        $drive = [IO.DriveInfo]::new([IO.Path]::GetPathRoot($AppDirectory))
        if ($drive.AvailableFreeSpace -lt 3GB) { throw 'المساحة الحرة غير كافية؛ يلزم 3 جيجابايت على الأقل.' }
        $null = New-Item -ItemType Directory -Path $AppDirectory -Force
        [IO.File]::WriteAllText((Join-Path $AppDirectory '.aik3-managed-install'),'AIK3 managed installation v1')
        Write-AIK3Log 'AIK3_PREFLIGHT_OK'
        exit 0
    }

    $manifest = Read-AIK3Manifest $ManifestPath $ManifestSha256
    $marker = Join-Path $AppDirectory '.aik3-managed-install'
    if (-not (Test-Path -LiteralPath $marker -PathType Leaf) -or [IO.File]::ReadAllText($marker).Trim() -cne 'AIK3 managed installation v1') {
        throw 'مجلد التطبيق لا يحمل علامة التثبيت المعروفة؛ لم تتغير ملفاته.'
    }

    if ($Stage -eq 'uninstall') {
        $kept = @(Remove-AIK3OwnedFiles $AppDirectory $manifest)
        foreach ($spec in Get-AIK3FirewallRules $AppDirectory) {
            $rule = Get-NetFirewallRule -Name $spec.Name -ErrorAction SilentlyContinue
            if ($rule -and ($rule | Get-NetFirewallApplicationFilter).Program -ieq $spec.Program -and $rule.Action -eq 'Block') {
                $rule | Remove-NetFirewallRule
            }
        }
        Write-AIK3Log ('AIK3_UNINSTALL_OK; modified files retained: ' + $kept.Count)
        exit 0
    }

    # ---------------- configure
    if ($running.Count -gt 0) { throw ('تعذر إغلاق تطبيق ك3 العامل حاليًا (' + (($running | ForEach-Object { $_.Name }) -join '، ') + '). أعد تشغيل الجهاز ثم شغّل المثبّت.') }
    Test-AIK3InstalledFiles $AppDirectory $manifest
    Write-AIK3Log 'AIK3_FILES_OK'
    $python = Join-Path $AppDirectory 'Python\python.exe'
    # native stderr must not turn into a terminating error in Windows PowerShell 5.1
    $ErrorActionPreference = 'Continue'
    $probe = & $python -B -E -s -X utf8 -c "import sys,struct,sqlite3,pymupdf,docx,pptx,openpyxl,PIL,arabic_reshaper,bidi; assert sys.version_info[:2]==(3,12) and struct.calcsize('P')==8; c=sqlite3.connect(':memory:'); c.execute('create virtual table t using fts5(x)'); print('AIK3_RUNTIME_OK')" 2>&1 | ForEach-Object { "$_" }
    $probeCode = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    if ($probeCode -ne 0 -or ($probe -join "`n") -notmatch 'AIK3_RUNTIME_OK') { throw ("لم تجتز بيئة التشغيل المحلية فحص المكتبات.`n" + ($probe -join "`n")) }
    Write-AIK3Log 'AIK3_RUNTIME_OK'
    $avx2 = $false
    try { $avx2 = Test-AIK3Avx2 } catch { $avx2 = $false }
    $engineName = if ($avx2) { 'llama-server.exe' } else { 'llama-server-avx.exe' }
    Write-AIK3Log ('engine: ' + $engineName + '; avx2=' + $avx2)
    $null = Test-AIK3EngineVersion -Executable (Join-Path $AppDirectory ('runtime\llama\' + $engineName))
    Write-AIK3Log 'AIK3_ENGINE_OK'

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
        Write-AIK3Log 'AIK3_FIREWALL_OK'
    } else {
        Write-AIK3Log 'AIK3_FIREWALL_SKIPPED'
    }
    Write-AIK3Log 'AIK3_SETUP_OK'
    exit 0
} catch {
    # the installer window shows this line and its own error dialog
    Write-AIK3Log ('ERROR: ' + $_.Exception.Message)
    # one line, UTF-16LE without BOM, for the installer's error dialog
    try {
        $flat = ($_.Exception.Message -replace '\s*[\r\n]+\s*', ' — ')
        [IO.File]::WriteAllText((Join-Path $PSScriptRoot 'error.txt'), $flat, [Text.UnicodeEncoding]::new($false, $false))
    } catch {}
    Write-AIK3Log ('AT: ' + $_.InvocationInfo.PositionMessage)
    exit 1
}
