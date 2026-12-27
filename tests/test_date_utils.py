from __future__ import annotations

import pytest

from medical_ocr.date_utils import find_document_date, normalize_date_input


def test_prefers_exam_date_over_report_date():
    text = "Data prelievo: 15/03/2026\nData referto: 16/03/2026"
    assert find_document_date(text) == "2026-03-15"


def test_birth_date_is_not_used_as_document_date():
    text = (
        "Paziente: Mario Rossi Data di nascita: 12/04/1978\n"
        "Data prelievo: 15/03/2026 Data referto: 16/03/2026"
    )
    assert find_document_date(text) == "2026-03-15"


def test_only_birth_date_leaves_date_empty():
    assert find_document_date("Data di nascita: 12/04/1978") == ""


def test_report_label_is_used_when_exam_date_is_absent():
    text = "Data di nascita: 12/04/1978\nData referto: 16/03/2026"
    assert find_document_date(text) == "2026-03-16"


def test_generic_date_fallback_skips_birth_then_uses_next_date():
    text = "Nato il 12/04/1978 - accesso del 15/03/2026"
    assert find_document_date(text) == "2026-03-15"


def test_italian_month_name():
    assert find_document_date("Data esame: 5 marzo 2026") == "2026-03-05"


def test_iso_date_and_impossible_date_are_not_invented():
    assert find_document_date("Data prelievo: 2026-02-30") == ""
    assert find_document_date("Nessuna data nel testo") == ""
    assert find_document_date("") == ""


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("", ""),
        ("2026-03-15", "2026-03-15"),
        ("15/03/2026", "2026-03-15"),
        ("15-03-2026", "2026-03-15"),
        ("15.03.2026", "2026-03-15"),
        ("5 marzo 2026", "2026-03-05"),
        ("  2026/03/15  ", "2026-03-15"),
    ],
)
def test_normalize_date_input_accepts_common_formats(raw, expected):
    assert normalize_date_input(raw) == expected


@pytest.mark.parametrize("raw", ["31/02/2026", "2026-13-01", "domani", "15/03/26"])
def test_normalize_date_input_rejects_invalid_values(raw):
    with pytest.raises(ValueError):
        normalize_date_input(raw)

