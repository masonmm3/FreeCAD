; SPDX-License-Identifier: LGPL-2.1-or-later
; Per-user, side-by-side installer for the focused hover-inference build.
Unicode true
ManifestDPIAware true
RequestExecutionLevel user
SetCompressor /SOLID lzma
SetCompressorDictSize 32
!include MUI2.nsh
!include LogicLib.nsh
!include FileFunc.nsh
!include x64.nsh

!define PRODUCT "FreeCAD Inference"
!define APPKEY "Software\FreeCADInference"
!define UNINSTALLKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\FreeCADInference"
Name "${PRODUCT} 1.1.4.2"
OutFile "${OUTPUT}"
InstallDir "$LOCALAPPDATA\Programs\FreeCAD Inference"
InstallDirRegKey HKCU "${APPKEY}" "InstallLocation"
VIProductVersion "1.1.4.2"
VIAddVersionKey /LANG=1033 "ProductName" "${PRODUCT}"
VIAddVersionKey /LANG=1033 "FileDescription" "FreeCAD with region Pad and Sketcher point inference"
VIAddVersionKey /LANG=1033 "FileVersion" "1.1.4.2"
VIAddVersionKey /LANG=1033 "LegalCopyright" "FreeCAD contributors; LGPL-2.1-or-later"
!define MUI_ICON "..\..\src\Main\icon.ico"
!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TEXT "Install or update FreeCAD Inference with region-based Pad, New Part/Add, and hovered-point alignment in Sketcher.$\r$\n$\r$\nClose FreeCAD Inference before updating. Choose its existing folder to update it.$\r$\n$\r$\nUses your existing FreeCAD 1.1 preferences and user addons."
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_LICENSE "${STAGE}\LICENSE.txt"
!define MUI_PAGE_CUSTOMFUNCTION_LEAVE CheckDestination
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

Var TestInstall

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "This build requires 64-bit Windows."
    Abort
  ${EndIf}
  SetShellVarContext current
  ${GetParameters} $0
  ClearErrors
  ${GetOptions} $0 "/PACKAGE_TEST" $1
  ${IfNot} ${Errors}
    StrCpy $TestInstall "1"
  ${EndIf}
FunctionEnd

Function CheckDestination
  IfFileExists "$INSTDIR\bin\FreeCAD.exe" 0 destination_ok
  ; Only replace an Inference package, never an unrelated FreeCAD installation.
  IfFileExists "$INSTDIR\package-manifest.json" 0 wrong_destination
  ClearErrors
  FileOpen $R0 "$INSTDIR\README.txt" r
  IfErrors wrong_destination
  FileRead $R0 $R1
  FileClose $R0
  StrCpy $R1 $R1 17
  StrCmp $R1 "${PRODUCT}" 0 wrong_destination
  ; Fail before extracting anything if the installed application is running or
  ; the directory cannot be updated by the current user.
  System::Call 'kernel32::CreateFileW(w "$INSTDIR\bin\FreeCAD.exe", i 0xC0000000, i 0, p 0, i 3, i 0, p 0) p .r0'
  StrCmp $0 -1 in_use
  System::Call 'kernel32::CloseHandle(p r0)'
  IfFileExists "$INSTDIR\bin\FreeCADApp.dll" 0 destination_ok
  System::Call 'kernel32::CreateFileW(w "$INSTDIR\bin\FreeCADApp.dll", i 0xC0000000, i 0, p 0, i 3, i 0, p 0) p .r0'
  StrCmp $0 -1 in_use
  System::Call 'kernel32::CloseHandle(p r0)'
  Goto destination_ok
wrong_destination:
  MessageBox MB_OK|MB_ICONSTOP "This folder contains a different FreeCAD installation. Choose your FreeCAD Inference folder or a new folder." /SD IDOK
  SetErrorLevel 2
  Abort
in_use:
  MessageBox MB_OK|MB_ICONSTOP "The existing installation is in use or is not writable. Close FreeCAD Inference and try again, or choose a writable folder." /SD IDOK
  SetErrorLevel 3
  Abort
destination_ok:
FunctionEnd

Section "FreeCAD Inference"
  Call CheckDestination
  SetOutPath "$INSTDIR"
  SetDetailsPrint textonly
  DetailPrint "Installing FreeCAD Inference..."
  File /r "${STAGE}\*.*"
  SetDetailsPrint both
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  ${If} $TestInstall != "1"
    CreateDirectory "$SMPROGRAMS\${PRODUCT}"
    CreateShortcut "$SMPROGRAMS\${PRODUCT}\${PRODUCT}.lnk" "$INSTDIR\bin\FreeCAD.exe"
    CreateShortcut "$SMPROGRAMS\${PRODUCT}\Uninstall.lnk" "$INSTDIR\Uninstall.exe"
    CreateShortcut "$DESKTOP\${PRODUCT}.lnk" "$INSTDIR\bin\FreeCAD.exe"
    WriteRegStr HKCU "${APPKEY}" "InstallLocation" "$INSTDIR"
    WriteRegStr HKCU "${UNINSTALLKEY}" "DisplayName" "${PRODUCT} 1.1.4.2"
    WriteRegStr HKCU "${UNINSTALLKEY}" "DisplayVersion" "1.1.4.2"
    WriteRegStr HKCU "${UNINSTALLKEY}" "Publisher" "masonmm3 / FreeCAD contributors"
    WriteRegStr HKCU "${UNINSTALLKEY}" "InstallLocation" "$INSTDIR"
    WriteRegStr HKCU "${UNINSTALLKEY}" "DisplayIcon" "$INSTDIR\bin\FreeCAD.exe,0"
    WriteRegStr HKCU "${UNINSTALLKEY}" "UninstallString" '$\"$INSTDIR\Uninstall.exe$\"'
    WriteRegStr HKCU "${UNINSTALLKEY}" "QuietUninstallString" '$\"$INSTDIR\Uninstall.exe$\" /S'
    WriteRegDWORD HKCU "${UNINSTALLKEY}" "NoModify" 1
    WriteRegDWORD HKCU "${UNINSTALLKEY}" "NoRepair" 1
    WriteRegDWORD HKCU "${UNINSTALLKEY}" "EstimatedSize" ${SIZE_KB}
  ${EndIf}
SectionEnd

Section "Uninstall"
  SetShellVarContext current
  ReadRegStr $0 HKCU "${APPKEY}" "InstallLocation"
  ${If} $0 == $INSTDIR
    Delete "$SMPROGRAMS\${PRODUCT}\${PRODUCT}.lnk"
    Delete "$SMPROGRAMS\${PRODUCT}\Uninstall.lnk"
    RMDir "$SMPROGRAMS\${PRODUCT}"
    Delete "$DESKTOP\${PRODUCT}.lnk"
    DeleteRegKey HKCU "${UNINSTALLKEY}"
    DeleteRegKey HKCU "${APPKEY}"
  ${EndIf}
  !include "${UNINSTALL_MANIFEST}"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
SectionEnd
