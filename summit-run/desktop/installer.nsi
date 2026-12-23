; Installs for the current user only, so Windows does not ask for an administrator.
Target amd64-unicode
!include "MUI2.nsh"
Name "Ember Pass"
OutFile "${OUT}"
InstallDir "$LOCALAPPDATA\Programs\Ember Pass"
InstallDirRegKey HKCU "Software\Ember Pass" "InstallDir"
RequestExecutionLevel user
SetCompressor /SOLID lzma
SetCompressorDictSize 64
!define KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\Ember Pass"
!define MUI_ICON "${ICON}"
!define MUI_UNICON "${ICON}"
!define MUI_FINISHPAGE_RUN "$INSTDIR\Ember Pass.exe"
!define MUI_FINISHPAGE_RUN_TEXT "Play Ember Pass now"
VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "Ember Pass"
VIAddVersionKey "FileDescription" "Ember Pass Setup"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" "Ember Pass"
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

; Never install into a folder that already holds something else, because uninstalling clears the folder.
Function .onVerifyInstDir
  IfFileExists "$INSTDIR\Ember Pass.exe" ok
  IfFileExists "$INSTDIR\*.*" 0 ok
  FindFirst $0 $1 "$INSTDIR\*.*"
  loop:
    StrCmp $1 "" empty
    StrCmp $1 "." next
    StrCmp $1 ".." next
    FindClose $0
    Abort
  next:
    FindNext $0 $1
    Goto loop
  empty:
    FindClose $0
  ok:
FunctionEnd

Section
  ClearErrors
  IfFileExists "$INSTDIR\Ember Pass.exe" 0 fresh
  Delete "$INSTDIR\Ember Pass.exe"
  IfErrors 0 fresh
  MessageBox MB_OK|MB_ICONEXCLAMATION "Ember Pass is running. Close it, then run this installer again." /SD IDOK
  Abort
  fresh:
  SetOutPath "$INSTDIR"
  File /r "${SRC}/*.*"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  CreateShortcut "$SMPROGRAMS\Ember Pass.lnk" "$INSTDIR\Ember Pass.exe"
  CreateShortcut "$DESKTOP\Ember Pass.lnk" "$INSTDIR\Ember Pass.exe"
  WriteRegStr HKCU "Software\Ember Pass" "InstallDir" "$INSTDIR"
  WriteRegStr HKCU "${KEY}" "DisplayName" "Ember Pass"
  WriteRegStr HKCU "${KEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${KEY}" "DisplayIcon" "$INSTDIR\Ember Pass.exe"
  WriteRegStr HKCU "${KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKCU "${KEY}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
  WriteRegDWORD HKCU "${KEY}" "EstimatedSize" ${KB}
  WriteRegDWORD HKCU "${KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${KEY}" "NoRepair" 1
SectionEnd

; Best times and settings live in %APPDATA%\Ember Pass and are kept.
Section "Uninstall"
  IfFileExists "$INSTDIR\Ember Pass.exe" 0 done
  RMDir /r "$INSTDIR\locales"
  RMDir /r "$INSTDIR\resources"
  Delete "$INSTDIR\*.*"
  RMDir "$INSTDIR"
  Delete "$SMPROGRAMS\Ember Pass.lnk"
  Delete "$DESKTOP\Ember Pass.lnk"
  DeleteRegKey HKCU "${KEY}"
  DeleteRegKey HKCU "Software\Ember Pass"
  done:
SectionEnd
