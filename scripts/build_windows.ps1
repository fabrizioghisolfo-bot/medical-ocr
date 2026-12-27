<#
.SYNOPSIS
    Build Windows di Medical OCR: eseguibili PyInstaller + installer Inno Setup.

.DESCRIPTION
    Va eseguito su Windows 10/11 a 64 bit con le dipendenze di sviluppo
    installate (requirements-dev.txt), Tesseract 5 in vendor\tesseract e
    Inno Setup 6 per l'installer. Non richiede privilegi amministratore.
#>
[CmdletBinding()]
param(
    [switch]$SkipInstaller,
    [switch]$Clean
)

# Preferenza "Continue": i programmi nativi (PyInstaller, ISCC) scrivono
# messaggi su stderr e in Windows PowerShell 5 un'ErrorActionPreference=Stop
# li trasformerebbe in errori terminanti. Ogni exit code viene controllato.
$ErrorActionPreference = 'Continue'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) {
    $python = (Get-Command python -ErrorAction Stop).Source
}
Write-Host "Python: $python"

& $python -c "import PyInstaller, PySide6, fitz, cv2, openpyxl, numpy; print('Dipendenze build OK')"
if ($LASTEXITCODE -ne 0) { throw "Dipendenze di build mancanti. Esegui: pip install -r requirements-dev.txt" }

$tesseractExe = Join-Path $root 'vendor\tesseract\tesseract.exe'
$tessdata = Join-Path $root 'vendor\tesseract\tessdata'
foreach ($required in @($tesseractExe, (Join-Path $tessdata 'ita.traineddata'), (Join-Path $tessdata 'eng.traineddata'), (Join-Path $tessdata 'osd.traineddata'))) {
    if (-not (Test-Path $required)) {
        throw "File Tesseract mancante: $required. Prepara vendor\tesseract con eseguibile, DLL e modelli OCR."
    }
}

if ($Clean) {
    foreach ($folder in @('build', 'dist')) {
        $path = Join-Path $root $folder
        if (Test-Path $path) { Remove-Item -Recurse -Force $path }
    }
}

Write-Host "1/3 - PyInstaller (MedicalOCR.exe + MedicalOCR-CLI.exe)..."
& $python -m PyInstaller --noconfirm --clean 'packaging\medical_ocr.spec' *> 'pyinstaller-build.log'
$pyiCode = $LASTEXITCODE
Get-Content 'pyinstaller-build.log' -Tail 12 | ForEach-Object { Write-Host $_ }
if ($pyiCode -ne 0) { throw "PyInstaller non riuscito. Vedi pyinstaller-build.log" }
if (-not (Test-Path 'dist\MedicalOCR\MedicalOCR.exe')) { throw "MedicalOCR.exe non prodotto." }

Write-Host "2/3 - Documentazione e verifica rapida dell'eseguibile..."
$docDest = Join-Path $root 'dist\MedicalOCR\Documentazione'
New-Item -ItemType Directory -Force -Path $docDest | Out-Null
Copy-Item (Join-Path $root 'docs\UTENTE.md') $docDest -Force
Copy-Item (Join-Path $root 'docs\THIRD_PARTY_NOTICES.md') $docDest -Force
$tessLicense = Join-Path $root 'vendor\tesseract\LICENSE-tesseract.txt'
if (Test-Path $tessLicense) {
    Copy-Item $tessLicense (Join-Path $docDest 'LICENSE-Tesseract.txt') -Force
}

$cli = Join-Path $root 'dist\MedicalOCR\MedicalOCR-CLI.exe'
& $cli --json engine | Out-Null
if ($LASTEXITCODE -ne 0) { throw "L'eseguibile MedicalOCR-CLI.exe non supera il controllo del motore OCR." }

$sizeMb = [math]::Round((Get-ChildItem 'dist\MedicalOCR' -Recurse -File | Measure-Object Length -Sum).Sum / 1MB, 1)
Write-Host "Dimensione cartella distribuita: $sizeMb MB"

if ($SkipInstaller) {
    Write-Host "Installer saltato (-SkipInstaller). Eseguibile: dist\MedicalOCR\MedicalOCR.exe"
    return
}

Write-Host "3/3 - Installer Inno Setup..."
$isccCandidates = @(
    (Get-Command iscc -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source -ErrorAction SilentlyContinue),
    (Join-Path $env:LOCALAPPDATA 'Programs\Inno Setup 6\ISCC.exe'),
    (Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6\ISCC.exe'),
    (Join-Path $env:ProgramFiles 'Inno Setup 6\ISCC.exe')
) | Where-Object { $_ -and (Test-Path $_) }
if (-not $isccCandidates) {
    throw "Inno Setup 6 (ISCC.exe) non trovato. Installa Inno Setup oppure usa -SkipInstaller."
}
$iscc = @($isccCandidates)[0]
& $iscc 'packaging\installer\MedicalOCR.iss' *> 'inno-build.log'
$innoCode = $LASTEXITCODE
Get-Content 'inno-build.log' -Tail 15 | ForEach-Object { Write-Host $_ }
if ($innoCode -ne 0) { throw "Inno Setup non riuscito. Vedi inno-build.log" }
$installer = Join-Path $root 'dist\installer\MedicalOCR-Setup-1.0.0.exe'
if (-not (Test-Path $installer)) { throw "Installer non prodotto: $installer" }
$installerMb = [math]::Round((Get-Item $installer).Length / 1MB, 1)
Write-Host "Build completata."
Write-Host "  Eseguibili: dist\MedicalOCR\MedicalOCR.exe (+ MedicalOCR-CLI.exe)"
Write-Host "  Installer:  $installer ($installerMb MB)"
