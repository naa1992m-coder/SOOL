; ك3 — single-file Windows installer (NSIS 3, Unicode)
; Built by installer/build.sh which defines STAGE, OUTFILE, VERSION, MANIFEST_SHA and MODEL_FILE.

Unicode true
ManifestDPIAware true
SetCompressor /FINAL lzma
; The program starts without elevation so the portable copy works on any account; choosing the
; full installation relaunches the setup elevated (UAC).
RequestExecutionLevel user

!include MUI2.nsh
!include LogicLib.nsh
!include x64.nsh
!include nsDialogs.nsh
!include FileFunc.nsh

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
!define MUI_WELCOMEPAGE_TEXT "سيثبّت هذا المعالج تطبيق «ك3» — مكتبة ومرجع ومساعد ذكي يعمل بالكامل على جهازك دون إنترنت.$\r$\n$\r$\nيتضمن: النموذج الذكي، صياغة الخطابات والمعاملات، إدخال البيانات، Word وPowerPoint وExcel، أدوات الصور، المسح الضوئي والاستيراد من الأقراص.$\r$\n$\r$\nيمكنك تثبيته على الجهاز أو إنشاء نسخة محمولة تعمل من الفلاشة.$\r$\n$\r$\nالمساحة المطلوبة: حوالي 2.5 جيجابايت. الذاكرة المقترحة: 8 جيجابايت أو أكثر.$\r$\n$\r$\n© 2026 ناصر مشيخي — جميع الحقوق محفوظة."
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_TEXT "تشغيل ك3 الآن"
!define MUI_FINISHPAGE_RUN_FUNCTION LaunchApp

Var DirText
!insertmacro MUI_PAGE_WELCOME
Page custom ModePage ModePageLeave
!define MUI_PAGE_CUSTOMFUNCTION_PRE DirPre
!define MUI_DIRECTORYPAGE_TEXT_TOP "$DirText"
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Arabic"

Var PS
Var Mode        ; "install" or "portable"
Var ModeFixed   ; 1 when chosen on the command line (/INSTALL, /PORTABLE)
Var RadioInstall
Var RadioPortable

Function IsAdmin
  ; pushes 1 when this setup process runs elevated
  UserInfo::GetAccountType
  Pop $0
  ${If} $0 == "Admin"
    Push 1
  ${Else}
    Push 0
  ${EndIf}
FunctionEnd

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "يتطلب ك3 نظام Windows 10 أو 11 بنواة 64-بت." /SD IDOK
    Abort
  ${EndIf}
  SetRegView 64
  StrCpy $Mode "install"
  StrCpy $ModeFixed 0
  ${GetParameters} $R0
  ClearErrors
  ${GetOptions} $R0 "/PORTABLE" $R1
  ${IfNot} ${Errors}
    StrCpy $Mode "portable"
    StrCpy $ModeFixed 1
  ${EndIf}
  ClearErrors
  ${GetOptions} $R0 "/INSTALL" $R1
  ${IfNot} ${Errors}
    StrCpy $ModeFixed 1
  ${EndIf}
  ${If} ${Silent}
    StrCpy $ModeFixed 1
  ${EndIf}
  ${If} $Mode == "portable"
    Call PortableDefaults
  ${ElseIf} $ModeFixed == 1
    Call IsAdmin
    Pop $0
    ${If} $0 != 1
      ${If} ${Silent}
        Abort
      ${EndIf}
      ExecShell "runas" "$EXEPATH" "/INSTALL"
      Quit
    ${EndIf}
  ${EndIf}
FunctionEnd

Function PortableDefaults
  ; keep a /D= folder given on the command line; otherwise next to the setup file (e.g. the USB stick)
  ${If} $INSTDIR == "$PROGRAMFILES64\AIK3"
  ${OrIf} $INSTDIR == ""
    StrCpy $INSTDIR "$EXEDIR\AIK3-Portable"
  ${EndIf}
FunctionEnd

Function ModePage
  ${If} $ModeFixed == 1
    Abort
  ${EndIf}
  !insertmacro MUI_HEADER_TEXT "طريقة الاستخدام" "اختر تثبيت ك3 على هذا الجهاز أو إنشاء نسخة محمولة"
  nsDialogs::Create 1018
  Pop $0
  ${NSD_CreateRadioButton} 0 0 100% 14u "تثبيت على هذا الجهاز (موصى به)"
  Pop $RadioInstall
  ${NSD_CreateLabel} 14u 15u 95% 30u "يُثبَّت في Program Files مع اختصار على سطح المكتب ومنع اتصال المحرك بالإنترنت عبر جدار ويندوز. يتطلب صلاحية المسؤول."
  Pop $0
  ${NSD_CreateRadioButton} 0 52u 100% 14u "نسخة محمولة (فلاشة أو أي مجلد — بدون تثبيت)"
  Pop $RadioPortable
  ${NSD_CreateLabel} 14u 67u 95% 40u "تُنسخ في مجلد تختاره (مثل الفلاشة) وتعمل من الملف AIK3.exe على أي جهاز ويندوز دون صلاحية المسؤول. المكتبة والإعدادات تُحفظ داخل المجلد نفسه وتنتقل معه."
  Pop $0
  ${If} $Mode == "portable"
    ${NSD_Check} $RadioPortable
  ${Else}
    ${NSD_Check} $RadioInstall
  ${EndIf}
  nsDialogs::Show
FunctionEnd

Function ModePageLeave
  ${NSD_GetState} $RadioPortable $0
  ${If} $0 == ${BST_CHECKED}
    StrCpy $Mode "portable"
    Call PortableDefaults
  ${Else}
    StrCpy $Mode "install"
    Call IsAdmin
    Pop $0
    ${If} $0 != 1
      ; relaunch elevated for the full installation
      ExecShell "runas" "$EXEPATH" "/INSTALL"
      Quit
    ${EndIf}
    StrCpy $INSTDIR "$PROGRAMFILES64\AIK3"
  ${EndIf}
FunctionEnd

Function DirPre
  ${If} $Mode == "portable"
    StrCpy $DirText "اختر المجلد الذي ستُنشأ فيه النسخة المحمولة (مثل الفلاشة E:\AIK3-Portable). يُفضّل أن يكون اسم المجلد بالإنجليزية. المساحة المطلوبة نحو 2.5 جيجابايت."
  ${Else}
    StrCpy $DirText "سيُثبَّت ك3 في المجلد التالي."
  ${EndIf}
FunctionEnd

Function un.onInit
  SetRegView 64
FunctionEnd

!macro CopyModels
  DetailPrint "نسخ النموذج الذكي ونموذج التعرف على الصوت (قد يستغرق دقيقة)…"
  SetOutPath "$INSTDIR\models"
  SetCompress off
  File "${STAGE}/models/${MODEL_FILE}"
  !if "${WHISPER_FILE}" != ""
  File "${STAGE}/models/${WHISPER_FILE}"
  !endif
  SetCompress auto
!macroend

Function LaunchApp
  ${If} $Mode == "portable"
    Exec '"$INSTDIR\AIK3.exe"'
  ${Else}
    ; start through Explorer so the app runs as the signed-in user, not elevated
    Exec '"$WINDIR\explorer.exe" "$SMPROGRAMS\ك3\ك3 المساعد الذكي.lnk"'
  ${EndIf}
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
  ; files are stored once in the setup and shared by both modes
  ${If} $Mode != "portable"
    SetShellVarContext all
    StrCpy $PS "$WINDIR\Sysnative\WindowsPowerShell\v1.0\powershell.exe"
    IfFileExists "$PS" +2 0
      StrCpy $PS "$SYSDIR\WindowsPowerShell\v1.0\powershell.exe"
    InitPluginsDir
    SetOutPath "$PLUGINSDIR"
    File "${STAGE}/setup/Install-Core.ps1"
    File "${STAGE}/setup/Configure-Installation.ps1"
    !insertmacro RunStage preflight
  ${Else}
    DetailPrint "إنشاء النسخة المحمولة في: $INSTDIR"
  ${EndIf}

  DetailPrint "نسخ ملفات التطبيق…"
  SetOutPath "$INSTDIR"
  File /r /x models /x setup "${STAGE}/*.*"
  !insertmacro CopyModels
  SetOutPath "$INSTDIR"

  ${If} $Mode == "portable"
    FileOpen $0 "$INSTDIR\portable.txt" w
    FileWrite $0 "AIK3 portable copy: data is kept in the Data folder next to AIK3.exe$\r$\n"
    FileClose $0
    CreateDirectory "$INSTDIR\Data"
    CreateDirectory "$INSTDIR\Output"
    DetailPrint "اكتملت النسخة المحمولة. شغّلها من الملف AIK3.exe"
    Return
  ${EndIf}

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
