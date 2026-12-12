; Inno Setup script for 光匣 · LumaBox (Windows x64)
#ifndef MyAppVersion
  #define MyAppVersion "1.3.5"
#endif

[Setup]
AppId={{8F6E2A14-4C9B-4A2E-9D7B-51E2C9F8A410}
AppName=光匣 LumaBox
AppVersion={#MyAppVersion}
AppPublisher=LumaBox
DefaultDirName={autopf}\LumaBox
DefaultGroupName=光匣 LumaBox
DisableProgramGroupPage=yes
OutputDir=..\dist
OutputBaseFilename=LumaBox-{#MyAppVersion}-win-x64-setup
SetupIconFile=..\icon.ico
UninstallDisplayIcon={app}\LumaBox.exe
Compression=lzma2/ultra64
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
WizardStyle=modern

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式 (Create a desktop shortcut)"; GroupDescription: "附加选项:"

[Files]
Source: "..\dist\LumaBox\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\光匣 LumaBox"; Filename: "{app}\LumaBox.exe"
Name: "{autodesktop}\光匣 LumaBox"; Filename: "{app}\LumaBox.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\LumaBox.exe"; Description: "立即启动 光匣 LumaBox"; Flags: nowait postinstall skipifsilent
