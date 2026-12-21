; Per-user installer. Keep AppId stable so an upgrade replaces the same app.
[Setup]
AppId=METIRStudio
AppName=METIR Studio
AppVersion={#Version}
AppPublisher=METIR
AppPublisherURL=https://github.com/Andrianarivelo/METIR
DefaultDirName={localappdata}\Programs\METIR
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DisableProgramGroupPage=yes
WizardStyle=modern
UninstallDisplayIcon={app}\METIR.exe
SetupIconFile=..\build\METIR.ico
OutputDir=..\installers
OutputBaseFilename=METIR-Windows-x64-Setup
Compression=lzma2/fast
SolidCompression=yes

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Files]
Source: "..\dist\METIR\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\METIR Studio"; Filename: "{app}\METIR.exe"
Name: "{autodesktop}\METIR Studio"; Filename: "{app}\METIR.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\METIR.exe"; Description: "Open METIR Studio"; Flags: nowait postinstall skipifsilent
