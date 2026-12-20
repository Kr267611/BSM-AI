; Inno Setup script for BSM AI (per-user, no admin). Built by build.ps1:  ISCC installer.iss /DAppVersion=x.y.z
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{B22B487C-81D5-4AF0-9BCB-B8736A25E234}
AppName=BSM AI
AppVersion={#AppVersion}
AppPublisher=BSM AI
DefaultDirName={localappdata}\Programs\BSM AI
DefaultGroupName=BSM AI
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=dist
OutputBaseFilename=BSM-AI-Setup
SetupIconFile=bsm.ico
UninstallDisplayIcon={app}\BSM AI.exe
UninstallDisplayName=BSM AI
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Tasks]
Name: "desktopicon"; Description: "Create a desktop icon"; Flags: unchecked

[Files]
Source: "build\dist\BSM AI\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{userprograms}\BSM AI"; Filename: "{app}\BSM AI.exe"
Name: "{userdesktop}\BSM AI"; Filename: "{app}\BSM AI.exe"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "BSM AI"; ValueData: """{app}\BSM AI.exe"" --tray"; Flags: uninsdeletevalue

[Run]
Filename: "{app}\BSM AI.exe"; Description: "Open BSM AI now"; Flags: nowait postinstall skipifsilent
; After the app's own silent update (updater.py), start it again in the tray.
Filename: "{app}\BSM AI.exe"; Parameters: "--tray"; Flags: nowait; Check: WizardSilent

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/F /IM ""BSM AI.exe"""; Flags: runhidden; RunOnceId: "StopBsmAi"

[UninstallDelete]
Type: filesandordirs; Name: "{userappdata}\BSM AI"

[Code]
// An older copy may be running in the tray: stop it so its files can be replaced.
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM "BSM AI.exe"', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Result := '';
end;
