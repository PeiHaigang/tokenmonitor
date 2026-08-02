; Inno Setup installer script for AI Token Monitor (spec §15).
; Compile with Inno Setup after running: pyinstaller packaging/ai_token_monitor.spec

#define MyAppName "AI Token Monitor"
#define MyAppVersion "0.1.0"
#define MyAppPublisher "Haiyue"
#define MyAppExeName "AiTokenMonitor.exe"
#define MyAppAssoc "aitokenmonitor"

[Setup]
AppId={{8F2C1E3A-7B4D-4E9A-9C2B-1D5E6F7A8B9C}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
OutputDir=dist\installer
OutputBaseFilename=AiTokenMonitor-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64
PrivilegesRequired=lowest

[Languages]
Name: "chinesesimplified"; MessagesFile: "compiler:Default.isl"

[Files]
Source: "dist\AiTokenMonitor\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion
Source: "dist\AiTokenMonitor\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加任务:"

[Registry]
; 开机自启由程序在 Release 版本中通过注册表 HKCU\Run 自行写入，无需安装器处理。

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "启动 {#MyAppName}"; Flags: nowait postinstall skipifsilent
