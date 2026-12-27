from __future__ import annotations

import pytest

from medical_ocr.extraction.table_extractor import (
    TableRow,
    _parse_free_line,
    classify_header_cell,
    free_text_results,
    group_words_into_lines,
    lines_to_results,
    rows_to_results,
    split_embedded_unit_range,
)
from medical_ocr.models import WordToken


def word(text: str, left: float, top: float, width: float = 60, height: float = 20, conf: float | None = 0.9) -> WordToken:
    return WordToken(
        text=text,
        left=left,
        top=top,
        right=left + width,
        bottom=top + height,
        conf=conf,
    )


def test_rows_with_header_and_multiple_sections_are_parsed():
    header = ["Esame", "Risultato", "Unità", "Valori di riferimento"]
    rows = [
        TableRow(header, 0.95, " | ".join(header)),
        TableRow(["Emoglobina", "14,2", "g/dL", "13,0 - 17,0"], 0.93, "Emoglobina | 14,2 | g/dL | 13,0 - 17,0"),
        TableRow(["Glucosio", "95", "mg/dL", "70 - 110"], 0.92, "Glucosio | 95 | mg/dL | 70 - 110"),
        TableRow(header, 0.95, " | ".join(header)),
        TableRow(["Colesterolo LDL", "999", "mg/dL", "< 115"], 0.91, "Colesterolo LDL | 999 | mg/dL | < 115"),
        TableRow(["Note", "nessuna", "", ""], 0.90, "Note | nessuna"),
    ]
    results = rows_to_results(rows, pagina=2, data="2026-03-15", origine="OCR")
    assert [(r.esame, r.valore, r.unita, r.intervallo) for r in results] == [
        ("Emoglobina", "14,2", "g/dL", "13,0 - 17,0"),
        ("Glucosio", "95", "mg/dL", "70 - 110"),
        ("Colesterolo LDL", "999", "mg/dL", "< 115"),
    ]
    assert all(r.pagina == 2 and r.data == "2026-03-15" for r in results)
    # Nessuna correzione in base alla plausibilità clinica.
    assert results[2].valore == "999"


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("Esame", "esame"),
        ("Parametro", "esame"),
        ("Risultato", "valore"),
        ("Valore", "valore"),
        ("Unità", "unita"),
        ("U.M.", "unita"),
        ("Valori di riferimento", "intervallo"),
        ("Intervallo di riferimento", "intervallo"),
        ("Range", "intervallo"),
        ("Note", None),
    ],
)
def test_header_cell_classification(header, expected):
    assert classify_header_cell(header) == expected


@pytest.mark.parametrize(
    ("valore", "unita", "intervallo", "expected"),
    [
        ("95 mg/dL 70 - 110", "", "", ("95", "mg/dL", "70 - 110")),
        ("52 mg/dL > 40", "", "", ("52", "mg/dL", "> 40")),
        ("10 mg/dL < 15", "", "", ("10", "mg/dL", "< 15")),
        ("14,2", "g/dL", "13,0 - 17,0", ("14,2", "g/dL", "13,0 - 17,0")),
        ("6,200", "/µL", "4.000 - 10.000", ("6,200", "/µL", "4.000 - 10.000")),
        ("Giallo", "", "Giallo paglierino", ("Giallo", "", "Giallo paglierino")),
        ("18 mg/dL 0 - 10", "", "0 - 10", ("18", "mg/dL", "0 - 10")),
    ],
)
def test_split_embedded_unit_range_does_not_alter_digits(valore, unita, intervallo, expected):
    assert split_embedded_unit_range(valore, unita, intervallo) == expected


def test_only_two_columns_splits_embedded_unit_and_range():
    rows = [
        TableRow(["Esame", "Risultato"]),
        TableRow(["Glucosio", "95 mg/dL 70 - 110"]),
        TableRow(["Colesterolo HDL", "52 mg/dL > 40"]),
        TableRow(["Colesterolo LDL", "118 mg/dL 0 - 115"]),
    ]
    results = rows_to_results(rows, pagina=1, origine="OCR")
    assert [(r.esame, r.valore, r.unita, r.intervallo) for r in results] == [
        ("Glucosio", "95", "mg/dL", "70 - 110"),
        ("Colesterolo HDL", "52", "mg/dL", "> 40"),
        ("Colesterolo LDL", "118", "mg/dL", "0 - 115"),
    ]


def test_headerless_rows_use_default_order_and_three_column_heuristic():
    four = [
        TableRow(["Emoglobina", "14,2", "g/dL", "13,0 - 17,0"]),
        TableRow(["Piastrine", "245", "10^3/µL", "150 - 400"]),
    ]
    res4 = rows_to_results(four, pagina=1, origine="OCR")
    assert [(r.esame, r.valore, r.unita, r.intervallo) for r in res4] == [
        ("Emoglobina", "14,2", "g/dL", "13,0 - 17,0"),
        ("Piastrine", "245", "10^3/µL", "150 - 400"),
    ]
    three = [
        TableRow(["Emoglobina", "14,2", "13,0 - 17,0"]),
        TableRow(["Piastrine", "245", "150 - 400"]),
    ]
    res3 = rows_to_results(three, pagina=1, origine="OCR")
    assert res3[0].unita == ""
    assert res3[0].intervallo == "13,0 - 17,0"


def test_line_words_are_ordered_left_to_right_even_with_vertical_jitter():
    # Regressione: "-" aveva un top leggermente diverso e finiva in fondo.
    words = [
        word("17,0", 165, 100, 55),
        word("-", 150, 105, 8, 8),
        word("13,0", 100, 100, 45),
    ]
    lines = group_words_into_lines(words)
    assert len(lines) == 1
    assert lines[0].text == "13,0 - 17,0"


def _line(words: list[WordToken]):
    lines = group_words_into_lines(words)
    assert len(lines) == 1
    return lines[0]


def test_word_level_header_reconstruction_and_ranges():
    header = _line(
        [
            word("Esame", 50, 100, 60),
            word("Risultato", 300, 100, 80),
            word("Unità", 500, 100, 55),
            word("Valori", 700, 100, 55),
            word("di", 760, 100, 25),
            word("riferimento", 790, 100, 110),
        ]
    )
    row1 = _line(
        [
            word("Emoglobina", 52, 150, 110),
            word("14,2", 310, 150, 45),
            word("g/dL", 510, 150, 50),
            word("13,0", 710, 150, 45),
            word("-", 755, 156, 8, 8),
            word("17,0", 765, 150, 45),
        ]
    )
    row2 = _line(
        [
            word("Proteine", 52, 200, 80),
            word("10", 320, 200, 30),
            word("mg/dL", 510, 200, 50),
            word("<", 710, 200, 20),
            word("15", 735, 200, 30),
        ]
    )
    results = lines_to_results([header, row1, row2], pagina=1, origine="OCR")
    assert len(results) == 2
    assert (results[0].esame, results[0].valore, results[0].unita, results[0].intervallo) == (
        "Emoglobina",
        "14,2",
        "g/dL",
        "13,0 - 17,0",
    )
    assert (results[1].esame, results[1].valore, results[1].unita, results[1].intervallo) == (
        "Proteine",
        "10",
        "mg/dL",
        "< 15",
    )


def test_free_text_fallback_and_no_false_positive_on_dates():
    lines = [
        "Data prelievo: 15/03/2026",
        "Paziente: Mario Rossi",
        "Glucosio 95 mg/dL 70 - 110",
        "Colesterolo LDL 999 mg/dL < 115",
        "Proteine urine 10 mg/dL < 15",
    ]
    results = free_text_results(lines, pagina=1, origine="OCR")
    assert [(r.esame, r.valore, r.unita, r.intervallo) for r in results] == [
        ("Glucosio", "95", "mg/dL", "70 - 110"),
        ("Colesterolo LDL", "999", "mg/dL", "< 115"),
        ("Proteine urine", "10", "mg/dL", "< 15"),
    ]
    assert _parse_free_line("Data prelievo: 15/03/2026") is None


def test_invalid_values_or_empty_names_are_not_turned_into_results():
    rows = [
        TableRow(["Esame", "Risultato", "Unità", "Valori di riferimento"]),
        TableRow(["", "10", "mg/dL", "0 - 20"]),
        TableRow(["Data prelievo", "15/03/2026", "", ""]),
        TableRow(["Riga strana", "questo è un testo troppo lungo per essere un valore clinico", "", ""]),
    ]
    assert rows_to_results(rows, pagina=1, origine="OCR") == []

