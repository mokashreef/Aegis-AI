; DEPRECATED / LEGACY - do not use for releases.
; This Inno Setup script belongs to the pre-Tauri Windows packager
; (scripts/build_distribution.py, which stages ..\build\AegisAI). It is
; not built by any GitHub Actions workflow, and its version below
; (0.2.0-alpha) has not tracked the app version for a long time.
; Current Windows releases are the Tauri NSIS installer (*-setup.exe)
; built by .github/workflows/release.yml - see docs/RELEASING.md.
; Kept only as a reference for the legacy shell; removal is tracked
; separately and needs an explicit maintainer decision.
;
; Inno Setup Script for Aegis AI Windows Desktop Companion
; Open-source, zero-friction installer creating Desktop and Start Menu shortcuts,
; registering uninstaller, and providing optional autostart on Windows boot.

#define MyAppName "Aegis AI"
#define MyAppVersion "0.2.0-alpha"
#define MyAppPublisher "Aegis AI Open Source Contributors"
#define MyAppURL "https://github.com/mokashreef/Aegis-AI"
#define MyAppExeName "AegisAI.exe"

[Setup]
AppId={{8B41D886-B94F-4C82-9657-6A32F5DA5B1E}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
LicenseFile=..\LICENSE
OutputDir=..\releases
OutputBaseFilename=Aegis-AI-Setup-v{#MyAppVersion}
SetupIconFile=..\assets\icon.ico
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "autostart"; Description: "Launch Aegis AI automatically on Windows startup"; GroupDescription: "Startup Options:"; Flags: unchecked

[Files]
Source: "..\build\AegisAI\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\assets\icon.ico"; WorkingDir: "{app}"
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\assets\icon.ico"; WorkingDir: "{app}"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "AegisAI"; ValueData: """{app}\{#MyAppExeName}"""; Tasks: autostart; Flags: uninsdeletevalue

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: shellexec postinstall nowait skipifsilent
