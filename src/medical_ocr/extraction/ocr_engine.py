"""Wrapper subprocess per Tesseract 5, senza rete e senza servizi esterni."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from ..constants import DEFAULT_OCR_LANG
from ..models import WordToken


class OcrError(RuntimeError):
    pass


_VERSION_RE = re.compile(r"tesseract\s+v?(\d+(?:\.\d+)*)", re.IGNORECASE)


def _creation_flags() -> int:
    if os.name == "nt":
        return int(getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return 0


def _run_console(cmd: list[str], timeout: float = 30.0) -> subprocess.CompletedProcess[bytes]:
    try:
        return subprocess.run(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
            creationflags=_creation_flags(),
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise OcrError(f"Impossibile eseguire Tesseract ({cmd[0]}): {exc}") from exc


@dataclass(frozen=True)
class TesseractInfo:
    executable: Path
    tessdata_dir: Path
    version: str
    major: int
    languages: tuple[str, ...]

    @property
    def display_version(self) -> str:
        return f"Tesseract {self.version}"


def _probe(exe: Path, tessdata_dir: Path) -> TesseractInfo:
    if not exe.is_file():
        raise OcrError(f"Eseguibile Tesseract non trovato: {exe}")
    if not tessdata_dir.is_dir():
        raise OcrError(f"Cartella modelli Tesseract non trovata: {tessdata_dir}")
    version_proc = _run_console([str(exe), "--version"])
    version_text = (version_proc.stdout + version_proc.stderr).decode("utf-8", "replace")
    match = _VERSION_RE.search(version_text)
    if version_proc.returncode != 0 or not match:
        raise OcrError(f"Tesseract non eseguibile correttamente: {version_text.strip()[:300]}")
    version = match.group(1)
    major = int(version.split(".")[0])
    if major < 5:
        raise OcrError(
            f"Tesseract {version} non supportato: è richiesto Tesseract OCR 5 o successivo."
        )
    lang_proc = _run_console(
        [str(exe), "--tessdata-dir", str(tessdata_dir), "--list-langs"]
    )
    text = (lang_proc.stdout + lang_proc.stderr).decode("utf-8", "replace")
    if "List of available languages" not in text:
        raise OcrError(
            f"Impossibile leggere i modelli OCR da {tessdata_dir}: {text.strip()[:300]}"
        )
    languages: list[str] = []
    lines = text.splitlines()
    for idx, line in enumerate(lines):
        if line.strip().endswith(":") and "List of available languages" in line:
            for lang_line in lines[idx + 1 :]:
                token = lang_line.strip()
                if not token or " " in token:
                    continue
                languages.append(token)
            break
    return TesseractInfo(
        executable=exe,
        tessdata_dir=tessdata_dir,
        version=version,
        major=major,
        languages=tuple(languages),
    )


def _bundle_tesseract_roots() -> list[Path]:
    roots: list[Path] = []
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            base = Path(meipass)
            roots.extend(
                [
                    base / "tesseract",
                    base / "Resources" / "tesseract",
                    base.parent / "Resources" / "tesseract",
                ]
            )
        roots.append(Path(sys.executable).resolve().parent / "tesseract")
    # Sorgente: <progetto>/src/medical_ocr/extraction/ocr_engine.py
    project_root = Path(__file__).resolve().parents[3]
    roots.append(project_root / "vendor" / "tesseract")
    # Fallback quando il pacchetto viene installato senza sorgenti del progetto.
    roots.append(Path(__file__).resolve().parent.parent / "tesseract")
    unique: list[Path] = []
    for root in roots:
        if root not in unique:
            unique.append(root)
    return unique


def _system_tesseract_candidates() -> list[Path]:
    candidates: list[Path] = []
    if sys.platform == "win32":
        for env_name in ("ProgramFiles", "ProgramFiles(x86)"):
            base = os.environ.get(env_name)
            if base:
                candidates.append(Path(base) / "Tesseract-OCR" / "tesseract.exe")
        local = os.environ.get("LOCALAPPDATA")
        if local:
            candidates.append(
                Path(local) / "Programs" / "Tesseract-OCR" / "tesseract.exe"
            )
    elif sys.platform == "darwin":
        candidates.extend(
            [
                Path("/opt/homebrew/bin/tesseract"),
                Path("/usr/local/bin/tesseract"),
                Path("/opt/local/bin/tesseract"),
            ]
        )
    else:
        candidates.extend([Path("/usr/bin/tesseract"), Path("/usr/local/bin/tesseract")])
    from_path = shutil.which("tesseract")
    if from_path:
        candidates.append(Path(from_path))
    return candidates


def _tessdata_candidates(exe: Path) -> list[Path]:
    candidates: list[Path] = []
    env_data = os.environ.get("MEDICAL_OCR_TESSDATA_DIR")
    if env_data:
        candidates.append(Path(env_data).expanduser())
    env_prefix = os.environ.get("TESSDATA_PREFIX")
    if env_prefix:
        candidates.append(Path(env_prefix).expanduser())
    candidates.extend(
        [
            exe.parent / "tessdata",
            exe.parent.parent / "share" / "tessdata",
            exe.parent.parent / "share" / "tesseract-ocr" / "5" / "tessdata",
            exe.parent.parent / "share" / "tesseract-ocr" / "4.00" / "tessdata",
            Path("/usr/share/tesseract-ocr/5/tessdata"),
            Path("/usr/share/tesseract-ocr/4.00/tessdata"),
            Path("/opt/homebrew/share/tessdata"),
            Path("/usr/local/share/tessdata"),
        ]
    )
    unique: list[Path] = []
    for candidate in candidates:
        if candidate not in unique:
            unique.append(candidate)
    return unique


def discover_tesseract(
    executable: str | os.PathLike[str] | None = None,
    tessdata_dir: str | os.PathLike[str] | None = None,
    required_languages: tuple[str, ...] = ("ita", "eng"),
) -> TesseractInfo:
    """Trova Tesseract 5 con i modelli richiesti, preferendo la copia inclusa.

    Ordine: variabili d'ambiente/argomenti espliciti, copia inclusa nell'app,
    installazione di sistema, PATH. Vengono scartate le installazioni prive di
    tutti i modelli richiesti.
    """

    env_exe = executable or os.environ.get("MEDICAL_OCR_TESSERACT_EXE")
    env_data = tessdata_dir or os.environ.get("MEDICAL_OCR_TESSDATA_DIR")
    exe_candidates: list[Path] = []
    if env_exe:
        exe_candidates.append(Path(env_exe).expanduser())
    for root in _bundle_tesseract_roots():
        exe_candidates.append(root / ("tesseract.exe" if os.name == "nt" else "tesseract"))
    exe_candidates.extend(_system_tesseract_candidates())

    seen_exe: set[Path] = set()
    attempts: list[str] = []
    for exe in exe_candidates:
        try:
            exe_resolved = exe.resolve()
        except OSError:
            exe_resolved = exe
        if exe_resolved in seen_exe:
            continue
        seen_exe.add(exe_resolved)
        if not exe.is_file():
            continue
        data_candidates = (
            [Path(env_data).expanduser()] if env_data else _tessdata_candidates(exe)
        )
        seen_data: set[Path] = set()
        for data_dir in data_candidates:
            try:
                data_resolved = data_dir.resolve()
            except OSError:
                data_resolved = data_dir
            if data_resolved in seen_data:
                continue
            seen_data.add(data_resolved)
            if not data_dir.is_dir():
                continue
            try:
                info = _probe(exe, data_dir)
            except OcrError as exc:
                attempts.append(str(exc))
                continue
            missing = [lang for lang in required_languages if lang not in info.languages]
            if missing:
                attempts.append(
                    f"{exe} ({data_dir}): modelli mancanti {', '.join(missing)}"
                )
                continue
            return info

    detail = ""
    if attempts:
        detail = " Dettagli: " + " | ".join(attempts[:3])
    raise OcrError(
        "Tesseract OCR 5 con i modelli richiesti ("
        + ", ".join(required_languages)
        + ") non è disponibile. Installa Tesseract 5 e i modelli lingua, oppure usa "
        "la versione distribuita di Medical OCR che li include."
        + detail
    )


def _parse_tsv(text: str) -> list[WordToken]:
    lines = text.splitlines()
    if not lines:
        return []
    header = lines[0].split("\t")
    try:
        idx = {name: header.index(name) for name in ("level", "left", "top", "width", "height", "conf", "text")}
    except ValueError as exc:
        raise OcrError("Risposta TSV di Tesseract non valida (intestazione inattesa).") from exc
    idx_block = header.index("block_num") if "block_num" in header else -1
    idx_par = header.index("par_num") if "par_num" in header else -1
    idx_line = header.index("line_num") if "line_num" in header else -1
    words: list[WordToken] = []
    for raw_line in lines[1:]:
        if not raw_line.strip():
            continue
        parts = raw_line.split("\t")
        if len(parts) <= max(idx.values()):
            continue
        if parts[idx["level"]] != "5":
            continue
        word = parts[idx["text"]].strip()
        if not word:
            continue
        try:
            left = int(parts[idx["left"]])
            top = int(parts[idx["top"]])
            width = int(parts[idx["width"]])
            height = int(parts[idx["height"]])
            conf_raw = float(parts[idx["conf"]])
        except ValueError:
            continue
        conf = None if conf_raw < 0 else max(0.0, min(1.0, conf_raw / 100.0))
        words.append(
            WordToken(
                text=word,
                left=float(left),
                top=float(top),
                right=float(left + width),
                bottom=float(top + height),
                conf=conf,
                block=int(parts[idx_block]) if idx_block >= 0 else 0,
                par=int(parts[idx_par]) if idx_par >= 0 else 0,
                line=int(parts[idx_line]) if idx_line >= 0 else 0,
            )
        )
    return words


@dataclass
class OcrEngine:
    """Motore OCR basato su Tesseract 5 (eseguibile incluso nella distribuzione)."""

    info: TesseractInfo
    languages: str = DEFAULT_OCR_LANG
    # PSM 3 (segmentazione automatica) si è dimostrato più affidabile di PSM 6
    # sulle tabelle con linee: PSM 6 può saltare intere righe.
    psm: int = 3
    timeout: float = 240.0

    @classmethod
    def discover(
        cls,
        required_languages: tuple[str, ...] = ("ita", "eng"),
        languages: str = DEFAULT_OCR_LANG,
    ) -> "OcrEngine":
        return cls(info=discover_tesseract(required_languages=required_languages), languages=languages)

    def run_tsv(
        self,
        image: np.ndarray,
        *,
        psm: int | None = None,
        languages: str | None = None,
    ) -> list[WordToken]:
        if image is None or image.size == 0:
            return []
        if image.ndim == 3:
            image = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        if image.dtype != np.uint8:
            image = np.clip(image, 0, 255).astype(np.uint8)
        ok, encoded = cv2.imencode(".png", image)
        if not ok:
            raise OcrError("Impossibile codificare l'immagine per l'OCR.")
        cmd = [
            str(self.info.executable),
            "stdin",
            "stdout",
            "--tessdata-dir",
            str(self.info.tessdata_dir),
            "-l",
            languages or self.languages,
            "--psm",
            str(self.psm if psm is None else psm),
            "-c",
            "preserve_interword_spaces=1",
            "tsv",
        ]
        env = os.environ.copy()
        env["OMP_THREAD_LIMIT"] = "1"
        env["TESSDATA_PREFIX"] = str(self.info.tessdata_dir)
        try:
            proc = subprocess.run(
                cmd,
                input=encoded.tobytes(),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=self.timeout,
                env=env,
                creationflags=_creation_flags(),
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise OcrError(
                f"Tesseract ha impiegato troppo tempo ({self.timeout:.0f} secondi)."
            ) from exc
        except OSError as exc:
            raise OcrError(f"Impossibile avviare Tesseract: {exc}") from exc
        if proc.returncode != 0:
            err = proc.stderr.decode("utf-8", "replace").strip()
            raise OcrError(f"Tesseract ha restituito un errore: {err[:600]}")
        return _parse_tsv(proc.stdout.decode("utf-8", "replace"))
