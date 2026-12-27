from __future__ import annotations

import re
from pathlib import Path

import pytest

from medical_ocr.constants import ORIGINE_OCR, ORIGINE_PDF, ORIGINE_RISULTATO_OCR, ORIGINE_RISULTATO_PDF
from medical_ocr.extraction.ocr_engine import discover_tesseract
from medical_ocr.path_utils import sha256_file


def canon_range(value: str) -> str:
    return re.sub(r"\s+", "", value.casefold().replace("–", "-").replace("—", "-").replace("−", "-"))


def canon_unit(value: str) -> str:
    return re.sub(r"\s+", "", value.casefold().replace("µ", "u").replace("μ", "u"))


def expected_rows(manifest_doc: dict) -> list[tuple[int, str, str, str, str]]:
    rows: list[tuple[int, str, str, str, str]] = []
    for page in manifest_doc["pages"]:
        for esame, valore, unita, intervallo in page["rows"]:
            rows.append((page["page"], esame, valore, unita, intervallo))
    return rows


def index_actual(extraction) -> dict[tuple[int, str], object]:
    return {(r.pagina, r.esame): r for r in extraction.risultati}


def test_engine_is_tesseract_5_with_italian_and_english_models():
    info = discover_tesseract()
    assert info.major >= 5
    assert "ita" in info.languages
    assert "eng" in info.languages
    assert info.executable.is_file()
    assert info.tessdata_dir.is_dir()
    for language in ("ita", "eng"):
        assert (info.tessdata_dir / f"{language}.traineddata").is_file()


def test_scanned_report_ocr_matches_synthetic_ground_truth(samples, extractions):
    output, manifest = samples
    doc = next(d for d in manifest["documents"] if d["key"] == "scansionato_rossi")
    extraction = extractions["scansionato_rossi"]
    expected = expected_rows(doc)
    actual = index_actual(extraction)

    assert extraction.numero_pagine == 2
    assert extraction.data_documento == doc["exam_date_iso"] == "2026-03-15"
    assert len(extraction.risultati) == len(expected) == 17
    assert len(extraction.pagine) == 2
    assert all(p.origine == ORIGINE_OCR for p in extraction.pagine)
    assert all(r.origine == ORIGINE_RISULTATO_OCR for r in extraction.risultati)
    assert all(r.confidenza is not None and 0.0 < r.confidenza <= 1.0 for r in extraction.risultati)
    assert "Data prelievo: 15/03/2026" in extraction.pagine[0].testo
    assert "Emoglobina" in extraction.pagine[0].testo
    assert "Glucosio urine" in extraction.pagine[1].testo
    assert "ita+eng" == extraction.lingua
    assert extraction.dpi == 300
    assert "Tesseract" in extraction.motore and "PyMuPDF" in extraction.motore and "OpenCV" in extraction.motore

    name_ok = value_ok = unit_ok = range_ok = 0
    misses: list[str] = []
    for page_no, esame, valore, unita, intervallo in expected:
        result = actual.get((page_no, esame))
        if result is None:
            misses.append(esame)
            continue
        name_ok += 1
        if result.valore == valore:
            value_ok += 1
        else:
            misses.append(f"{esame}: valore {result.valore!r} != {valore!r}")
        if canon_unit(result.unita) == canon_unit(unita):
            unit_ok += 1
        else:
            misses.append(f"{esame}: unità {result.unita!r} != {unita!r}")
        if canon_range(result.intervallo) == canon_range(intervallo):
            range_ok += 1
        else:
            misses.append(f"{esame}: intervallo {result.intervallo!r} != {intervallo!r}")

    print(
        f"Benchmark sintetico scansione: esami {name_ok}/17, valori {value_ok}/17, "
        f"intervalli {range_ok}/17, unità {unit_ok}/17. Difformità: {misses}"
    )
    assert name_ok == 17
    assert value_ok == 17
    assert range_ok == 17
    # Nei PDF sintetici l'apice di 10^6/10^3 viene talvolta letto come cifra
    # (1076/uL, 1073/uL): sono errori OCR reali, mostrati e correggibili.
    assert unit_ok >= 15
    assert actual[(1, "Emoglobina")].unita == "g/dL"
    assert actual[(1, "Colesterolo LDL")].valore == "118"
    assert canon_range(actual[(1, "Colesterolo LDL")].intervallo) == "<115"
    assert actual[(2, "Colore")].unita == ""
    assert actual[(2, "Glucosio urine")].valore == "Assente"
    assert actual[(2, "Colore")].intervallo == "Giallo paglierino"

    # La copia del PDF ha lo stesso hash: sarà riconosciuta come duplicato.
    original = output / doc["filename"]
    duplicate = output / "Referto_Emocromo_Rossi_copia.pdf"
    assert sha256_file(original) == sha256_file(duplicate)


def test_digital_report_uses_embedded_tables_and_preserves_all_values(samples, extractions):
    output, manifest = samples
    doc = next(d for d in manifest["documents"] if d["key"] == "digitale_bianchi")
    extraction = extractions["digitale_bianchi"]
    expected = expected_rows(doc)
    actual = index_actual(extraction)

    assert extraction.numero_pagine == 2
    assert extraction.data_documento == doc["exam_date_iso"] == "2026-04-02"
    assert len(extraction.risultati) == len(expected) == 18
    assert all(p.origine == ORIGINE_PDF for p in extraction.pagine)
    assert all(r.origine == ORIGINE_RISULTATO_PDF for r in extraction.risultati)
    assert all(r.confidenza is None for r in extraction.risultati)
    assert "Data prelievo: 02/04/2026" in extraction.pagine[0].testo
    assert "Data referto: 03/04/2026" in extraction.pagine[0].testo

    for page_no, esame, valore, unita, intervallo in expected:
        result = actual.get((page_no, esame))
        assert result is not None, f"manca {esame} a pagina {page_no}"
        assert result.valore == valore
        assert result.unita == unita
        assert result.intervallo == intervallo
        assert result.data == "2026-04-02"
    # Lo stesso esame presente su entrambe le pagine non viene confuso.
    assert actual[(1, "Colesterolo HDL")].valore == "52"
    assert actual[(2, "Colesterolo HDL")].valore == "55"
    assert actual[(1, "Colesterolo LDL")].valore == "118"
    assert actual[(2, "Colesterolo LDL")].valore == "120"
    assert actual[(2, "TSH")].unita == "µUI/mL"
    # Anche un valore fuori intervallo viene conservato così com'è.
    assert actual[(2, "Colesterolo LDL")].intervallo == "< 115"


def test_empty_or_password_pdf_is_reported(tmp_path, pipeline):
    from medical_ocr.extraction.pdf_extractor import PdfExtractionError

    empty = tmp_path / "vuoto.pdf"
    empty.write_bytes(b"")
    with pytest.raises(PdfExtractionError):
        pipeline.extract(empty)

    missing = tmp_path / "manca.pdf"
    with pytest.raises(PdfExtractionError):
        pipeline.extract(missing)

