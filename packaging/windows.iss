[Setup]
AppName=Magenta Live Preview
AppId=MagentaLiveDesktopPreview
AppVersion=0.3.1
DefaultDirName={localappdata}\Programs\Magenta Live Preview
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DisableProgramGroupPage=yes
UninstallDisplayIcon={app}\Magenta Live.exe
OutputDir=..
OutputBaseFilename=Magenta-Live-Windows-x64-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
[Dirs]
Name: "{app}\models"; Flags: uninsneveruninstall
[Files]
Source: "..\dist\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs
[Icons]
Name: "{userprograms}\Magenta Live Preview\Magenta Live"; Filename: "{app}\Magenta Live.exe"; WorkingDir: "{app}"
Name: "{userprograms}\Magenta Live Preview\Get model"; Filename: "{app}\Get-model.cmd"; WorkingDir: "{app}"
[Run]
Filename: "{app}\Get-model.cmd"; Description: "Choose a model download"; Flags: shellexec postinstall skipifsilent unchecked
Filename: "{app}\Magenta Live.exe"; Description: "Launch Magenta Live"; Flags: nowait postinstall skipifsilent
