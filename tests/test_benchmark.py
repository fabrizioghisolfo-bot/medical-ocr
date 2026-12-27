from __future__ import annotations

import json

from benchmark_pdf import (
    canon_range,
    canon_unit,
    format_report,
    load_ground_truth,
    score_results,
)
from medical_ocr.models import ExtractedResult


def _gt(page=1, esame="Emoglobina", valore="14,2", unita="g/dL", intervallo="13,0 - 17,0", data="2026-03-15"):
    return {
        "pagina": page,
        "esame": esame,
        "valore": valore,
        "unita": unita,
        "intervallo": intervallo,
        "data": data,
    }


def _actual(page=1, esame="Emoglobina", valore="14,2", unita="g/dL", intervallo="13,0 - 17,0", data="2026-03-15", conf=0.9):
    return ExtractedResult(
        esame=esame,
        valore=valore,
        unita=unita,
        intervallo=intervallo,
        data=data,
        pagina=page,
        confidenza=conf,
        origine="OCR",
    )


def test_canonical_comparisons_ignore_typographic_differences_only():
    assert canon_unit("µUI/mL") == canon_unit("uUI / mL")
    assert canon_range("13,0 – 17,0") == canon_range("13,0 - 17,0")
    assert canon_range("< 115") == canon_range("<115")
    # I numeri e i separatori decimali restano significativi.
    assert canon_range("0,5 - 1,0") != canon_range("0.5 - 1.0")


def test_load_ground_truth_csv_with_bom_and_semicolon(tmp_path):
    path = tmp_path / "gt.csv"
    path.write_text(
        "\ufeffpagina;esame;valore;unita;intervallo;data\n"
        "1;Emoglobina;14,2;g/dL;13,0 - 17,0;15/03/2026\n"
        "2;Colore;Giallo;;Giallo paglierino;\n",
        encoding="utf-8",
    )
    rows = load_ground_truth(path)
    assert rows[0] == _gt(data="2026-03-15")
    assert rows[1]["esame"] == "Colore"
    assert rows[1]["pagina"] == 2
    assert rows[1]["valore"] == "Giallo"
    assert rows[1]["unita"] == ""
    assert rows[1]["data"] == ""


def test_load_ground_truth_csv_with_comma_and_json(tmp_path):
    csv_path = tmp_path / "gt_comma.csv"
    csv_path.write_text(
        "Pagina,Esame,Valore,Unità,Intervallo,Data\n"
        '1,"Colesterolo HDL",52,mg/dL,"> 40",2026-03-15\n',
        encoding="utf-8",
    )
    rows = load_ground_truth(csv_path)
    assert rows == [_gt(esame="Colesterolo HDL", valore="52", unita="mg/dL", intervallo="> 40")]

    json_path = tmp_path / "gt.json"
    json_path.write_text(
        json.dumps({"risultati": [{"pagina": 1, "esame": "pH", "valore": "6,0", "data": "2026-03-15"}]}),
        encoding="utf-8",
    )
    rows_json = load_ground_truth(json_path)
    assert rows_json[0]["esame"] == "pH"
    assert rows_json[0]["unita"] == "" and rows_json[0]["intervallo"] == ""


def test_score_reports_tp_fp_fn_and_field_accuracy():
    expected = [
        _gt(),
        _gt(esame="Proteine urine", valore="10", unita="mg/dL", intervallo="< 15"),
        _gt(esame="Assente dal PDF", valore="5", unita="U/L", intervallo="0 - 10"),
    ]
    actual = [
        _actual(),
        _actual(esame="Proteine urine", valore="10", unita="mg/dL", intervallo="< 15"),
        _actual(esame="Riga in più", valore="99", unita="U/L", intervallo="0 - 100"),
    ]
    report = score_results(expected, actual, actual_document_date="2026-03-15", expected_document_date="2026-03-15")
    assert (report["attesi"], report["estratti"], report["tp"], report["fp"], report["fn"]) == (3, 3, 2, 1, 1)
    assert report["precision"] == 2 / 3
    assert report["recall"] == 2 / 3
    assert report["accuratezza_campi"]["esame"]["correct"] == 2
    assert report["accuratezza_campi"]["valore"]["correct"] == 2
    assert report["accuratezza_campi"]["unita"]["correct"] == 2
    assert report["accuratezza_campi"]["intervallo"]["correct"] == 2
    assert report["accuratezza_campi"]["data"]["correct"] == 2
    assert report["accuratezza_campi"]["data"]["total"] == 3
    assert report["data_documento"]["corretta"] is True
    states = [d["stato"] for d in report["dettagli"]]
    assert states.count("ok") == 2
    assert "mancante" in states and "extra" in states
    text = format_report(report, "referto.pdf", "gt.csv")
    assert "MANCANTE" in text and "EXTRA" in text


def test_score_detects_unit_and_range_mismatch_without_hiding_it():
    expected = [_gt()]
    actual = [_actual(unita="1076/uL", intervallo="13,0-17,0")]
    report = score_results(expected, actual)
    assert report["tp"] == 1
    assert report["accuratezza_campi"]["unita"]["correct"] == 0
    # L'intervallo differisce solo per spazi: è considerato equivalente.
    assert report["accuratezza_campi"]["intervallo"]["correct"] == 1
    detail = report["dettagli"][0]
    assert detail["stato"] == "difforme"
    assert detail["campi_difformi"] == ["unita"]


def test_score_on_synthetic_scanned_extraction_measures_real_accuracy(extractions):
    expected = [
        _gt(
            page=page_no,
            esame=esame,
            valore=valore,
            unita=unita,
            intervallo=intervallo,
        )
        for page_no, esame, valore, unita, intervallo in [
            (1, "Emoglobina", "14,2", "g/dL", "13,0 - 17,0"),
            (1, "Globuli rossi", "4,85", "10^6/µL", "4,50 - 5,90"),
            (1, "Globuli bianchi", "6.200", "/µL", "4.000 - 10.000"),
            (1, "Piastrine", "245", "10^3/µL", "150 - 400"),
            (1, "Ematocrito", "42,5", "%", "40,0 - 52,0"),
            (1, "MCV", "88", "fL", "80 - 100"),
            (1, "MCH", "29,3", "pg", "27 - 33"),
            (1, "Colesterolo HDL", "52", "mg/dL", "> 40"),
            (1, "Colesterolo LDL", "118", "mg/dL", "< 115"),
            (1, "Glicemia a digiuno", "95", "mg/dL", "70 - 110"),
            (2, "Colore", "Giallo", "", "Giallo paglierino"),
            (2, "Aspetto", "Limpido", "", "Limpido"),
            (2, "pH", "6,0", "", "5,0 - 8,0"),
            (2, "Glucosio urine", "Assente", "", "Assente"),
            (2, "Proteine urine", "10", "mg/dL", "< 15"),
            (2, "Nitriti", "Negativo", "", "Negativo"),
            (2, "Leucociti urine", "5", "/µL", "0 - 10"),
        ]
    ]
    report = score_results(
        expected,
        extractions["scansionato_rossi"].risultati,
        actual_document_date=extractions["scansionato_rossi"].data_documento,
        expected_document_date="2026-03-15",
    )
    assert report["tp"] == 17
    assert report["fp"] == 0
    assert report["fn"] == 0
    assert report["recall"] == 1.0
    assert report["accuratezza_campi"]["esame"]["accuracy"] == 1.0
    assert report["accuratezza_campi"]["valore"]["accuracy"] == 1.0
    assert report["accuratezza_campi"]["intervallo"]["accuracy"] == 1.0
    assert report["accuratezza_campi"]["unita"]["correct"] >= 15
    assert report["data_documento"]["corretta"] is True
