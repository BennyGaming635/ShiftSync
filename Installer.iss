#ifndef PayloadPath
  #error Supply /DPayloadPath with the published Windows application directory.
#endif

[Setup]
AppId=ShiftSync.Desktop
AppName=Shift Sync
AppVersion=1.6.1
AppPublisher=Shift Sync
DefaultDirName={localappdata}\Programs\Shift Sync
DefaultGroupName=Shift Sync
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DisableProgramGroupPage=yes
WizardStyle=modern
SetupIconFile=ShiftSync.ico
UninstallDisplayIcon={app}\ShiftSyncDesktop.exe
AppMutex=LocalShiftSyncDesktop
CloseApplications=yes
RestartApplications=no
OutputDir=..
OutputBaseFilename=ShiftSync-Setup
Compression=lzma2
SolidCompression=yes

[InstallDelete]
Type: files; Name: "{app}\ShiftSync.update-pending"
Type: files; Name: "{app}\ShiftSync.update-pending.tmp"
Type: files; Name: "{autoprograms}\Shift Sync Revolution (Beta).lnk"
Type: files; Name: "{app}\Revolution\ShiftSync.WinUI.exe"

[Files]
Source: "{#PayloadPath}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "{#BootstrapPath}"; DestName: "WebView2Setup.exe"; Flags: dontcopy

[Icons]
Name: "{autoprograms}\Shift Sync"; Filename: "{app}\ShiftSyncDesktop.exe"

[Run]
Filename: "{app}\ShiftSyncDesktop.exe"; Description: "Open Shift Sync"; Flags: nowait postinstall skipifsilent

[Code]
function HasWebView2: Boolean;
var
  Version: String;
  Client: String;
begin
  Client := 'Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';
  Result :=
    (RegQueryStringValue(HKLM32, Client, 'pv', Version) and (Version <> '') and (Version <> '0.0.0.0')) or
    (RegQueryStringValue(HKCU, Client, 'pv', Version) and (Version <> '') and (Version <> '0.0.0.0'));
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ExitCode: Integer;
begin
  Result := '';
  if FileExists(ExpandConstant('{app}\ShiftSyncDesktop.exe')) then
    Exec(ExpandConstant('{app}\ShiftSyncDesktop.exe'), '--quit', '', SW_HIDE, ewWaitUntilTerminated, ExitCode);
  if HasWebView2 then
    Exit;
  ExtractTemporaryFile('WebView2Setup.exe');
  if not Exec(ExpandConstant('{tmp}\WebView2Setup.exe'), '/silent /install', '', SW_HIDE, ewWaitUntilTerminated, ExitCode) or
     not HasWebView2 then
    Result := 'Shift Sync requires Microsoft WebView2. Connect to the internet and run Setup again.';
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then
    RegDeleteValue(HKEY_CURRENT_USER, 'Software\Microsoft\Windows\CurrentVersion\Run', 'Shift Sync');
end;
