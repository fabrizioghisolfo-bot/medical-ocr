"""Genera PDF sanitari SINTETICI per i test (nessun dato di paziente reale).

I documenti prodotti servono a verificare OCR, ricostruzione tabelle, date,
import multipli, duplicati e persistenza. Non sostituiscono i test sui PDF
reali, che vanno eseguiti quando saranno disponibili.
"""

from __future__ import annotations

import io
import json
import shutil
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

try:
    import pymupdf as fitz
except ImportError:  # pragma: no cover
    import fitz

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SAMPLE_DIR = PROJECT_ROOT / "sample_data"

A4_WIDTH, A4_HEIGHT = A4
TABLE_X = 55.0
COL_WIDTHS = (150.0, 75.0, 85.0, 175.0)
HEADER_FILL = HexColor("#E5E7EB")
LINE_COLOR = HexColor("#475569")
TEXT_COLOR = HexColor("#111827")
MUTED_COLOR = HexColor("#475569")


EMOCROMO_ROWS = [
    ("Emoglobina", "14,2", "g/dL", "13,0 - 17,0"),
    ("Globuli rossi", "4,85", "10^6/µL", "4,50 - 5,90"),
    ("Globuli bianchi", "6.200", "/µL", "4.000 - 10.000"),
    ("Piastrine", "245", "10^3/µL", "150 - 400"),
    ("Ematocrito", "42,5", "%", "40,0 - 52,0"),
    ("MCV", "88", "fL", "80 - 100"),
    ("MCH", "29,3", "pg", "27 - 33"),
    ("Colesterolo HDL", "52", "mg/dL", "> 40"),
    ("Colesterolo LDL", "118", "mg/dL", "< 115"),
    ("Glicemia a digiuno", "95", "mg/dL", "70 - 110"),
]

URINE_ROWS = [
    ("Colore", "Giallo", "", "Giallo paglierino"),
    ("Aspetto", "Limpido", "", "Limpido"),
    ("pH", "6,0", "", "5,0 - 8,0"),
    ("Glucosio urine", "Assente", "", "Assente"),
    ("Proteine urine", "10", "mg/dL", "< 15"),
    ("Nitriti", "Negativo", "", "Negativo"),
    ("Leucociti urine", "5", "/µL", "0 - 10"),
]

BIOCHIMICA_ROWS = [
    ("Colesterolo totale", "190", "mg/dL", "< 200"),
    ("Colesterolo HDL", "55", "mg/dL", "> 40"),
    ("Colesterolo LDL", "120", "mg/dL", "< 115"),
    ("Trigliceridi", "110", "mg/dL", "< 150"),
    ("Glicemia a digiuno", "92", "mg/dL", "70 - 110"),
    ("Creatinina", "0,95", "mg/dL", "0,70 - 1,20"),
    ("Acido urico", "5,1", "mg/dL", "3,4 - 7,0"),
    ("TSH", "2,45", "µUI/mL", "0,40 - 4,00"),
]

HEADERS = ("Esame", "Risultato", "Unità", "Valori di riferimento")

DOCUMENTS: list[dict[str, Any]] = [
    {
        "key": "scansionato_rossi",
        "filename": "Referto_Emocromo_Rossi_scansionato.pdf",
        "patient": "Mario Rossi",
        "birth": "12/04/1978",
        "exam_date": "15/03/2026",
        "report_date": "16/03/2026",
        "report_no": "2026-004512",
        "scanned": True,
        "pages": [
            {
                "title": "EMOCROMO",
                "rows": EMOCROMO_ROWS,
                "rule_mode": "grid",
                "rotation": 0.0,
            },
            {
                "title": "ESAME URINE",
                "rows": URINE_ROWS,
                "rule_mode": "horizontal",
                "rotation": 0.18,
            },
        ],
    },
    {
        "key": "digitale_bianchi",
        "filename": "Referto_Digitale_Bianchi.pdf",
        "patient": "Lucia Bianchi",
        "birth": "03/11/1985",
        "exam_date": "02/04/2026",
        "report_date": "03/04/2026",
        "report_no": "2026-005871",
        "scanned": False,
        "pages": [
            {
                "title": "EMOCROMO",
                "rows": EMOCROMO_ROWS,
                "rule_mode": "grid",
                "rotation": 0.0,
            },
            {
                "title": "ASSETTO LIPIDICO E GLICEMICO",
                "rows": BIOCHIMICA_ROWS,
                "rule_mode": "grid",
                "rotation": 0.0,
            },
        ],
    },
]


def _draw_page(
    c: canvas.Canvas,
    doc: dict[str, Any],
    page_spec: dict[str, Any],
    page_no: int,
    total: int,
) -> None:
    width, height = A4_WIDTH, A4_HEIGHT
    left = TABLE_X
    top = height - 36.0

    c.setFillColor(TEXT_COLOR)
    c.setFont("Helvetica-Bold", 10)
    c.drawString(left, top, "CENTRO DIAGNOSTICO SAN RAFFAELE")
    c.setFont("Helvetica", 8.5)
    c.setFillColor(MUTED_COLOR)
    c.drawString(left, top - 13, "Laboratorio di Analisi Cliniche - Via dei Tigli 18 - Milano")
    c.setStrokeColor(LINE_COLOR)
    c.setLineWidth(0.8)
    c.line(left, top - 21, width - left, top - 21)

    c.setFillColor(TEXT_COLOR)
    c.setFont("Helvetica-Bold", 15)
    c.drawString(left, top - 45, "Referto di laboratorio")
    c.setFont("Helvetica", 9)
    c.drawString(left, top - 64, f"Paziente: {doc['patient']}")
    c.drawString(left + 205, top - 64, f"Data di nascita: {doc['birth']}")
    c.drawString(left, top - 78, f"Data prelievo: {doc['exam_date']}")
    c.drawString(left + 180, top - 78, f"Data referto: {doc['report_date']}")
    c.drawString(left + 370, top - 78, f"N. referto: {doc['report_no']}")

    c.setFont("Helvetica-Bold", 11)
    c.drawString(left, top - 110, page_spec["title"])

    table_top = top - 122
    header_height = 24.0
    row_height = 23.0
    rows = page_spec["rows"]
    table_height = header_height + row_height * len(rows)
    table_bottom = table_top - table_height
    right = left + sum(COL_WIDTHS)
    rule_mode = page_spec.get("rule_mode", "grid")

    # Sfondo intestazione
    c.setFillColor(HEADER_FILL)
    c.rect(left, table_top - header_height, right - left, header_height, stroke=0, fill=1)
    c.setFillColor(TEXT_COLOR)
    c.setFont("Helvetica-Bold", 9)
    x = left
    for col_idx, header in enumerate(HEADERS):
        c.drawString(x + 4, table_top - 16, header)
        x += COL_WIDTHS[col_idx]

    # Testo delle righe
    c.setFont("Helvetica", 9.5)
    y = table_top - header_height
    for row in rows:
        x = left
        for col_idx, cell in enumerate(row):
            c.drawString(x + 4, y - 15, str(cell))
            x += COL_WIDTHS[col_idx]
        y -= row_height

    # Linee della tabella
    c.setStrokeColor(LINE_COLOR)
    if rule_mode == "grid":
        c.setLineWidth(0.55)
        c.rect(left, table_bottom, right - left, table_height, stroke=1, fill=0)
        x = left
        for col_width in COL_WIDTHS[:-1]:
            x += col_width
            c.line(x, table_bottom, x, table_top)
        c.line(left, table_top - header_height, right, table_top - header_height)
        for row_idx in range(1, len(rows) + 1):
            y_line = table_top - header_height - row_idx * row_height
            c.line(left, y_line, right, y_line)
    else:
        c.setLineWidth(0.7)
        c.line(left, table_top, right, table_top)
        c.line(left, table_top - header_height, right, table_top - header_height)
        c.line(left, table_bottom, right, table_bottom)

    # Piè di pagina e note
    note_y = table_bottom - 30
    if table_bottom > 100:
        c.setFont("Helvetica-Oblique", 7.5)
        c.setFillColor(MUTED_COLOR)
        c.drawString(
            left,
            note_y,
            "Documento sintetico generato per i test di Medical OCR - nessun dato reale.",
        )
        c.drawString(
            left,
            note_y - 11,
            "I valori non devono essere utilizzati per finalità cliniche.",
        )
    c.setFont("Helvetica", 8)
    c.drawRightString(
        width - left, 28, f"Pagina {page_no} di {total}"
    )
    c.showPage()


def _build_vector_pdf(doc: dict[str, Any], target: Path) -> None:
    c = canvas.Canvas(str(target), pagesize=A4)
    c.setTitle(f"Referto sintetico - {doc['patient']}")
    c.setAuthor("Medical OCR sample factory")
    total = len(doc["pages"])
    for page_no, page_spec in enumerate(doc["pages"], start=1):
        _draw_page(c, doc, page_spec, page_no, total)
    c.save()


def _rasterize_and_embed(
    vector_pdf: Path,
    target: Path,
    rotations: list[float],
    dpi: int = 300,
    seed: int = 20260315,
) -> None:
    """Simula una scansione: rasterizza, aggiunge rumore/rotazione e incorpora come immagine."""

    source = fitz.open(vector_pdf)
    out = fitz.open()
    zoom = dpi / 72.0
    try:
        for idx, page in enumerate(source):
            pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
            arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3).copy()
            noise_rng = np.random.default_rng(seed + idx)
            noise = noise_rng.normal(0.0, 2.2, (pix.height, pix.width)).astype(np.float32)
            noisy = np.clip(arr.astype(np.float32) + noise[:, :, None], 0, 255).astype(np.uint8)
            image = Image.fromarray(noisy, mode="RGB")
            angle = rotations[idx] if idx < len(rotations) else 0.0
            if abs(angle) > 1e-6:
                image = image.rotate(
                    angle, resample=Image.Resampling.BICUBIC, expand=False, fillcolor=(255, 255, 255)
                )
            buffer = io.BytesIO()
            image.save(buffer, format="JPEG", quality=92, optimize=True)
            image_bytes = buffer.getvalue()
            target_page = out.new_page(width=page.rect.width, height=page.rect.height)
            target_page.insert_image(target_page.rect, stream=image_bytes)
        out.save(target, garbage=4, deflate=True)
    finally:
        out.close()
        source.close()


def generate_samples(output_dir: str | Path = SAMPLE_DIR) -> dict[str, Any]:
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, Any] = {"documents": []}
    work_dir = Path(tempfile.mkdtemp(prefix="medical_ocr_samples_"))
    try:
        for doc in DOCUMENTS:
            vector_path = work_dir / f"{doc['key']}_vettoriale.pdf"
            _build_vector_pdf(doc, vector_path)
            target = output / doc["filename"]
            rotations = [float(page.get("rotation", 0.0)) for page in doc["pages"]]
            if doc["scanned"]:
                _rasterize_and_embed(vector_path, target, rotations)
            else:
                shutil.copyfile(vector_path, target)
            manifest["documents"].append(
                {
                    "key": doc["key"],
                    "filename": doc["filename"],
                    "patient": doc["patient"],
                    "scanned": bool(doc["scanned"]),
                    "exam_date": doc["exam_date"],
                    "exam_date_iso": _iso_from_it(doc["exam_date"]),
                    "report_date": doc["report_date"],
                    "pages": [
                        {
                            "page": idx,
                            "title": page["title"],
                            "rule_mode": page["rule_mode"],
                            "rows": [list(row) for row in page["rows"]],
                        }
                        for idx, page in enumerate(doc["pages"], start=1)
                    ],
                }
            )
        scanned = output / "Referto_Emocromo_Rossi_scansionato.pdf"
        duplicate = output / "Referto_Emocromo_Rossi_copia.pdf"
        if scanned.exists():
            shutil.copyfile(scanned, duplicate)
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)
    manifest_path = output / "ground_truth.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def _iso_from_it(value: str) -> str:
    day, month, year = value.split("/")
    return f"{year}-{month}-{day}"


if __name__ == "__main__":
    data = generate_samples()
    print(f"Generati {len(data['documents'])} documenti sintetici in {SAMPLE_DIR}")
    for item in data["documents"]:
        print(f" - {item['filename']} ({'scansionato' if item['scanned'] else 'digitale'})")
    print(" - Referto_Emocromo_Rossi_copia.pdf (copia identica per test duplicati)")
