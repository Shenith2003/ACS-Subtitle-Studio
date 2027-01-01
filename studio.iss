; Install the same build that is published as the portable EXE.
#define StudioName "ACS Subtitle Studio"
#define StudioFile "ACS Subtitle Studio.exe"

[Setup]
AppId=ACSSubtitleStudio
AppName={#StudioName}
AppVersion={#StudioVersion}
AppPublisher=Shenith2003
AppPublisherURL=https://github.com/Shenith2003/ACS-Subtitle-Studio
AppUpdatesURL=https://github.com/Shenith2003/ACS-Subtitle-Studio/releases/latest
DefaultDirName={localappdata}\Programs\{#StudioName}
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DisableWelcomePage=no
DisableDirPage=auto
DisableProgramGroupPage=yes
CloseApplications=no
RestartApplications=no
SetupIconFile=web\studio.ico
UninstallDisplayName={#StudioName}
UninstallDisplayIcon={app}\{#StudioFile}
VersionInfoVersion={#StudioVersion}.0
OutputBaseFilename=ACS-Subtitle-Studio-Setup
; PyInstaller already compresses the application.
Compression=none
WizardStyle=modern dark windows11 hidebevels

[Messages]
WelcomeLabel1=Install {#StudioName}
WelcomeLabel2=Create and sync Sinhala subtitles on this PC.%n%nSetup installs Studio {#StudioVersion} for your Windows account. Python, FFmpeg and ffprobe are included.%n%nOn first launch, Studio downloads up to 4.54 GB of AI models. Already downloaded models are reused. You can pause or resume from the Models panel.
FinishedLabel=Open Studio from the Start menu. You can follow the first download in the Models panel and start working while it runs.

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; Flags: unchecked; Check: DesktopAvailable

[Files]
Source: "{#StudioExe}"; DestDir: "{app}"; DestName: "{#StudioFile}"; Flags: ignoreversion

[Icons]
Name: "{userprograms}\{#StudioName}"; Filename: "{app}\{#StudioFile}"; WorkingDir: "{app}"; AppUserModelID: "ACS.SubtitleStudio"; Check: StartMenuAvailable
Name: "{userdesktop}\{#StudioName}"; Filename: "{app}\{#StudioFile}"; WorkingDir: "{app}"; AppUserModelID: "ACS.SubtitleStudio"; Tasks: desktopicon; Check: DesktopAvailable

[Run]
Filename: "{app}\{#StudioFile}"; Description: "Launch {#StudioName}"; Flags: nowait postinstall skipifsilent; Check: HasWebView
Filename: "https://developer.microsoft.com/microsoft-edge/webview2/"; Description: "Get the required Microsoft Edge WebView2 Runtime"; Flags: shellexec postinstall skipifsilent unchecked; Check: not HasWebView

[Code]
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  RegisteredDir: String;
begin
  Result := '';
  if FileExists(ExpandConstant('{app}\{#StudioFile}')) then
  begin
    if not RegQueryStringValue(HKCU,
      'Software\Microsoft\Windows\CurrentVersion\Uninstall\ACSSubtitleStudio_is1',
      'InstallLocation', RegisteredDir) or
      (CompareText(AddBackslash(RegisteredDir), AddBackslash(ExpandConstant('{app}'))) <> 0) then
      Result := 'This folder already contains a separate copy of Studio. Go back and choose a different folder.';
  end;
end;

function DesktopAvailable: Boolean;
begin
  Result := not FileExists(ExpandConstant('{userdesktop}\{#StudioName}.lnk'));
end;

function StartMenuAvailable: Boolean;
begin
  Result := not FileExists(ExpandConstant('{userprograms}\{#StudioName}.lnk'));
end;

function RuntimeInstalled(Root: Integer): Boolean;
var
  Version: String;
begin
  Result := RegQueryStringValue(Root,
    'Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', Version)
    and (Version <> '') and (Version <> '0.0.0.0');
end;

function HasWebView: Boolean;
begin
  Result := RuntimeInstalled(HKLM32) or RuntimeInstalled(HKCU);
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  if (CurPageID = wpFinished) and not HasWebView then
    WizardForm.FinishedLabel.Caption :=
      'Studio needs the Microsoft Edge WebView2 Runtime. Install the Evergreen Runtime from Microsoft, then open Studio from the Start menu.';
end;
