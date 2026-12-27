# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec unico per Windows e macOS.

Produce:
  - MedicalOCR.exe / MedicalOCR.app  (interfaccia grafica)
  - MedicalOCR-CLI.exe / MedicalOCR-CLI (diagnostica e test automatici)
e include l'eseguibile Tesseract 5 con i modelli ita/eng/osd.
"""

from pathlib import Path
import sys

from PyInstaller.utils.hooks import collect_submodules

spec_dir = Path(SPECPATH).resolve()
project_root = spec_dir.parent
src_dir = project_root / "src"
resources_dir = src_dir / "medical_ocr" / "resources"
tesseract_dir = project_root / "vendor" / "tesseract"

datas = [(str(resources_dir), "medical_ocr/resources")]
if tesseract_dir.is_dir():
    # Copia l'intera cartella: eseguibile, DLL, tessdata (ita, eng, osd).
    datas.append((str(tesseract_dir), "tesseract"))

hiddenimports = []
# Le importazioni di CLI/GUI sono dinamiche in __main__: le rendiamo esplicite.
hiddenimports += [
    "medical_ocr.app",
    "medical_ocr.cli",
    "medical_ocr.ui.main_window",
    "medical_ocr.ui.setup_dialog",
]

excludes = [
    "tkinter",
    "unittest",
    "pydoc",
    "doctest",
    "pytest",
    "reportlab",
    "PIL",
    "matplotlib",
    "scipy",
    "pandas",
    "IPython",
    "notebook",
    "numpy.tests",
    "numpy.f2py",
    "cv2.gapi",
    # Moduli Qt non usati dall'applicazione (riducono dimensioni e superficie).
    "PySide6.QtNetwork",
    "PySide6.QtSql",
    "PySide6.QtTest",
    "PySide6.QtXml",
    "PySide6.QtPrintSupport",
    "PySide6.QtSvg",
    "PySide6.QtSvgWidgets",
    "PySide6.QtOpenGL",
    "PySide6.QtOpenGLWidgets",
    "PySide6.QtDBus",
    "PySide6.QtDesigner",
    "PySide6.QtHelp",
    "PySide6.QtUiTools",
    "PySide6.QtConcurrent",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtQuickWidgets",
    "PySide6.QtQuickControls2",
]

a = Analysis(
    [str(spec_dir / "launcher.py")],
    pathex=[str(src_dir)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=1,
)

# PyInstaller tratta i DLL della cartella tesseract anche come binari di
# primo livello, duplicandoli. La copia dentro _internal/tesseract è quella
# usata da tesseract.exe: rimuoviamo i duplicati inutili e i componenti non
# impiegati dall'app (ffmpeg di OpenCV, fallback OpenGL software di Qt).
tesseract_root_names = (
    {p.name.lower() for p in tesseract_dir.iterdir() if p.is_file()}
    if tesseract_dir.is_dir()
    else set()
)


def _keep_binary(entry):
    dest = entry[0].replace("\\", "/")
    filename = dest.rsplit("/", 1)[-1].lower()
    if "/" not in dest and filename in tesseract_root_names:
        return False
    if filename.startswith("opencv_videoio_ffmpeg"):
        return False
    if filename == "opengl32sw.dll":
        return False
    return True


a.binaries = [entry for entry in a.binaries if _keep_binary(entry)]

pyz = PYZ(a.pure)

icon_file = resources_dir / "app.ico"
common_exe_kwargs = dict(
    exclude_binaries=True,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(icon_file) if icon_file.exists() else None,
)

exe_gui = EXE(
    pyz,
    a.scripts,
    [],
    name="MedicalOCR",
    **common_exe_kwargs,
)

exe_cli = EXE(
    pyz,
    a.scripts,
    [],
    name="MedicalOCR-CLI",
    **{**common_exe_kwargs, "console": True},
)

coll = COLLECT(
    exe_gui,
    exe_cli,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="MedicalOCR",
)

if sys.platform == "darwin":
    icns_file = project_root / "packaging" / "MedicalOCR.icns"
    app = BUNDLE(
        coll,
        name="MedicalOCR.app",
        icon=str(icns_file) if icns_file.exists() else None,
        bundle_identifier="it.medicalocr.desktop",
        info_plist={
            "CFBundleDisplayName": "Medical OCR",
            "CFBundleName": "Medical OCR",
            "CFBundleShortVersionString": "1.0.0",
            "CFBundleVersion": "1.0.0",
            "NSHighResolutionCapable": True,
            # OpenCV 5.1 (macosx_15_0) e PySide6 6.12 (macosx_14_0): il minimo
            # effettivo per i pin correnti è macOS 15.
            "LSMinimumSystemVersion": "15.0",
            "NSHumanReadableCopyright": "Medical OCR - applicazione locale offline",
        },
    )
