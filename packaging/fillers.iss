; Fillers installer. Built by packaging/build.py, which passes Version, Stage and Out.
#ifndef Version
  #error Run packaging/build.py instead of compiling this file directly.
#endif

[Setup]
AppId={{7B0E2C53-5D0B-4B3C-9A43-1D2C6F1E8A55}
AppName=Fillers
AppVersion={#Version}
AppPublisher=Fillers
VersionInfoVersion={#Version}
DefaultDirName={localappdata}\Programs\Fillers
DisableDirPage=no
DisableProgramGroupPage=yes
DefaultGroupName=Fillers
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
SetupIconFile=..\backend\textcut\assets\fillers.ico
UninstallDisplayIcon={app}\Fillers.exe
UninstallDisplayName=Fillers
WizardStyle=modern
Compression={#Compression}
SolidCompression=yes
OutputDir={#Out}
OutputBaseFilename=FillersSetup-{#Version}

[Messages]
SelectDirLabel3=Setup will install Fillers into the following folder. Offline transcription models are separate: you choose where those go inside the app.

[Tasks]
Name: desktopicon; Description: "Create a desktop icon"; Flags: unchecked

[InstallDelete]
; Leftovers of the previous version. Only in a folder that already holds Fillers, never in one just chosen.
Type: filesandordirs; Name: "{app}\app"; Check: IsUpdate
Type: filesandordirs; Name: "{app}\python"; Check: IsUpdate
Type: filesandordirs; Name: "{app}\ffmpeg"; Check: IsUpdate

[Files]
Source: "{#Stage}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "{#WebView}"; DestDir: "{tmp}"; DestName: "webview2.exe"; Flags: deleteafterinstall; Check: NeedsWebView

[Icons]
Name: "{autoprograms}\Fillers"; Filename: "{app}\Fillers.exe"; AppUserModelID: "Fillers"
Name: "{autodesktop}\Fillers"; Filename: "{app}\Fillers.exe"; AppUserModelID: "Fillers"; Tasks: desktopicon

[Run]
Filename: "{tmp}\webview2.exe"; Parameters: "/silent /install"; StatusMsg: "Installing Microsoft WebView2..."; Check: NeedsWebView
Filename: "{app}\Fillers.exe"; Description: "Open Fillers"; Flags: nowait postinstall skipifsilent
Filename: "{app}\Fillers.exe"; Flags: nowait; Check: FromApp

[Code]
{ An update started by Fillers itself: wait for it to close, and open the new version afterwards. }
function FromApp: Boolean;
var
  I: Integer;
begin
  Result := False;
  for I := 1 to ParamCount do
    if CompareText(ParamStr(I), '/UPDATE') = 0 then
      Result := True;
end;

function InitializeSetup: Boolean;
var
  Tries: Integer;
begin
  Tries := 0;
  while FromApp and CheckForMutexes('Fillers-app-window') and (Tries < 150) do begin
    Sleep(200);
    Tries := Tries + 1;
  end;
  Result := not CheckForMutexes('Fillers-app-window');
  while not Result do begin
    if SuppressibleMsgBox('Fillers is open. Close it, then choose OK.', mbInformation, MB_OKCANCEL, IDCANCEL) <> IDOK then
      Exit;
    Result := not CheckForMutexes('Fillers-app-window');
  end;
end;

function InitializeUninstall: Boolean;
begin
  Result := not CheckForMutexes('Fillers-app-window');
  while not Result do begin
    if SuppressibleMsgBox('Fillers is open. Close it, then choose OK.', mbInformation, MB_OKCANCEL, IDCANCEL) <> IDOK then
      Exit;
    Result := not CheckForMutexes('Fillers-app-window');
  end;
end;

function IsUpdate: Boolean;
begin
  Result := FileExists(ExpandConstant('{app}\Fillers.exe')) and FileExists(ExpandConstant('{app}\python\python312.dll'));
end;

function HasWebView(Root: Integer; Key: String): Boolean;
var
  V: String;
begin
  Result := RegQueryStringValue(Root, Key + '\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', V)
    and (V <> '') and (V <> '0.0.0.0');
end;

function NeedsWebView: Boolean;
begin
  Result := not (HasWebView(HKLM, 'SOFTWARE\WOW6432Node') or HasWebView(HKCU, 'Software'));
end;

function RunCleaner(What: String): Integer;
begin
  if not Exec(ExpandConstant('{app}\python\pythonw.exe'), '-m textcut.local_files ' + What,
    ExpandConstant('{app}\app\backend'), SW_HIDE, ewWaitUntilTerminated, Result) then
    Result := 1;
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
begin
  { Projects and settings always stay. Models are several gigabytes, so ask; a silent uninstall keeps them. }
  if (Step = usUninstall) and not UninstallSilent and (RunCleaner('check') = 0) then
    if MsgBox('Also delete the offline models and libraries Fillers downloaded?' + #13#10#13#10 +
      'Your projects and settings are kept either way.', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
      RunCleaner('delete');
end;
