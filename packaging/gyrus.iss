; Gyrus installer (Inno Setup 6). Per user, no admin. Built by packaging\build.ps1:
;   ISCC /DAppVersion=<x.y.z> /DSourceDir=<dist\Gyrus> /O<dist> packaging\gyrus.iss
; -> dist\Gyrus-Setup-<x.y.z>.exe
;
; The right-click integration is written by the app itself (Gyrus.exe --integration contextMenu on|off), the same
; code path as Settings > Windows integration, so install, Settings and uninstall can never disagree.
; The `codemander` command was dropped in Codemander v1.0.2. Every install/upgrade and every uninstall runs
; `--integration command off` so v1.0.0/1.0.1 installs that had it on lose the PATH entry, App Paths key and bin folder.
;
; Gyrus is Codemander renamed (v1.0.4). The AppId below is unchanged on purpose: Windows then sees one app, so the Apps
; list entry is replaced, not doubled. Setup runs the old Codemander uninstaller silently first ([Code]:
; RemoveCodemander): that deletes its files, shortcuts and right-click keys and keeps %APPDATA%\Codemander, which Gyrus
; copies into %APPDATA%\Gyrus on its first start (gyrus/migrate.py).

#ifndef AppVersion
  #error Pass the version: ISCC /DAppVersion=x.y.z (build.ps1 reads it from gyrus/__init__.py)
#endif
#ifndef SourceDir
  #define SourceDir "..\dist\Gyrus"
#endif

#define AppName "Gyrus"
#define AppExe "Gyrus.exe"
#define WebView2Url "https://developer.microsoft.com/microsoft-edge/webview2/"

[Setup]
; Fixed forever (also across the Codemander -> Gyrus rename): Windows knows the install (and upgrades find it) by this id.
AppId={{AD7AFB3F-7196-4BAE-8249-A9568510FD12}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=skealeye
AppCopyright=Copyright (c) 2026 skealeye. All rights reserved.
VersionInfoVersion={#AppVersion}
VersionInfoCompany=skealeye
VersionInfoProductName={#AppName}
VersionInfoDescription={#AppName} Setup
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
; The app holds this mutex while it runs (gyrus/app.py). Setup and the uninstaller ask to close it; never kill it.
; CodemanderAppMutex is the old name: an old copy still running must be closed before Setup replaces it.
AppMutex=GyrusAppMutex,CodemanderAppMutex
CloseApplications=no
RestartApplications=no
; The boxes start from what is really on now ([Code] below), never from the last install's choices: an integration
; switched off in Settings stays off through an upgrade.
UsePreviousTasks=no
UninstallDisplayName={#AppName}
UninstallDisplayIcon={app}\{#AppExe}
SetupIconFile=..\assets\icons\gyrus.ico
LicenseFile=LICENSE.txt
OutputDir=..\dist
OutputBaseFilename=Gyrus-Setup-{#AppVersion}
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
; Signing comes later: add SignTool=... here (and /S to ISCC in build.ps1). Nothing else changes.

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "contextmenu"; Description: "Add “Open in Gyrus” to the folder right-click menu"; GroupDescription: "Windows integration (you can change these later in Settings):"; Flags: unchecked

[InstallDelete]
; An upgrade replaces the whole runtime, so files a newer bundle no longer has don't linger.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "LICENSE.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "THIRD-PARTY-NOTICES.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{%USERPROFILE}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{%USERPROFILE}"; Tasks: desktopicon

[Run]
; Exactly what is left ticked: on for a ticked box, off for an unticked one that was on before Setup started. The
; command cleanup runs every time (a no-op when it was never on). The exit codes are in Setup's log (/LOG).
Filename: "{app}\{#AppExe}"; Parameters: "--integration contextMenu on"; Tasks: contextmenu; StatusMsg: "Adding “Open in Gyrus” to the folder right-click menu..."; Flags: runhidden waituntilterminated
Filename: "{app}\{#AppExe}"; Parameters: "--integration contextMenu off"; Check: TurnOff('contextMenu'); StatusMsg: "Removing “Open in Gyrus” from the folder right-click menu..."; Flags: runhidden waituntilterminated
Filename: "{app}\{#AppExe}"; Parameters: "--integration command off"; StatusMsg: "Cleaning up the old codemander command..."; Flags: runhidden waituntilterminated
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; WorkingDir: "{%USERPROFILE}"; Flags: postinstall nowait skipifsilent unchecked

[UninstallRun]
; Before any file is removed: the app undoes exactly what it changed in the registry and PATH.
Filename: "{app}\{#AppExe}"; Parameters: "--integration contextMenu off"; RunOnceId: "GyrusContextMenuOff"; Flags: runhidden waituntilterminated
Filename: "{app}\{#AppExe}"; Parameters: "--integration command off"; RunOnceId: "GyrusCommandOff"; Flags: runhidden waituntilterminated

[UninstallDelete]
; bin\ held the old command's copy (v1.0.0/1.0.1), made by the app, not by Setup. "command off" removes it; this is the safety net.
Type: filesandordirs; Name: "{app}\bin"
Type: dirifempty; Name: "{app}"

[Code]
const
  WebView2Key = 'Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';
  // The keys Gyrus's integration code writes (gyrus/integration.py: CTX_KEYS).
  ContextMenuKey = 'Software\Classes\Directory\shell\Gyrus';
  ContextMenuBackgroundKey = 'Software\Classes\Directory\Background\shell\Gyrus';
  // What Codemander (the old name) wrote (gyrus/integration.py: LEGACY_CTX_KEYS).
  OldContextMenuKey = 'Software\Classes\Directory\shell\Codemander';
  OldContextMenuBackgroundKey = 'Software\Classes\Directory\Background\shell\Codemander';
  // The Uninstall key of this AppId (the id never changed).
  UninstallKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{AD7AFB3F-7196-4BAE-8249-A9568510FD12}_is1';

var
  // Read once, before Setup changes anything.
  ContextMenuOn, ContextMenuTrace, DesktopIconOn, TasksPreselected: Boolean;

function WebView2Found(RootKey: Integer; SubKey: String): Boolean;
var
  Version: String;
begin
  Result := RegQueryStringValue(RootKey, SubKey, 'pv', Version) and (Version <> '') and (Version <> '0.0.0.0');
end;

function InitializeSetup(): Boolean;
var
  ErrorCode: Integer;
begin
  Result := WebView2Found(HKLM32, 'SOFTWARE\' + WebView2Key)
    or (IsWin64 and WebView2Found(HKLM64, 'SOFTWARE\' + WebView2Key))
    or WebView2Found(HKCU, 'Software\' + WebView2Key);
  if not Result then
  begin
    if SuppressibleMsgBox('Gyrus needs the Microsoft Edge WebView2 Runtime, which isn''t installed on this PC.'
      + #13#10#13#10 + 'Get it from Microsoft (free): ' + '{#WebView2Url}' + #13#10#13#10
      + 'Open the download page now? Run this setup again once it''s installed.',
      mbError, MB_YESNO, IDNO) = IDYES then
      ShellExec('open', '{#WebView2Url}', '', '', SW_SHOWNORMAL, ewNoWait, ErrorCode);
  end;
end;

procedure InitializeWizard();
begin
  // On: what Settings shows as on. Trace: anything of ours left, which "off" cleans up when the box is unticked.
  ContextMenuOn := (RegKeyExists(HKCU, ContextMenuKey + '\command')
      and RegKeyExists(HKCU, ContextMenuBackgroundKey + '\command'))
    or (RegKeyExists(HKCU, OldContextMenuKey + '\command') and RegKeyExists(HKCU, OldContextMenuBackgroundKey + '\command'));
  ContextMenuTrace := RegKeyExists(HKCU, ContextMenuKey) or RegKeyExists(HKCU, ContextMenuBackgroundKey)
    or RegKeyExists(HKCU, OldContextMenuKey) or RegKeyExists(HKCU, OldContextMenuBackgroundKey);
  DesktopIconOn := FileExists(ExpandConstant('{autodesktop}\{#AppName}.lnk'))
    or FileExists(ExpandConstant('{autodesktop}\Codemander.lnk'));
  // An upgrade from Codemander offers the new default folder, not the old Programs\Codemander one.
  if SameText(ExtractFileName(RemoveBackslash(WizardForm.DirEdit.Text)), 'Codemander') then
    WizardForm.DirEdit.Text := ExpandConstant('{localappdata}\Programs\{#AppName}');
  Log(Format('Integration before Setup: contextMenu=%d desktop icon=%d', [Ord(ContextMenuOn), Ord(DesktopIconOn)]));
end;

function TaskListOnCommandLine(): Boolean;
var
  I: Integer;
  Arg: String;
begin
  Result := False;
  for I := 1 to ParamCount do
  begin
    Arg := Uppercase(ParamStr(I));
    if (Pos('/TASKS=', Arg) = 1) or (Pos('/MERGETASKS=', Arg) = 1) then
      Result := True;
  end;
end;

function Pick(On: Boolean; Name: String): String;
begin
  if On then Result := Name else Result := '!' + Name;
end;

// Ticks each box from the real state, once. The task list only exists once its page is built, so this runs when the
// page shows, or (silent installs, which never show it) when Setup moves past it. /TASKS or /MERGETASKS wins.
procedure PreselectTasks();
begin
  if TasksPreselected then exit;
  TasksPreselected := True;
  if TaskListOnCommandLine() then exit;
  WizardSelectTasks(Pick(ContextMenuOn, 'contextmenu') + ',' + Pick(DesktopIconOn, 'desktopicon'));
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  if CurPageID = wpSelectTasks then PreselectTasks();
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  if CurPageID = wpSelectTasks then PreselectTasks();
  Result := True;
end;

// [Run] Check: the integration was on (or partly there) before Setup, and its box is unticked now.
function TurnOff(Name: String): Boolean;
begin
  Result := ContextMenuTrace and not WizardIsTaskSelected('contextmenu');
  if Result then Log('Turning off ' + Name + ': it was on and its box is unticked');
end;

// The uninstaller of a previous Codemander install (this AppId, with Codemander.exe beside it), or ''.
function CodemanderUninstaller(): String;
var
  Cmd: String;
begin
  Result := '';
  if RegQueryStringValue(HKCU, UninstallKey, 'UninstallString', Cmd) then
  begin
    Cmd := RemoveQuotes(Cmd);
    if FileExists(Cmd) and FileExists(ExtractFilePath(Cmd) + 'Codemander.exe') then
      Result := Cmd;
  end;
end;

// Runs the old uninstaller silently (a silent uninstall keeps %APPDATA%\Codemander) and waits until Codemander.exe is gone.
procedure RemoveCodemander();
var
  Uninstaller, OldExe: String;
  ResultCode, Waited: Integer;
begin
  Uninstaller := CodemanderUninstaller();
  if Uninstaller = '' then exit;
  OldExe := ExtractFilePath(Uninstaller) + 'Codemander.exe';
  Log('Removing the old Codemander install: ' + Uninstaller);
  if not Exec(Uninstaller, '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART', '', SW_HIDE, ewWaitUntilTerminated, ResultCode) then
    Log('The old uninstaller did not start: ' + SysErrorMessage(ResultCode))
  else
    Log('The old uninstaller exited with ' + IntToStr(ResultCode));
  Waited := 0;
  while FileExists(OldExe) and (Waited < 30000) do
  begin
    Sleep(500);
    Waited := Waited + 500;
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssInstall then RemoveCodemander();
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: String;
begin
  // After the files are gone. A silent uninstall never asks and keeps the data.
  if (CurUninstallStep = usPostUninstall) and (not UninstallSilent) then
  begin
    DataDir := ExpandConstant('{userappdata}\Gyrus');
    if DirExists(DataDir) and (MsgBox('Also delete your Gyrus settings and saved sessions?',
      mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES) then
      DelTree(DataDir, True, True, True);
  end;
end;
