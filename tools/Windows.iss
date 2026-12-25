#ifndef Stage
  #error Supply the staged application directory
#endif
#ifndef Build
  #error Supply the short Git commit
#endif
[Setup]
AppId=OpenCLIP-GameClipMaster-{#Build}
AppName=Game Clip Master
AppVersion=0.13.1a1 ({#Build})
AppPublisher=Game Clip Master contributors
AppPublisherURL=https://github.com/Alex-Unnippillil/OpenCLIP
AppSupportURL=https://github.com/Alex-Unnippillil/OpenCLIP/issues
DefaultDirName={localappdata}\Programs\GameClipMaster\windows-{#Build}
DisableDirPage=yes
DisableProgramGroupPage=yes
UsePreviousAppDir=no
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
WizardStyle=modern
Compression=lzma2/fast
SolidCompression=yes
OutputBaseFilename=OpenCLIP-Setup-x64
UninstallDisplayName=Game Clip Master ({#Build})
SetupLogging=yes
CloseApplications=yes
RestartApplications=no
ChangesEnvironment=no

[Files]
Source: "{#Stage}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{userprograms}\Game Clip Master"; Filename: "{app}\.venv-gcm\Scripts\pythonw.exe"; Parameters: "-I ""{app}\tools\launch_windows.py"""; WorkingDir: "{app}"
Name: "{userprograms}\Game Clip Master - Safe mode"; Filename: "{app}\.venv-gcm\Scripts\pythonw.exe"; Parameters: "-I ""{app}\tools\launch_windows.py"" --safe"; WorkingDir: "{app}"
Name: "{userprograms}\Game Clip Master - Restore original"; Filename: "{app}\.venv-gcm\Scripts\pythonw.exe"; Parameters: "-I ""{app}\tools\launch_windows.py"" --restore"; WorkingDir: "{app}"
Name: "{userdesktop}\Game Clip Master"; Filename: "{app}\.venv-gcm\Scripts\pythonw.exe"; Parameters: "-I ""{app}\tools\launch_windows.py"""; WorkingDir: "{app}"

[Run]
Filename: "{app}\.venv-gcm\Scripts\pythonw.exe"; Parameters: "-I ""{app}\tools\launch_windows.py"""; WorkingDir: "{app}"; Description: "Open Game Clip Master"; Flags: postinstall nowait skipifsilent

[UninstallDelete]
Type: files; Name: "{app}\bin\ffmpeg.exe"
Type: files; Name: "{app}\bin\ffprobe.exe"
Type: files; Name: "{app}\installed.json"
Type: files; Name: "{app}\setup.log"
Type: files; Name: "{app}\automatic"
Type: files; Name: "{app}\active.json"
Type: filesandordirs; Name: "{app}\.venv-gcm"
Type: filesandordirs; Name: "{app}\runtime"
Type: dirifempty; Name: "{app}\bin"

[Code]
function UpdateReadyMemo(Space, NewLine, MemoUserInfoInfo, MemoDirInfo, MemoTypeInfo,
  MemoComponentsInfo, MemoGroupInfo, MemoTasksInfo: String): String;
begin
  Result := 'Installs for your account with a private Python runtime.' + NewLine +
    'If FFmpeg or ffprobe is missing or incompatible, Setup downloads and verifies the media tools.' +
    NewLine + NewLine + ExpandConstant('{app}');
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  ResultCode: Integer;
begin
  if CurStep = ssPostInstall then
  begin
    WizardForm.StatusLabel.Caption := 'Preparing the desktop and checking FFmpeg. Missing media tools will download now.';
    if not Exec(ExpandConstant('{app}\runtime\python.exe'),
        ExpandConstant('-I "{app}\tools\windows_runtime.py" activate'),
        ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, ResultCode) or (ResultCode <> 0) then
      RaiseException(ExpandConstant('Desktop setup failed. Check your connection and free space. See {app}\setup.log then run Setup again.'));
  end;
end;
