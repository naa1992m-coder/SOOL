"""Windows integration through built-in components only (PowerShell, WIA, Windows OCR).

Nothing here needs internet or extra installs. On non-Windows systems the functions
degrade gracefully so the rest of the app keeps working.
"""
import base64
import json
import os
import string
import subprocess
import sys
import time
from pathlib import Path

from . import config

CREATE_NO_WINDOW = 0x08000000


def _powershell(script: str, timeout: int = 600, sta: bool = False) -> subprocess.CompletedProcess:
    exe = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    encoded = base64.b64encode(("$ErrorActionPreference='Stop'\n[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)\n" + script)
                               .encode("utf-16-le")).decode()
    args = [exe, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass"]
    if sta:
        args.append("-STA")
    args += ["-EncodedCommand", encoded]
    return subprocess.run(args, capture_output=True, timeout=timeout, creationflags=CREATE_NO_WINDOW)


def _decode(b: bytes) -> str:
    return b.decode("utf-8", "replace").strip()


def _ps_quote(s: str) -> str:
    return "'" + str(s).replace("'", "''") + "'"


# ------------------------------------------------------------------ drives & files
DRIVE_TYPES = {0: "غير معروف", 1: "غير صالح", 2: "قرص قابل للإزالة (USB)", 3: "قرص صلب", 4: "قرص شبكة", 5: "قرص مضغوط", 6: "قرص ذاكرة"}


def list_drives() -> list[dict]:
    out = []
    if config.IS_WINDOWS:
        import ctypes
        mask = ctypes.windll.kernel32.GetLogicalDrives()
        for i, letter in enumerate(string.ascii_uppercase):
            if not mask & (1 << i):
                continue
            root = f"{letter}:\\"
            dtype = ctypes.windll.kernel32.GetDriveTypeW(ctypes.c_wchar_p(root))
            label_buf = ctypes.create_unicode_buffer(261)
            ctypes.windll.kernel32.GetVolumeInformationW(ctypes.c_wchar_p(root), label_buf, 261, None, None, None, None, 0)
            free = ctypes.c_ulonglong(0)
            total = ctypes.c_ulonglong(0)
            ok = ctypes.windll.kernel32.GetDiskFreeSpaceExW(ctypes.c_wchar_p(root), None, ctypes.byref(total), ctypes.byref(free))
            out.append({"path": root, "label": label_buf.value, "type": DRIVE_TYPES.get(dtype, ""),
                        "removable": dtype == 2, "total": total.value if ok else 0, "free": free.value if ok else 0,
                        "ready": bool(ok)})
    else:
        out.append({"path": "/", "label": "النظام", "type": "قرص صلب", "removable": False, "total": 0, "free": 0, "ready": True})
        for base in ("/media", "/mnt", str(Path.home())):
            if os.path.isdir(base):
                out.append({"path": base, "label": os.path.basename(base) or base, "type": "مجلد", "removable": base != str(Path.home()),
                            "total": 0, "free": 0, "ready": True})
    home = Path.home()
    for name, label in (("Desktop", "سطح المكتب"), ("Documents", "المستندات"), ("Downloads", "التنزيلات"), ("Pictures", "الصور")):
        p = home / name
        if p.is_dir():
            out.append({"path": str(p), "label": label, "type": "مجلد خاص", "removable": False, "total": 0, "free": 0, "ready": True})
    return out


def list_dir(path: str) -> dict:
    p = Path(path)
    if not p.is_dir():
        raise FileNotFoundError("المجلد غير موجود: %s" % path)
    entries = []
    try:
        it = list(os.scandir(p))
    except PermissionError:
        raise PermissionError("لا توجد صلاحية لقراءة هذا المجلد.")
    for e in it:
        if e.name.startswith(("$", ".")) or e.name in ("System Volume Information",):
            continue
        try:
            is_dir = e.is_dir()
            size = 0 if is_dir else e.stat().st_size
            mtime = e.stat().st_mtime
        except OSError:
            continue
        entries.append({"name": e.name, "path": e.path, "dir": is_dir, "size": size, "mtime": mtime,
                        "ext": "" if is_dir else Path(e.name).suffix.lower()})
    entries.sort(key=lambda x: (not x["dir"], x["name"].lower()))
    parent = str(p.parent) if p.parent != p else ""
    return {"path": str(p), "parent": parent, "entries": entries[:2000]}


def open_path(path: str) -> None:
    if config.IS_WINDOWS:
        os.startfile(path)  # noqa: S606 - opens with the user's default app
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def reveal(path: str) -> None:
    if config.IS_WINDOWS:
        subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
    else:
        open_path(str(Path(path).parent))


_PICK_KINDS = {
    "docs": ("اختر ملفات لإضافتها إلى المكتبة",
             "كل الملفات المدعومة|*.pdf;*.docx;*.doc;*.pptx;*.xlsx;*.xlsm;*.csv;*.txt;*.md;*.json;*.html;*.htm;*.png;*.jpg;*.jpeg;*.bmp;*.tif;*.tiff;*.gif;*.webp|كل الملفات|*.*"),
    "model": ("اختر ملف النموذج (.gguf)", "نماذج GGUF|*.gguf|كل الملفات|*.*"),
    "backup": ("اختر ملف النسخة الاحتياطية", "نسخ ك3 الاحتياطية|*.zip;*.aik3backup|كل الملفات|*.*"),
}


def pick_files(multi: bool = True, folder: bool = False, kind: str = "docs") -> list[str]:
    """Native Windows open-file / folder dialog."""
    if not config.IS_WINDOWS:
        return []
    if folder:
        script = (
            "Add-Type -AssemblyName System.Windows.Forms\n"
            "$d = New-Object System.Windows.Forms.FolderBrowserDialog\n"
            "$d.Description = 'اختر مجلدًا لاستيراده'\n"
            "$d.ShowNewFolderButton = $false\n"
            "$f = New-Object System.Windows.Forms.Form -Property @{TopMost=$true; ShowInTaskbar=$false}\n"
            "if ($d.ShowDialog($f) -eq 'OK') { $d.SelectedPath }\n")
    else:
        script = (
            "Add-Type -AssemblyName System.Windows.Forms\n"
            "$d = New-Object System.Windows.Forms.OpenFileDialog\n"
            "$d.Title = '%s'\n"
            "$d.Multiselect = %s\n"
            "$d.Filter = '%s'\n"
            "$f = New-Object System.Windows.Forms.Form -Property @{TopMost=$true; ShowInTaskbar=$false}\n"
            "if ($d.ShowDialog($f) -eq 'OK') { $d.FileNames -join \"`n\" }\n") % (
                _PICK_KINDS.get(kind, _PICK_KINDS["docs"])[0], "$true" if multi else "$false",
                _PICK_KINDS.get(kind, _PICK_KINDS["docs"])[1])
    r = _powershell(script, timeout=3600, sta=True)
    return [line for line in _decode(r.stdout).splitlines() if line.strip()]


# ------------------------------------------------------------------ scanner / camera (WIA)
WIA_FORMAT_PNG = "{B96B3CAF-0728-11D3-9D7B-0000F81EF32E}"
WIA_FORMAT_JPEG = "{B96B3CAE-0728-11D3-9D7B-0000F81EF32E}"


def scan(device: str = "scanner", color: str = "color") -> str:
    """Opens the standard Windows scan dialog (WIA) and returns the saved image path.

    device: 'scanner' | 'camera' | 'any'.  color: 'color' | 'gray' | 'bw'.
    """
    if not config.IS_WINDOWS:
        raise RuntimeError("المسح الضوئي متاح على ويندوز فقط.")
    config.ensure_dirs()
    out = config.SCANS_DIR / ("scan-%s.png" % time.strftime("%Y%m%d-%H%M%S"))
    dev_type = {"scanner": 1, "camera": 2, "any": 0}.get(device, 1)
    intent = {"color": 1, "gray": 2, "bw": 4}.get(color, 1)
    script = f"""
$dlg = New-Object -ComObject WIA.CommonDialog
try {{
  $img = $dlg.ShowAcquireImage({dev_type}, {intent}, 131072, '{WIA_FORMAT_PNG}', $true, $true, $false)
}} catch {{
  $msg = $_.Exception.Message
  if ($msg -match '0x80210015') {{ Write-Output 'ERR:NODEVICE'; exit 0 }}
  Write-Output ('ERR:' + $msg); exit 0
}}
if ($img -eq $null) {{ Write-Output 'ERR:CANCEL'; exit 0 }}
if ($img.FormatID -ne '{WIA_FORMAT_PNG}') {{
  $ip = New-Object -ComObject WIA.ImageProcess
  $ip.Filters.Add($ip.FilterInfos.Item('Convert').FilterID)
  $ip.Filters.Item(1).Properties.Item('FormatID').Value = '{WIA_FORMAT_PNG}'
  $img = $ip.Apply($img)
}}
$img.SaveFile({_ps_quote(out)})
Write-Output 'OK'
"""
    r = _powershell(script, timeout=1800, sta=True)
    res = _decode(r.stdout)
    if res.endswith("OK") and out.exists():
        return str(out)
    if "NODEVICE" in res:
        raise RuntimeError("لم يُعثر على ماسح ضوئي أو جهاز تصوير متصل. تأكد من توصيله وتثبيت تعريفه.")
    if "CANCEL" in res or not res:
        raise RuntimeError("أُلغيت عملية المسح.")
    raise RuntimeError("تعذر المسح: " + res.replace("ERR:", "") + _decode(r.stderr)[:300])


def list_wia_devices() -> list[dict]:
    if not config.IS_WINDOWS:
        return []
    script = """
$m = New-Object -ComObject WIA.DeviceManager
$out = @()
foreach ($d in $m.DeviceInfos) {
  $t = switch ($d.Type) { 1 {'scanner'} 2 {'camera'} 3 {'video'} default {'other'} }
  $out += [pscustomobject]@{ name = $d.Properties.Item('Name').Value; type = $t }
}
$out | ConvertTo-Json -Compress
"""
    try:
        r = _powershell(script, timeout=60)
        txt = _decode(r.stdout)
        if not txt:
            return []
        data = json.loads(txt)
        return data if isinstance(data, list) else [data]
    except Exception:
        return []


# ------------------------------------------------------------------ OCR (Windows.Media.Ocr)
_OCR_SCRIPT = r"""
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType = WindowsRuntime]
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
  $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($op, [Type]$t) { $task = $asTaskGeneric.MakeGenericMethod($t).Invoke($null, @($op)); $task.Wait(-1) | Out-Null; $task.Result }
$langs = [Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages | ForEach-Object { $_.LanguageTag }
if ($env:AIK3_OCR_LIST -eq '1') { $langs -join ','; exit 0 }
$want = $env:AIK3_OCR_LANG
$engine = $null
foreach ($tag in @($want, 'ar-SA', 'ar', 'en-US')) {
  if ($tag -and ($langs -contains $tag)) { $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage([Windows.Globalization.Language]::new($tag)); break }
}
if ($engine -eq $null) { $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages() }
if ($engine -eq $null) { Write-Output 'ERR:NOENGINE'; exit 0 }
$results = @()
foreach ($p in ($env:AIK3_OCR_FILES -split '\|')) {
  $file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($p)) ([Windows.Storage.StorageFile])
  $stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
  $decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
  $bmp = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
  $res = Await ($engine.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult])
  $lines = $res.Lines | ForEach-Object { $_.Text }
  $results += ($lines -join "`n")
  $stream.Dispose()
}
'LANG:' + $engine.RecognizerLanguage.LanguageTag
$results -join "`n<<<PAGE>>>`n"
"""


def ocr_languages() -> list[str]:
    if not config.IS_WINDOWS:
        return []
    env = dict(os.environ, AIK3_OCR_LIST="1")
    try:
        r = _run_ocr(env, timeout=60)
        return [x for x in _decode(r.stdout).split(",") if x]
    except Exception:
        return []


def _run_ocr(env: dict, timeout: int):
    exe = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    encoded = base64.b64encode(("[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)\n" + _OCR_SCRIPT).encode("utf-16-le")).decode()
    return subprocess.run([exe, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded],
                          capture_output=True, timeout=timeout, env=env, creationflags=CREATE_NO_WINDOW)


def ocr_images(paths: list[str], lang: str = "ar-SA") -> tuple[str, str]:
    """Returns (text, language_used). Raises RuntimeError when OCR is unavailable."""
    if not config.IS_WINDOWS:
        raise RuntimeError("التعرف على النص (OCR) متاح على ويندوز فقط.")
    env = dict(os.environ, AIK3_OCR_FILES="|".join(str(Path(p).resolve()) for p in paths), AIK3_OCR_LANG=lang)
    r = _run_ocr(env, timeout=120 + 60 * len(paths))
    out = _decode(r.stdout)
    if "ERR:NOENGINE" in out or not out:
        raise RuntimeError("لا توجد حزمة تعرّف على النص في ويندوز. ثبّت اللغة العربية من: الإعدادات ← الوقت واللغة ← اللغة ← إضافة لغة (العربية).\n" + _decode(r.stderr)[:300])
    used = ""
    if out.startswith("LANG:"):
        first, _, out = out.partition("\n")
        used = first[5:].strip()
    return out.replace("\n<<<PAGE>>>\n", "\n\n— صفحة —\n\n"), used


def install_arabic_ocr() -> str:
    """Starts an elevated PowerShell that adds the Arabic OCR capability (needs Windows Update access)."""
    if not config.IS_WINDOWS:
        raise RuntimeError("متاح على ويندوز فقط.")
    cmd = ("Get-WindowsCapability -Online | Where-Object Name -like 'Language.OCR~~~ar-SA*' | Add-WindowsCapability -Online; "
           "Write-Host 'تم. أعد تشغيل التطبيق.'; Start-Sleep 5")
    script = "Start-Process powershell -Verb RunAs -ArgumentList '-NoProfile','-Command',%s" % _ps_quote(cmd)
    _powershell(script, timeout=60)
    return "بدأ تثبيت حزمة التعرف على النص العربي في نافذة منفصلة (تحتاج اتصالًا بخدمة Windows Update)."


# ------------------------------------------------------------------ Microsoft Word (conversion with full fidelity)
def word_available() -> bool:
    if not config.IS_WINDOWS:
        return False
    try:
        import winreg
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"Word.Application"))
        return True
    except OSError:
        return False


def word_convert(src: str, dst: str, fmt: str = "docx") -> str:
    """Open any file Word understands (.doc, .rtf, .pdf, .docx) and save it as .docx or .pdf."""
    if not word_available():
        raise RuntimeError("برنامج Microsoft Word غير مثبت على هذا الجهاز.")
    code = "17" if fmt == "pdf" else "16"
    save = ("$d.ExportAsFixedFormat(%s, 17)" % _ps_quote(dst)) if fmt == "pdf" else ("$d.SaveAs2(%s, %s)" % (_ps_quote(dst), code))
    script = f"""
$w = New-Object -ComObject Word.Application
$w.Visible = $false
$w.DisplayAlerts = 0
try {{
  $d = $w.Documents.Open({_ps_quote(src)}, $false, $true, $false)
  {save}
  $d.Close(0)
  Write-Output 'OK'
}} finally {{ $w.Quit() }}
"""
    r = _powershell(script, timeout=300)
    if "OK" not in _decode(r.stdout) or not Path(dst).is_file():
        raise RuntimeError("تعذر التحويل عبر Word: " + (_decode(r.stderr) or _decode(r.stdout))[:300])
    return dst
