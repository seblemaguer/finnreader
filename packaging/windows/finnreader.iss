; Inno Setup script: the Windows installer (FinnReader-setup.exe).
; Built by the GitHub workflow after PyInstaller:
;   iscc /DVersion=0.1.0 packaging\windows\finnreader.iss
; Installs for the current user by default (no administrator rights needed).

#ifndef Version
  #define Version "0.1.0"
#endif

[Setup]
AppId={{5B0C3E2A-6F43-4C1E-9D7A-2F1E8B6C4A10}
AppName=FinnReader
AppVersion={#Version}
AppPublisher=FinnReader
DefaultDirName={autopf}\FinnReader
DefaultGroupName=FinnReader
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\..
OutputBaseFilename=FinnReader-windows-x86_64-setup
SetupIconFile=..\..\build\app.ico
UninstallDisplayIcon={app}\finnreader.exe
Compression=lzma2/max
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
WizardStyle=modern

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked
Name: "openwith"; Description: "Offer FinnReader in ""Open with"" for PDF files"

[Files]
Source: "..\..\dist\finnreader\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{group}\FinnReader"; Filename: "{app}\finnreader.exe"
Name: "{autodesktop}\FinnReader"; Filename: "{app}\finnreader.exe"; Tasks: desktopicon

[Registry]
Root: HKA; Subkey: "Software\Classes\Applications\finnreader.exe\shell\open\command"; ValueType: string; ValueData: """{app}\finnreader.exe"" ""%1"""; Flags: uninsdeletekey; Tasks: openwith
Root: HKA; Subkey: "Software\Classes\Applications\finnreader.exe\SupportedTypes"; ValueType: string; ValueName: ".pdf"; ValueData: ""; Flags: uninsdeletekey; Tasks: openwith
Root: HKA; Subkey: "Software\Classes\.pdf\OpenWithList\finnreader.exe"; ValueType: none; Flags: uninsdeletekey; Tasks: openwith

[Run]
Filename: "{app}\finnreader.exe"; Description: "Start FinnReader"; Flags: nowait postinstall skipifsilent
