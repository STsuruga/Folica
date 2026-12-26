; Folica の Windows インストーラー(Inno Setup 6)。scripts/build_app.py が、dist\Folica\ をまとめた後に使う。

#ifndef AppVersion
  #error AppVersion を渡してください(scripts/build_app.py から使います)
#endif

[Setup]
AppId={{B5B0C6B1-3C0E-4B7C-9C39-6E0A5B1F7D28}
AppName=Folica
AppVersion={#AppVersion}
DefaultDirName={autopf}\Folica
DisableProgramGroupPage=yes
; 管理者でなくても入れられる(その利用者だけ)。管理者なら全員向けも選べる
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=Folica-{#AppVersion}-setup
SetupIconFile=..\src\folica\assets\folica.ico
UninstallDisplayIcon={app}\Folica.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ChangesAssociations=yes
; 保存していない図を失わないよう、Folica を勝手に閉じない。閉じるまで先へ進まない
AppMutex=Folica-Running
CloseApplications=no

[Languages]
Name: "japanese"; MessagesFile: "compiler:Languages\Japanese.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "fileassoc"; Description: ".fol を Folica で開く"; GroupDescription: "ファイルの関連付け:"

[InstallDelete]
; 前の版だけにあった部品が残って混ざらないようにする
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\Folica\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Folica"; Filename: "{app}\Folica.exe"
Name: "{autodesktop}\Folica"; Filename: "{app}\Folica.exe"; Tasks: desktopicon

[Registry]
; HKA は、その利用者だけなら HKCU、全員向けなら HKLM
Root: HKA; Subkey: "Software\Classes\Folica.Document"; ValueType: string; ValueName: ""; ValueData: "Folica の図"; Flags: uninsdeletekey; Tasks: fileassoc
Root: HKA; Subkey: "Software\Classes\Folica.Document\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: """{app}\Folica.exe"",0"; Tasks: fileassoc
Root: HKA; Subkey: "Software\Classes\Folica.Document\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\Folica.exe"" ""%1"""; Tasks: fileassoc
Root: HKA; Subkey: "Software\Classes\.fol"; ValueType: string; ValueName: ""; ValueData: "Folica.Document"; Flags: uninsdeletevalue; Tasks: fileassoc
Root: HKA; Subkey: "Software\Classes\.fol\OpenWithProgids"; ValueType: string; ValueName: "Folica.Document"; ValueData: ""; Flags: uninsdeletevalue; Tasks: fileassoc
; 前の拡張子のファイルも開けるようにしておく
Root: HKA; Subkey: "Software\Classes\.folica"; ValueType: string; ValueName: ""; ValueData: "Folica.Document"; Flags: uninsdeletevalue; Tasks: fileassoc
Root: HKA; Subkey: "Software\Classes\.folica\OpenWithProgids"; ValueType: string; ValueName: "Folica.Document"; ValueData: ""; Flags: uninsdeletevalue; Tasks: fileassoc

; Graphica の「Folica に送る」が見る(docs/receive-protocol.md)
Root: HKA; Subkey: "Software\Folica"; Flags: uninsdeletekeyifempty
Root: HKA; Subkey: "Software\Folica\Install"; ValueType: string; ValueName: "ExePath"; ValueData: "{app}\Folica.exe"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Folica\Install"; ValueType: string; ValueName: "Version"; ValueData: "{#AppVersion}"
Root: HKA; Subkey: "Software\Folica\Install"; ValueType: dword; ValueName: "AddGraph"; ValueData: "1"

[Run]
Filename: "{app}\Folica.exe"; Description: "{cm:LaunchProgram,Folica}"; Flags: nowait postinstall skipifsilent
