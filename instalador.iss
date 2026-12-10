; Instalador do Rabisco Notas (Inno Setup 6)
; Gere com:  python gerar_exe.py   (ou: ISCC.exe instalador.iss depois do PyInstaller)

#define AppName "Rabisco Notas"
#define AppVersion "1.1.0"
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
SetupIconFile=icons\rabisco.ico
UninstallDisplayIcon={app}\{#AppExe}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ChangesAssociations=yes

[Languages]
Name: "pt"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "Criar atalho na área de trabalho"; Flags: unchecked
Name: "abrircom"; Description: "Mostrar o Rabisco Notas em ""Abrir com"" para .md, .txt, .cfg e .csv (com ícone próprio)"
Name: "padrao"; Description: "Abrir .md e .cfg com o Rabisco Notas ao clicar duas vezes"
Name: "iniciar"; Description: "Mostrar as notas adesivas quando o Windows ligar"; Flags: unchecked

[Files]
Source: "dist\RabiscoNotas\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "icons\*.ico"; DestDir: "{app}\icons"; Flags: ignoreversion

[Icons]
Name: "{userprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{userdesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Registry]
; ---- tira o tipo antigo (versão 1.0), que usava um ícone só para tudo
Root: HKCU; Subkey: "Software\Classes\RabiscoNotas.Arquivo"; Flags: deletekey
Root: HKCU; Subkey: "Software\Classes\.md\OpenWithProgids"; ValueType: none; ValueName: "RabiscoNotas.Arquivo"; Flags: deletevalue
Root: HKCU; Subkey: "Software\Classes\.markdown\OpenWithProgids"; ValueType: none; ValueName: "RabiscoNotas.Arquivo"; Flags: deletevalue
Root: HKCU; Subkey: "Software\Classes\.txt\OpenWithProgids"; ValueType: none; ValueName: "RabiscoNotas.Arquivo"; Flags: deletevalue
Root: HKCU; Subkey: "Software\Classes\.csv\OpenWithProgids"; ValueType: none; ValueName: "RabiscoNotas.Arquivo"; Flags: deletevalue

; ---- um tipo para cada extensão, cada um com o seu ícone
Root: HKCU; Subkey: "Software\Classes\RabiscoNotas.md"; ValueType: string; ValueName: ""; ValueData: "Documento Markdown"; Flags: uninsdeletekey; Tasks: abrircom
Root: HKCU; Subkey: "Software\Classes\RabiscoNotas.md\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\icons\md.ico"; Tasks: abrircom
Root: HKCU; Subkey: "Software\Classes\RabiscoNotas.md\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#AppExe}"" ""%1"""; Tasks: abrircom

Root: HKCU; Subkey: "Software\Classes\RabiscoNotas.txt"; ValueType: string; ValueName: ""; ValueData: "Documento de texto"; Flags: uninsdeletekey; Tasks: abrircom
Root: HKCU; Subkey: "Software\Classes\RabiscoNotas.txt\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\icons\txt.ico"; Tasks: abrircom
Root: HKCU; Subkey: "Software\Classes\RabiscoNotas.txt\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#AppExe}"" ""%1"""; Tasks: abrircom

Root: HKCU; Subkey: "Software\Classes\RabiscoNotas.cfg"; ValueType: string; ValueName: ""; ValueData: "Arquivo de configuração"; Flags: uninsdeletekey; Tasks: abrircom
Root: HKCU; Subkey: "Software\Classes\RabiscoNotas.cfg\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\icons\cfg.ico"; Tasks: abrircom
Root: HKCU; Subkey: "Software\Classes\RabiscoNotas.cfg\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#AppExe}"" ""%1"""; Tasks: abrircom

Root: HKCU; Subkey: "Software\Classes\RabiscoNotas.csv"; ValueType: string; ValueName: ""; ValueData: "Tabela CSV"; Flags: uninsdeletekey; Tasks: abrircom
Root: HKCU; Subkey: "Software\Classes\RabiscoNotas.csv\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\icons\csv.ico"; Tasks: abrircom
Root: HKCU; Subkey: "Software\Classes\RabiscoNotas.csv\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#AppExe}"" ""%1"""; Tasks: abrircom

; ---- aparece em "Abrir com"
Root: HKCU; Subkey: "Software\Classes\.md\OpenWithProgids"; ValueType: string; ValueName: "RabiscoNotas.md"; ValueData: ""; Flags: uninsdeletevalue; Tasks: abrircom
Root: HKCU; Subkey: "Software\Classes\.markdown\OpenWithProgids"; ValueType: string; ValueName: "RabiscoNotas.md"; ValueData: ""; Flags: uninsdeletevalue; Tasks: abrircom
Root: HKCU; Subkey: "Software\Classes\.txt\OpenWithProgids"; ValueType: string; ValueName: "RabiscoNotas.txt"; ValueData: ""; Flags: uninsdeletevalue; Tasks: abrircom
Root: HKCU; Subkey: "Software\Classes\.cfg\OpenWithProgids"; ValueType: string; ValueName: "RabiscoNotas.cfg"; ValueData: ""; Flags: uninsdeletevalue; Tasks: abrircom
Root: HKCU; Subkey: "Software\Classes\.csv\OpenWithProgids"; ValueType: string; ValueName: "RabiscoNotas.csv"; ValueData: ""; Flags: uninsdeletevalue; Tasks: abrircom
Root: HKCU; Subkey: "Software\Classes\Applications\{#AppExe}"; ValueType: string; ValueName: "FriendlyAppName"; ValueData: "{#AppName}"; Flags: uninsdeletekey; Tasks: abrircom
Root: HKCU; Subkey: "Software\Classes\Applications\{#AppExe}\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#AppExe}"" ""%1"""; Tasks: abrircom

; ---- .md e .cfg abrem direto no Rabisco Notas (vale quando você não escolheu outro programa no Windows)
Root: HKCU; Subkey: "Software\Classes\.md"; ValueType: string; ValueName: ""; ValueData: "RabiscoNotas.md"; Flags: uninsdeletevalue; Tasks: abrircom and padrao
Root: HKCU; Subkey: "Software\Classes\.markdown"; ValueType: string; ValueName: ""; ValueData: "RabiscoNotas.md"; Flags: uninsdeletevalue; Tasks: abrircom and padrao
Root: HKCU; Subkey: "Software\Classes\.cfg"; ValueType: string; ValueName: ""; ValueData: "RabiscoNotas.cfg"; Flags: uninsdeletevalue; Tasks: abrircom and padrao

; ---- notas ao ligar o Windows
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "RabiscoNotas"; ValueData: """{app}\{#AppExe}"" --so-notas"; Flags: uninsdeletevalue; Tasks: iniciar

[Run]
Filename: "{app}\{#AppExe}"; Description: "Abrir o Rabisco Notas"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{cmd}"; Parameters: "/C taskkill /IM {#AppExe} /F"; Flags: runhidden; RunOnceId: "FecharApp"
