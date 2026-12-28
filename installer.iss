#ifndef MyAppVersion
  #define MyAppVersion "1.0.0"
#endif

[Setup]
AppId={{8F54C71A-4673-4F2C-99C0-43C1B1E6E041}
AppName=AI Video Studio
AppVersion={#MyAppVersion}
AppPublisher=AI Video Studio
DefaultDirName={code:GetSmartDefaultDir}
DefaultGroupName=AI Video Studio
DisableDirPage=no
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=dist_release
OutputBaseFilename=AI-Video-Studio-Setup-{#MyAppVersion}
SetupIconFile=engine\assets\app_icon.ico
UninstallDisplayIcon={app}\AI_Video_Studio.exe
Compression=lzma2/fast
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "dist\AI_Video_Studio\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\AI Video Studio"; Filename: "{app}\AI_Video_Studio.exe"; IconFilename: "{app}\AI_Video_Studio.exe"
Name: "{autodesktop}\AI Video Studio"; Filename: "{app}\AI_Video_Studio.exe"; IconFilename: "{app}\AI_Video_Studio.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\AI_Video_Studio.exe"; Description: "Mo AI Video Studio ngay"; Flags: nowait postinstall skipifsilent

[Code]
function GetSmartDefaultDir(Param: String): String;
begin
  if DirExists('D:\') then
    Result := 'D:\AI Video Studio'
  else
    Result := ExpandConstant('{localappdata}\Programs\AI Video Studio');
end;
