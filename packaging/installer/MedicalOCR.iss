; Installer Windows per utente (nessun privilegio amministratore richiesto)
; Costruito con Inno Setup 6. Eseguire prima: pyinstaller packaging\medical_ocr.spec

#define MyAppName "Medical OCR"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "Medical OCR"
#define MyAppExeName "MedicalOCR.exe"
#define MyAppSourceDir "..\..\dist\MedicalOCR"
#define MyProjectRoot "..\.."

[Setup]
AppId={{8E6F3A5B-2C7D-4F91-B6A4-2F0D9C6A7B31}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
VersionInfoVersion=1.0.0.0
VersionInfoDescription=Installazione di Medical OCR
DefaultDirName={localappdata}\Programs\MedicalOCR
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
DisableWelcomePage=no
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#MyProjectRoot}\dist\installer
OutputBaseFilename=MedicalOCR-Setup-{#MyAppVersion}
SetupIconFile={#MyProjectRoot}\src\medical_ocr\resources\app.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=no
RestartApplications=no
SetupLogging=yes
MinVersion=10.0

[Languages]
Name: "italian"; MessagesFile: "compiler:Languages\Italian.isl"

[Tasks]
Name: "desktopicon"; Description: "Crea un'icona di Medical OCR sul desktop"; GroupDescription: "Collegamenti:"; Flags: unchecked

[Files]
Source: "{#MyAppSourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#MyProjectRoot}\docs\UTENTE.md"; DestDir: "{app}\Documentazione"; Flags: ignoreversion
Source: "{#MyProjectRoot}\docs\THIRD_PARTY_NOTICES.md"; DestDir: "{app}\Documentazione"; Flags: ignoreversion
Source: "{#MyProjectRoot}\vendor\tesseract\LICENSE-tesseract.txt"; DestDir: "{app}\Documentazione"; DestName: "LICENSE-Tesseract.txt"; Flags: ignoreversion skipifsourcedoesntexist

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"
Name: "{autoprograms}\{#MyAppName} - Guida"; Filename: "{app}\Documentazione\UTENTE.md"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Avvia {#MyAppName}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\Documentazione"

