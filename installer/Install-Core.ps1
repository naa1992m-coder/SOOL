function Get-AIK3Sha256 {
    param([string]$Path)
    $stream = [IO.File]::OpenRead($Path)
    try {
        $sha = [Security.Cryptography.SHA256]::Create()
        try { return ([BitConverter]::ToString($sha.ComputeHash($stream))).Replace('-','') }
        finally { $sha.Dispose() }
    } finally { $stream.Dispose() }
}

function Read-AIK3Manifest {
    param([string]$Path,[string]$ExpectedHash)
    if ($ExpectedHash -notmatch '\A[0-9a-fA-F]{64}\z' -or (Get-AIK3Sha256 $Path) -ine $ExpectedHash) {
        throw 'فشل التحقق من ملف وصف حزمة التطبيق.'
    }
    $manifest = [IO.File]::ReadAllText($Path) | ConvertFrom-Json
    if ($manifest.product -cne 'AIK3' -or @($manifest.files).Count -eq 0) {
        throw 'هوية حزمة التطبيق غير صحيحة.'
    }
    $names = [Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
    foreach ($file in $manifest.files) {
        if (-not $file.path -or $file.path -match '[:\\]' -or $file.path.StartsWith('/') -or
            @($file.path.Split('/') | Where-Object { $_ -in @('','..','.') }).Count -gt 0 -or
            -not $names.Add($file.path) -or $file.sha256 -notmatch '\A[0-9a-fA-F]{64}\z' -or $file.size -lt 0) {
            throw 'مسار أو بصمة غير صالحة داخل وصف الحزمة.'
        }
    }
    return $manifest
}

function Test-AIK3EngineVersion {
    [CmdletBinding()]
    param([Parameter(Mandatory=$true)][string]$Executable,
          [string]$Arguments='--version',
          [int]$TimeoutMilliseconds=60000)
    if (-not (Test-Path -LiteralPath $Executable -PathType Leaf)) { throw ('لم يُعثر على محرك النموذج: '+$Executable) }
    $info=[Diagnostics.ProcessStartInfo]::new()
    $info.FileName=[IO.Path]::GetFullPath($Executable)
    $info.Arguments=$Arguments
    $info.WorkingDirectory=[IO.Path]::GetDirectoryName($info.FileName)
    $info.UseShellExecute=$false
    $info.CreateNoWindow=$true
    $info.RedirectStandardOutput=$true
    $info.RedirectStandardError=$true
    $process=[Diagnostics.Process]::new()
    $process.StartInfo=$info
    try {
        if (-not $process.Start()) { throw 'تعذر تشغيل فحص محرك النموذج.' }
        # llama-server prints --version to stderr; drain both streams concurrently.
        $stdoutTask=$process.StandardOutput.ReadToEndAsync()
        $stderrTask=$process.StandardError.ReadToEndAsync()
        if (-not $process.WaitForExit($TimeoutMilliseconds)) {
            try {$process.Kill();$process.WaitForExit()} catch {}
            throw ('انتهت مهلة فحص محرك النموذج بعد '+$TimeoutMilliseconds+' ms.')
        }
        $stdout=$stdoutTask.GetAwaiter().GetResult()
        $stderr=$stderrTask.GetAwaiter().GetResult()
        $code=$process.ExitCode
        $combined=$stdout+"`n"+$stderr
        $detail=$combined.Trim()
        if ($detail.Length -gt 1800) {$detail=$detail.Substring($detail.Length-1800)}
        $hex=[BitConverter]::ToUInt32([BitConverter]::GetBytes([int]$code),0).ToString('X8')
        if ($code -ne 0) { throw ('فشل فحص محرك النموذج: exit '+$code+' (0x'+$hex+").`n"+$detail) }
        if ($combined -notmatch '(?i)version') {
            throw ("لم يُبلغ محرك النموذج عن رقم إصداره.`n"+$detail)
        }
        return [pscustomobject]@{ExitCode=$code;StdOut=$stdout;StdErr=$stderr;WorkingDirectory=$info.WorkingDirectory}
    } finally {$process.Dispose()}
}

function Test-AIK3Avx2 {
    if (-not ('AIK3Native.Cpu' -as [type])) {
        Add-Type -Namespace 'AIK3Native' -Name 'Cpu' -MemberDefinition '[DllImport("kernel32.dll")] public static extern bool IsProcessorFeaturePresent(uint feature);'
    }
    return [AIK3Native.Cpu]::IsProcessorFeaturePresent(40)   # PF_AVX2_INSTRUCTIONS_AVAILABLE
}

function Assert-AIK3PlainPath {
    param([string]$Path)
    $current = [IO.Path]::GetFullPath($Path)
    while ($current) {
        if (Test-Path -LiteralPath $current) {
            if (((Get-Item -LiteralPath $current -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
                throw 'لا يمكن تثبيت التطبيق عبر رابط أو وصلة مجلد.'
            }
        }
        $parent = [IO.Path]::GetDirectoryName($current)
        if ($parent -eq $current) { break }
        $current = $parent
    }
}

function Test-AIK3Destination {
    param([string]$Directory)
    Assert-AIK3PlainPath $Directory
    if (-not (Test-Path -LiteralPath $Directory)) { return }
    if (-not (Test-Path -LiteralPath $Directory -PathType Container)) { throw 'مسار التثبيت ليس مجلدًا.' }
    if (@(Get-ChildItem -LiteralPath $Directory -Force).Count -eq 0) { return }
    $marker = Join-Path $Directory '.aik3-managed-install'
    if (-not (Test-Path -LiteralPath $marker -PathType Leaf) -or [IO.File]::ReadAllText($marker).Trim() -cne 'AIK3 managed installation v1') {
        throw 'المجلد المختار يحتوي ملفات غير تابعة للتطبيق. اختر مجلدًا جديدًا.'
    }
}

function Test-AIK3InstalledFiles {
    param([string]$Directory,$Manifest)
    foreach ($file in $Manifest.files) {
        $path = Join-Path $Directory $file.path
        Assert-AIK3PlainPath $path
        if (-not (Test-Path -LiteralPath $path -PathType Leaf) -or
            (Get-Item -LiteralPath $path -Force).Length -ne $file.size -or
            (Get-AIK3Sha256 $path) -ine $file.sha256) {
            throw ('ملف تثبيت ناقص أو مختلف: ' + $file.path)
        }
    }
}

# Remote ranges that cover every address except loopback (127.0.0.0/8 and ::1),
# so the app can still talk to its own local engine while the internet is blocked.
$script:AIK3RemoteRanges = @('0.0.0.0-126.255.255.255','128.0.0.0-255.255.255.255','::','::2-ffff:ffff:ffff:ffff:ffff:ffff:ffff:ffff')

function Get-AIK3FirewallRules {
    param([string]$Directory)
    $sha = [Security.Cryptography.SHA256]::Create()
    try { $id = [BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes([IO.Path]::GetFullPath($Directory).ToLowerInvariant()))).Replace('-','').Substring(0,12) }
    finally { $sha.Dispose() }
    foreach ($program in @(@('Python','Python/python.exe'),@('PythonW','Python/pythonw.exe'),@('Model','runtime/llama/llama-server.exe'),@('ModelAvx','runtime/llama/llama-server-avx.exe'),@('Voice','runtime/whisper/whisper-cli.exe'),@('VoiceAvx','runtime/whisper/whisper-cli-avx.exe'),@('Ocr','runtime/tesseract/tesseract.exe'))) {
        foreach ($direction in @('Inbound','Outbound')) {
            [pscustomobject]@{Name=('AIK3-'+$id+'-'+$program[0]+'-'+$direction);Program=(Join-Path $Directory $program[1]);Direction=$direction}
        }
    }
}

function Remove-AIK3OwnedFiles {
    param([string]$Directory,$Manifest)
    Assert-AIK3PlainPath $Directory
    $kept = @()
    $directories = [Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
    foreach ($file in $Manifest.files) {
        $path = Join-Path $Directory $file.path
        Assert-AIK3PlainPath $path
        if (Test-Path -LiteralPath $path -PathType Leaf) {
            if ((Get-Item -LiteralPath $path -Force).Length -eq $file.size) { Remove-Item -LiteralPath $path -Force }
            else { $kept += $file.path }
        }
        $parent = [IO.Path]::GetDirectoryName($path)
        while ($parent -and $parent -ne [IO.Path]::GetFullPath($Directory)) {
            $null = $directories.Add($parent)
            $parent = [IO.Path]::GetDirectoryName($parent)
        }
    }
    foreach ($path in @($directories | Sort-Object Length -Descending)) {
        if ((Test-Path -LiteralPath $path -PathType Container)) {
            # remove Python bytecode caches created at runtime
            Get-ChildItem -LiteralPath $path -Directory -Filter '__pycache__' -Force -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
            if (@(Get-ChildItem -LiteralPath $path -Force).Count -eq 0) { Remove-Item -LiteralPath $path -Force }
        }
    }
    return $kept
}
