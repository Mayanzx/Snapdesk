; Instalador do Snapdesk para Windows (Inno Setup 6).
; O GitHub Actions compila isto com: ISCC /DAppVersion=x.y.z installer\snapdesk.iss

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

#define AppName "Snapdesk"
#define AppExe "Snapdesk.exe"

[Setup]
AppId={{8F4C2B1E-5D3A-4E7B-9C61-4A2D7E0B5C93}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=Mayanzx
AppPublisherURL=https://github.com/Mayanzx/snapdesk
AppSupportURL=https://github.com/Mayanzx/snapdesk/issues
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
; Instala só para o usuário atual, sem pedir senha de administrador
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\dist
OutputBaseFilename=Snapdesk-Setup-{#AppVersion}
SetupIconFile=..\build\icons\snapdesk.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
WizardStyle=modern
WizardImageFile=..\build\icons\wizard-large.bmp
WizardSmallImageFile=..\build\icons\wizard-small.bmp
Compression=lzma2/max
SolidCompression=yes
; Fecha o Snapdesk aberto antes de atualizar/desinstalar
AppMutex=SnapdeskMutex
CloseApplications=yes

[Languages]
Name: "ptbr"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
ptbr.StartupTask=Abrir o Snapdesk quando o Windows iniciar
en.StartupTask=Open Snapdesk when Windows starts
ptbr.OtherTasks=Outras opções:
en.OtherTasks=Other options:

[Tasks]
Name: "startup"; Description: "{cm:StartupTask}"; GroupDescription: "{cm:OtherTasks}"
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\dist\Snapdesk\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{group}\{cm:UninstallProgram,{#AppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Registry]
; Mesmo valor que a opção "Iniciar com o Windows" do menu usa
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "{#AppName}"; ValueData: """{app}\{#AppExe}"""; Tasks: startup; Check: not IsAutoUpdate; Flags: uninsdeletevalue
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueName: "{#AppName}"; Flags: uninsdeletevalue dontcreatekey

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent

[Code]
// O próprio Snapdesk roda o instalador com /SNAPDESKUPDATE=1 (ver snapdesk/updater.py).
function IsAutoUpdate: Boolean;
begin
  Result := ExpandConstant('{param:SNAPDESKUPDATE|0}') = '1';
end;

// Reabre o app no fim, mesmo se a instalação falhar, para ele não sumir da bandeja.
procedure DeinitializeSetup;
var
  Exe: String;
  Code: Integer;
begin
  if not IsAutoUpdate then
    Exit;
  Exe := AddBackslash(ExpandConstant('{param:DIR}')) + '{#AppExe}';
  if FileExists(Exe) then
    Exec(Exe, '', '', SW_SHOWNORMAL, ewNoWait, Code);
end;
