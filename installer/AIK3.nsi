; ك3 — single-file Windows installer (NSIS 3, Unicode)
; Built by installer/build.sh which defines STAGE, OUTFILE, VERSION, MANIFEST_SHA and MODEL_FILE.

Unicode true
ManifestDPIAware true
SetCompressor /FINAL lzma
RequestExecutionLevel admin

!include MUI2.nsh
!include LogicLib.nsh
!include x64.nsh

!define APPNAME "ك3 المساعد الذكي"
!define APPKEY "AIK3"
!define UNINSTKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\AIK3"

Name "${APPNAME}"
Caption "${APPNAME} — الإصدار ${VERSION}"
OutFile "${OUTFILE}"
InstallDir "$PROGRAMFILES64\AIK3"
InstallDirRegKey HKLM "Software\AIK3" "InstallDir"
BrandingText "ك3 — © 2026 ناصر مشيخي — جميع الحقوق محفوظة"
VIProductVersion "${VERSION}.0"
VIAddVersionKey /LANG=1025 "ProductName" "AIK3"
VIAddVersionKey /LANG=1025 "FileDescription" "AIK3 Setup"
VIAddVersionKey /LANG=1025 "FileVersion" "${VERSION}"
VIAddVersionKey /LANG=1025 "LegalCopyright" "© 2026 ناصر مشيخي — جميع الحقوق محفوظة"
VIAddVersionKey /LANG=1025 "CompanyName" "ناصر مشيخي"

!define MUI_ICON "${STAGE}/app/web/aik3.ico"
!define MUI_UNICON "${STAGE}/app/web/aik3.ico"
!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TITLE "مرحبًا بك في مثبّت ك3"
!define MUI_WELCOMEPAGE_TEXT "سيثبّت هذا المعالج تطبيق «ك3» — مكتبة ومرجع ومساعد ذكي يعمل بالكامل على جهازك دون إنترنت.$\r$\n$\r$\nيتضمن: النموذج الذكي، صياغة الخطابات والمعاملات، إدخال البيانات، Word وPowerPoint وExcel، أدوات الصور، المسح الضوئي والاستيراد من الأقراص.$\r$\n$\r$\nالمساحة المطلوبة: حوالي 2 جيجابايت. الذاكرة المقترحة: 8 جيجابايت أو أكثر.$\r$\n$\r$\n© 2026 ناصر مشيخي — جميع الحقوق محفوظة."
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_TEXT "تشغيل ك3 الآن"
!define MUI_FINISHPAGE_RUN_FUNCTION LaunchApp

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Arabic"

Var PS

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "يتطلب ك3 نظام Windows 10 أو 11 بنواة 64-بت." /SD IDOK
    Abort
  ${EndIf}
  SetRegView 64
FunctionEnd

Function un.onInit
  SetRegView 64
FunctionEnd

Function LaunchApp
  ; start through Explorer so the app runs as the signed-in user, not elevated
  Exec '"$WINDIR\explorer.exe" "$SMPROGRAMS\ك3\ك3 المساعد الذكي.lnk"'
FunctionEnd

!macro RunStage STAGE_NAME
  DetailPrint "تنفيذ مرحلة: ${STAGE_NAME}"
  Delete "$PLUGINSDIR\error.txt"
  nsExec::ExecToLog '"$PS" -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "$PLUGINSDIR\Configure-Installation.ps1" -AppDirectory "$INSTDIR" -ManifestPath "$INSTDIR\manifest.json" -ManifestSha256 "${MANIFEST_SHA}" -Stage ${STAGE_NAME}'
  Pop $0
  ${If} $0 != 0
    StrCpy $1 ""
    ClearErrors
    FileOpen $2 "$PLUGINSDIR\error.txt" r
    ${IfNot} ${Errors}
      FileReadUTF16LE $2 $1
      FileClose $2
    ${EndIf}
    ${If} $1 == ""
      StrCpy $1 "تعذر تشغيل سكربت التثبيت عبر PowerShell (رمز الخروج: $0). قد يكون محظورًا بسياسة الجهاز أو ببرنامج الحماية."
    ${EndIf}
    DetailPrint "خطأ: $1"
    MessageBox MB_ICONSTOP "تعذر إكمال التثبيت (المرحلة: ${STAGE_NAME}).$\r$\n$\r$\n$1$\r$\n$\r$\nالسجل الكامل: $TEMP\AIK3-setup.log" /SD IDOK
    Abort
  ${EndIf}
!macroend

Section "Install"
  SetShellVarContext all
  StrCpy $PS "$WINDIR\Sysnative\WindowsPowerShell\v1.0\powershell.exe"
  IfFileExists "$PS" +2 0
    StrCpy $PS "$SYSDIR\WindowsPowerShell\v1.0\powershell.exe"

  InitPluginsDir
  SetOutPath "$PLUGINSDIR"
  File "${STAGE}/setup/Install-Core.ps1"
  File "${STAGE}/setup/Configure-Installation.ps1"
  !insertmacro RunStage preflight

  DetailPrint "نسخ ملفات التطبيق…"
  SetOutPath "$INSTDIR"
  File /r /x models /x setup "${STAGE}/*.*"

  DetailPrint "نسخ النموذج الذكي (قد يستغرق دقيقة)…"
  SetOutPath "$INSTDIR\models"
  SetCompress off
  File "${STAGE}/models/${MODEL_FILE}"
  SetCompress auto

  SetOutPath "$INSTDIR"
  DetailPrint "التحقق من الملفات وتهيئة العزل عن الإنترنت…"
  !insertmacro RunStage configure

  ; shortcuts
  CreateDirectory "$SMPROGRAMS\ك3"
  CreateShortcut "$SMPROGRAMS\ك3\ك3 المساعد الذكي.lnk" "$INSTDIR\Python\pythonw.exe" '-B -E -s "$INSTDIR\app\app.py"' "$INSTDIR\app\web\aik3.ico" 0 SW_SHOWNORMAL "" "ك3 — المساعد الذكي والمكتبة"
  CreateShortcut "$SMPROGRAMS\ك3\إزالة ك3.lnk" "$INSTDIR\uninstall.exe"
  CreateShortcut "$DESKTOP\ك3 المساعد الذكي.lnk" "$INSTDIR\Python\pythonw.exe" '-B -E -s "$INSTDIR\app\app.py"' "$INSTDIR\app\web\aik3.ico" 0 SW_SHOWNORMAL "" "ك3 — المساعد الذكي والمكتبة"

  WriteUninstaller "$INSTDIR\uninstall.exe"
  WriteRegStr HKLM "Software\AIK3" "InstallDir" "$INSTDIR"
  WriteRegStr HKLM "${UNINSTKEY}" "DisplayName" "${APPNAME}"
  WriteRegStr HKLM "${UNINSTKEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKLM "${UNINSTKEY}" "Publisher" "ناصر مشيخي"
  WriteRegStr HKLM "${UNINSTKEY}" "DisplayIcon" "$INSTDIR\app\web\aik3.ico"
  WriteRegStr HKLM "${UNINSTKEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKLM "${UNINSTKEY}" "UninstallString" '"$INSTDIR\uninstall.exe"'
  WriteRegDWORD HKLM "${UNINSTKEY}" "NoModify" 1
  WriteRegDWORD HKLM "${UNINSTKEY}" "NoRepair" 1
  WriteRegDWORD HKLM "${UNINSTKEY}" "EstimatedSize" 1900000
  DetailPrint "اكتمل التثبيت."
SectionEnd

Section "Uninstall"
  SetShellVarContext all
  StrCpy $PS "$WINDIR\Sysnative\WindowsPowerShell\v1.0\powershell.exe"
  IfFileExists "$PS" +2 0
    StrCpy $PS "$SYSDIR\WindowsPowerShell\v1.0\powershell.exe"
  InitPluginsDir
  SetOutPath "$PLUGINSDIR"
  File "${STAGE}/setup/Install-Core.ps1"
  File "${STAGE}/setup/Configure-Installation.ps1"
  nsExec::ExecToLog '"$PS" -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "$PLUGINSDIR\Configure-Installation.ps1" -AppDirectory "$INSTDIR" -ManifestPath "$INSTDIR\manifest.json" -ManifestSha256 "${MANIFEST_SHA}" -Stage uninstall'
  Pop $0
  SetOutPath "$TEMP"
  Delete "$DESKTOP\ك3 المساعد الذكي.lnk"
  RMDir /r "$SMPROGRAMS\ك3"
  Delete "$INSTDIR\manifest.json"
  Delete "$INSTDIR\.aik3-managed-install"
  Delete "$INSTDIR\uninstall.exe"
  RMDir "$INSTDIR"
  DeleteRegKey HKLM "${UNINSTKEY}"
  DeleteRegKey HKLM "Software\AIK3"
  MessageBox MB_ICONINFORMATION "أُزيل ك3. بياناتك ومكتبتك محفوظة في مجلد AppData\Local\AIK3 ولم تُحذف." /SD IDOK
SectionEnd
