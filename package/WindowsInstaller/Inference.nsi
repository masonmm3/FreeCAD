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
Name "${PRODUCT} 1.1.4"
OutFile "${OUTPUT}"
InstallDir "$LOCALAPPDATA\Programs\FreeCAD Inference"
InstallDirRegKey HKCU "${APPKEY}" "InstallLocation"
VIProductVersion "1.1.4.1"
VIAddVersionKey /LANG=1033 "ProductName" "${PRODUCT}"
VIAddVersionKey /LANG=1033 "FileDescription" "FreeCAD with Sketcher hover-point inference"
VIAddVersionKey /LANG=1033 "FileVersion" "1.1.4.1"
VIAddVersionKey /LANG=1033 "LegalCopyright" "FreeCAD contributors; LGPL-2.1-or-later"
!define MUI_ICON "..\..\src\Main\icon.ico"
!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TEXT "Install FreeCAD with hovered-point alignment in Sketcher.$\r$\n$\r$\nIncludes Sketcher, Part, Part Design, Import, Material, Measure and Start.$\r$\n$\r$\nInstalls alongside standard FreeCAD and uses your existing FreeCAD 1.1 preferences and user addons."
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_LICENSE "${STAGE}\LICENSE.txt"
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

Section "FreeCAD Inference"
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
    WriteRegStr HKCU "${UNINSTALLKEY}" "DisplayName" "${PRODUCT} 1.1.4"
    WriteRegStr HKCU "${UNINSTALLKEY}" "DisplayVersion" "1.1.4.1"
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
