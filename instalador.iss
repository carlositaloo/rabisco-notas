; Instalador do Rabisco Notas (Inno Setup 6)
; Gere com:  python gerar_exe.py   (ou: ISCC.exe instalador.iss depois do PyInstaller)

#define AppName "Rabisco Notas"
#define AppVersion "1.0.2"
#define AppExe "RabiscoNotas.exe"

[Setup]
AppId={{6B7E2C41-9A3D-4F5B-B8E1-2D4C7A9F0E13}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=carlositaloo
DefaultDirName={localappdata}\Programs\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=instalador
OutputBaseFilename=RabiscoNotas-Setup
SetupIconFile=rabisco.ico
UninstallDisplayIcon={app}\{#AppExe}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ChangesAssociations=yes

[Languages]
Name: "pt"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "Criar atalho na área de trabalho"; Flags: unchecked
Name: "abrircom"; Description: "Abrir arquivos .md, .txt e .csv com o Rabisco Notas (aparece em ""Abrir com"")"
Name: "iniciar"; Description: "Mostrar as notas adesivas quando o Windows ligar"; Flags: unchecked

[Files]
Source: "dist\RabiscoNotas\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{userdesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Registry]
; tipo de arquivo do Rabisco Notas
Root: HKCU; Subkey: "Software\Classes\RabiscoNotas.Arquivo"; ValueType: string; ValueName: ""; ValueData: "Documento do Rabisco Notas"; Flags: uninsdeletekey; Tasks: abrircom
Root: HKCU; Subkey: "Software\Classes\RabiscoNotas.Arquivo\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\{#AppExe},0"; Tasks: abrircom
Root: HKCU; Subkey: "Software\Classes\RabiscoNotas.Arquivo\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#AppExe}"" ""%1"""; Tasks: abrircom
; aparece em "Abrir com" para cada extensão
Root: HKCU; Subkey: "Software\Classes\.md\OpenWithProgids"; ValueType: string; ValueName: "RabiscoNotas.Arquivo"; ValueData: ""; Flags: uninsdeletevalue; Tasks: abrircom
Root: HKCU; Subkey: "Software\Classes\.markdown\OpenWithProgids"; ValueType: string; ValueName: "RabiscoNotas.Arquivo"; ValueData: ""; Flags: uninsdeletevalue; Tasks: abrircom
Root: HKCU; Subkey: "Software\Classes\.txt\OpenWithProgids"; ValueType: string; ValueName: "RabiscoNotas.Arquivo"; ValueData: ""; Flags: uninsdeletevalue; Tasks: abrircom
Root: HKCU; Subkey: "Software\Classes\.csv\OpenWithProgids"; ValueType: string; ValueName: "RabiscoNotas.Arquivo"; ValueData: ""; Flags: uninsdeletevalue; Tasks: abrircom
Root: HKCU; Subkey: "Software\Classes\Applications\{#AppExe}"; ValueType: string; ValueName: "FriendlyAppName"; ValueData: "{#AppName}"; Flags: uninsdeletekey; Tasks: abrircom
Root: HKCU; Subkey: "Software\Classes\Applications\{#AppExe}\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#AppExe}"" ""%1"""; Tasks: abrircom
; notas ao ligar o Windows
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "RabiscoNotas"; ValueData: """{app}\{#AppExe}"" --so-notas"; Flags: uninsdeletevalue; Tasks: iniciar

[Run]
Filename: "{app}\{#AppExe}"; Description: "Abrir o Rabisco Notas"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{cmd}"; Parameters: "/C taskkill /IM {#AppExe} /F"; Flags: runhidden; RunOnceId: "FecharApp"
