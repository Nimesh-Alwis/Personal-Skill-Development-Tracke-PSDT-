#ifndef AppVersion
  #define AppVersion GetFileVersion("dist\Toodle\Toodle.exe")
#endif
#ifndef WebViewInstaller
  #define WebViewInstaller "build\prerequisites\MicrosoftEdgeWebview2Setup.exe"
#endif

[Setup]
AppId={{4D872A93-FB60-4765-B63F-971187307504}
AppName=Toodle
AppVerName=Toodle {#AppVersion}
AppVersion={#AppVersion}
AppPublisher=Nimesh Alwis
AppCopyright=Copyright © 2026 Nimesh Alwis
AppComments=Plan Better. Achieve More.
DefaultDirName={localappdata}\Programs\Toodle
DefaultGroupName=Toodle
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
DisableWelcomePage=no
DisableDirPage=no
WizardStyle=modern
WizardImageFile=cyber_mission\assets\wizard-banner.bmp
WizardSmallImageFile=cyber_mission\assets\wizard-logo.bmp
SetupIconFile=cyber_mission\assets\toodle.ico
UninstallDisplayIcon={app}\Toodle.exe
UninstallDisplayName=Toodle
VersionInfoVersion={#AppVersion}
VersionInfoCompany=Nimesh Alwis
VersionInfoDescription=Toodle Setup - Plan Better. Achieve More.
VersionInfoCopyright=Copyright © 2026 Nimesh Alwis
Compression=lzma2
SolidCompression=yes
CloseApplications=yes
RestartApplications=no
OutputDir=release\Toodle
OutputBaseFilename=Toodle-Setup
#ifdef ToodleSigning
SignTool=ToodleSign
SignedUninstaller=yes
#endif

[Messages]
WelcomeLabel1=Welcome to the Toodle Setup Wizard
WelcomeLabel2=Plan Better. Achieve More.%n%nSetup will install Toodle {#AppVersion} for your Windows account.

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Files]
Source: "dist\Toodle\Toodle.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "dist\Toodle\_internal\*"; DestDir: "{app}\_internal"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#WebViewInstaller}"; DestName: "Toodle-WebView2.exe"; Flags: dontcopy

[Icons]
Name: "{group}\Toodle"; Filename: "{app}\Toodle.exe"; IconFilename: "{app}\Toodle.exe"; AppUserModelID: NimeshAlwis.Toodle
Name: "{group}\Toodle Classic"; Filename: "{app}\Toodle.exe"; Parameters: "--classic"; IconFilename: "{app}\Toodle.exe"; AppUserModelID: NimeshAlwis.Toodle
Name: "{group}\Project templates"; Filename: "{app}\_internal\templates"
Name: "{userdesktop}\Toodle"; Filename: "{app}\Toodle.exe"; IconFilename: "{app}\Toodle.exe"; Tasks: desktopicon; AppUserModelID: NimeshAlwis.Toodle

[Run]
Filename: "{app}\Toodle.exe"; Description: "Launch Toodle"; Flags: nowait postinstall skipifsilent runasoriginaluser

[Code]
const
  RuntimeKey = 'Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';
  StartupKey = 'Software\Microsoft\Windows\CurrentVersion\Run';
  UninstallKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{4D872A93-FB60-4765-B63F-971187307504}_is1';

var
  UpgradingSajora: Boolean;

function InitializeSetup: Boolean;
var
  DisplayName: String;
begin
  UpgradingSajora := RegQueryStringValue(HKCU, UninstallKey, 'DisplayName', DisplayName)
    and (Pos('SAJORA', Uppercase(DisplayName)) = 1);
  Result := True;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  OldExe, OldCommand, NewCommand: String;
begin
  if (CurStep <> ssPostInstall) or not UpgradingSajora then
    Exit;
  OldExe := ExpandConstant('{app}\SAJORA.exe');
  if not FileExists(OldExe) then
    Exit;
  if RegQueryStringValue(HKCU, StartupKey, 'SAJORA', OldCommand) and
     ((Pos(Uppercase(OldExe), Uppercase(OldCommand)) = 1) or
      (Pos(Uppercase(OldExe), Uppercase(OldCommand)) = 2)) then
  begin
    NewCommand := '"' + ExpandConstant('{app}\Toodle.exe') + '"';
    if Pos('--classic', OldCommand) > 0 then
      NewCommand := NewCommand + ' --classic';
    if RegWriteStringValue(HKCU, StartupKey, 'Toodle', NewCommand) then
      RegDeleteValue(HKCU, StartupKey, 'SAJORA');
  end;
  DeleteFile(ExpandConstant('{group}\SAJORA.lnk'));
  DeleteFile(ExpandConstant('{group}\SAJORA Classic.lnk'));
  DeleteFile(ExpandConstant('{userdesktop}\SAJORA.lnk'));
  DeleteFile(OldExe);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then
    RegDeleteValue(HKCU, StartupKey, 'Toodle');
end;

function RuntimeAt(RootKey: Integer): Boolean;
var
  Version: String;
begin
  Result := RegQueryStringValue(RootKey, RuntimeKey, 'pv', Version)
    and (Version <> '') and (Version <> '0.0.0.0');
end;

function RuntimeInstalled: Boolean;
begin
  Result := RuntimeAt(HKCU) or RuntimeAt(HKLM32) or RuntimeAt(HKLM64);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ExitCode: Integer;
begin
  Result := '';
  if RuntimeInstalled then
    Exit;
  ExtractTemporaryFile('Toodle-WebView2.exe');
  if Exec(ExpandConstant('{tmp}\Toodle-WebView2.exe'), '/silent /install',
      '', SW_HIDE, ewWaitUntilTerminated, ExitCode) and RuntimeInstalled then
    Exit;
  Result := 'Microsoft Edge WebView2 could not be installed. Install the official Evergreen Standalone Runtime from https://developer.microsoft.com/microsoft-edge/webview2/ and run Toodle Setup again.';
end;
