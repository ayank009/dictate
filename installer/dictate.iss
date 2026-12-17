; dictate — Inno Setup script
; Build:  ISCC.exe installer\dictate.iss   (or build-installer.ps1)
; Output: dist\dictate-setup-<version>.exe

#define MyAppName        "dictate"
#define MyAppVersion     "1.5.1"
#define MyAppPublisher   "ayank009"
#define MyAppURL         "https://github.com/ayank009/dictate"
#define MyAppExeName     "dictate.exe"
#define MyAppId          "{{8E4B7F2A-6C3D-4F1B-9A57-2D6C0E9B4A11}"

[Setup]
AppId={#MyAppId}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}/issues
AppUpdatesURL={#MyAppURL}/releases
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
LicenseFile=..\LICENSE
OutputDir=..\dist
OutputBaseFilename=dictate-setup-{#MyAppVersion}
SetupIconFile=..\assets\dictate.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
WizardImageFile=wizard-large.bmp
WizardSmallImageFile=wizard-small.bmp
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
PrivilegesRequired=admin
AppMutex=Local\dictate-single-instance-v1
CloseApplications=no
RestartApplications=no
VersionInfoVersion={#MyAppVersion}
VersionInfoDescription={#MyAppName} installer
VersionInfoProductName={#MyAppName}
VersionInfoProductVersion={#MyAppVersion}
VersionInfoCompany={#MyAppPublisher}
VersionInfoCopyright=MIT License - {#MyAppPublisher}

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Additional shortcuts:"

[Files]
Source: "..\dist\dictate.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\README.md";       DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENSE";         DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}";           Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}";     Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch {#MyAppName}"; Flags: nowait postinstall skipifsilent

[Code]
const
  ChromeUrl    = 'https://dl.google.com/chrome/install/latest/chrome_installer.exe';
  VCRedistUrl  = 'https://aka.ms/vs/17/release/vc_redist.x64.exe';

var
  DownloadPage: TDownloadWizardPage;

{ ---------------------------------------------------------------- detection }
function RegValueExists(Root: Integer; Key, Value: String): Boolean;
var
  Dummy: String;
begin
  Result := RegQueryStringValue(Root, Key, Value, Dummy);
end;

function ChromeInstalled(): Boolean;
begin
  Result :=
    FileExists(ExpandConstant('{pf}\Google\Chrome\Application\chrome.exe')) or
    FileExists(ExpandConstant('{pf32}\Google\Chrome\Application\chrome.exe')) or
    FileExists(ExpandConstant('{localappdata}\Google\Chrome\Application\chrome.exe')) or
    RegValueExists(HKLM, 'SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe', '') or
    RegValueExists(HKCU, 'SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe', '');
end;

function EdgeInstalled(): Boolean;
begin
  Result :=
    FileExists(ExpandConstant('{pf32}\Microsoft\Edge\Application\msedge.exe')) or
    FileExists(ExpandConstant('{pf}\Microsoft\Edge\Application\msedge.exe')) or
    RegValueExists(HKLM, 'SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe', '');
end;

function VCRedistInstalled(): Boolean;
var
  Installed: Cardinal;
begin
  Result :=
    (RegQueryDWordValue(HKLM, 'SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64', 'Installed', Installed) and (Installed = 1)) or
    (RegQueryDWordValue(HKLM, 'SOFTWARE\WOW6432Node\Microsoft\VisualStudio\14.0\VC\Runtimes\x64', 'Installed', Installed) and (Installed = 1));
end;

{ ------------------------------------------------------------------ internet }
function OnDownloadProgress(const Url, FileName: String; const Progress, ProgressMax: Int64): Boolean;
begin
  Result := True;
end;

procedure InitializeWizard();
begin
  DownloadPage := CreateDownloadPage(
    'Downloading prerequisites',
    'Setup needs to download a required component. This needs an internet connection.',
    @OnDownloadProgress);
  DownloadPage.ShowBaseNameInsteadOfUrl := True;
end;

function InternetAvailable(): Boolean;
begin
  Result := False;
  try
    DownloadTemporaryFile('https://www.google.com/generate_204', 'netcheck.txt', '', nil);
    Result := True;
  except
    Result := False;
  end;
end;

function FetchFile(Url, BaseName: String): String;
begin
  Result := '';
  DownloadPage.Clear;
  DownloadPage.Add(Url, BaseName, '');
  try
    DownloadPage.Show;
    DownloadPage.Download;
    Result := ExpandConstant('{tmp}') + '\' + BaseName;
  finally
    DownloadPage.Hide;
  end;
end;

function DownloadAndRun(Url, FileName, Params: String): Boolean;
var
  Path: String;
  Code: Integer;
begin
  Result := False;
  try
    Path := FetchFile(Url, FileName);
    if not FileExists(Path) then
      Exit;
    Result := Exec(Path, Params, '', SW_SHOWNORMAL, ewWaitUntilTerminated, Code) and (Code = 0);
  except
    Result := False;
  end;
end;

{ --------------------------------------------------------------- preparation }
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Net: Boolean;
begin
  Result := '';
  Net := False;

  if (not ChromeInstalled()) and (not EdgeInstalled()) then
  begin
    Net := InternetAvailable();
    if Net then
    begin
      if MsgBox('dictate needs Chrome or Edge as its speech engine.' + #13#10#13#10 +
                'Neither was found. Download and install Google Chrome now?' + #13#10#13#10 +
                'Choose No to install a browser yourself later — dictate will pick it up.',
                mbConfirmation, MB_YESNO) = IDYES then
      begin
        if not DownloadAndRun(ChromeUrl, 'chrome_installer.exe', '/silent /install') then
          MsgBox('Chrome could not be installed automatically. Please install Chrome or Edge, then start dictate.',
                 mbInformation, MB_OK);
      end;
    end
    else
      MsgBox('No internet connection.' + #13#10#13#10 +
             'dictate needs Chrome or Edge (the speech engine) and the Microsoft Visual C++ 2015-2022 x64 runtime.' + #13#10 +
             'Setup will continue, but install those two manually before using dictate.',
             mbInformation, MB_OK);
  end;

  if not VCRedistInstalled() then
  begin
    if Net or InternetAvailable() then
    begin
      if MsgBox('Microsoft Visual C++ 2015-2022 x64 runtime is missing (required by the interface).' + #13#10#13#10 +
                'Download and install it now?',
                mbConfirmation, MB_YESNO) = IDYES then
      begin
        if not DownloadAndRun(VCRedistUrl, 'vc_redist.x64.exe', '/install /quiet /norestart') then
          MsgBox('The Visual C++ runtime could not be installed automatically. Install it from aka.ms/vs/17/release/vc_redist.x64.exe and start dictate again.',
                 mbInformation, MB_OK);
      end;
    end;
  end;
end;

{ ----------------------------------------------------------------- uninstall }
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    DeleteFile(ExpandConstant('{userstartup}\dictate.lnk'));
    DataDir := ExpandConstant('{localappdata}\dictate');
    if DirExists(DataDir) then
      if MsgBox('Remove your dictate settings, logs and browser profile too?' + #13#10#13#10 +
                DataDir,
                mbConfirmation, MB_YESNO) = IDYES then
        DelTree(DataDir, True, True, True);
  end;
end;
