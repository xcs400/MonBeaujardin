from io import BytesIO

import pytest
from openpyxl import load_workbook

from monbeaujardin.logic import plan_sheet
from monbeaujardin.core.store import Store


def row(**kw):
    base = {"planting_id": 1, "crop": "Tomate", "variety": "Roma", "planting_type": 3, "in_greenhouse": 1,
            "finished": None, "sowing_date": "2022-03-01", "planting_date": "2022-05-10",
            "beg_harvest_date": "2022-07-15", "end_harvest_date": None, "length": 4.0, "rows": 2,
            "emplacements": "Planche 1; Planche 2", "yield_per_bed_meter": 0.25, "bed_revenue": 7.0,
            "average_price": 7.0, "unit": "kg", "dtm": 60}
    return {**base, **kw}


def test_formats_dates_and_numbers_in_french():
    assert plan_sheet.fr_date("2022-05-10") == "10-05-2022"
    assert plan_sheet.fr_date(None) == "" and plan_sheet.fr_date("") == ""
    assert plan_sheet.fr_number(1234.5, 2) == "1\u202f234,5"
    assert plan_sheet.fr_number(4.0, 1) == "4"
    assert plan_sheet.fr_number(None, 1) == ""


def test_sheet_rows_adds_derived_columns():
    r = plan_sheet.sheet_rows([row(), row(planting_type=1, in_greenhouse=0, finished=1,
                                           yield_per_bed_meter=0, bed_revenue=0)])
    a, b = r
    assert a["type_label"] == "Plant acheté" and "greenhouse" not in a and a["finished_label"] == ""
    assert a["estimated_yield"] == 1.0 and a["estimated_revenue"] == 7.0
    assert b["type_label"] == "Semis direct" and b["finished_label"] == "Oui"
    assert b["estimated_yield"] is None and b["estimated_revenue"] is None


def test_display_per_kind():
    r = plan_sheet.sheet_rows([row()])[0]
    assert plan_sheet.display(r, "sowing_date") == ""
    assert plan_sheet.display(r, "sowing_week") == ""
    assert plan_sheet.display(r, "planting_date") == "10-05-2022"       # écran : date complète
    assert plan_sheet.display(r, "planting_week") == "S19"
    assert plan_sheet.display(r, "end_harvest_week") == ""
    assert plan_sheet.display(r, "end_harvest_date") == ""
    assert plan_sheet.display(r, "length") == "4"
    assert plan_sheet.display(r, "estimated_revenue") == "7"
    assert plan_sheet.display(r, "crop") == "Tomate"


def test_sanitize_columns_preserves_order_and_never_empty():
    assert plan_sheet.sanitize_columns(["variety", "bogus", "crop"]) == ["variety", "crop"]
    assert plan_sheet.sanitize_columns(["crop", "crop", "bogus"]) == ["crop"]
    assert plan_sheet.sanitize_columns([]) == plan_sheet.DEFAULT_VISIBLE
    assert plan_sheet.sanitize_columns(None) == plan_sheet.DEFAULT_VISIBLE
    assert set(plan_sheet.DEFAULT_VISIBLE) <= set(plan_sheet.LABELS)


def test_table_rows_keep_raw_value_for_sorting_and_french_text_for_display():
    keys = ["crop", "planting_date", "planting_week", "length"]
    t = plan_sheet.table_rows(plan_sheet.sheet_rows([row()]), keys)[0]
    assert t["planting_id"] == 1
    assert t["planting_date"] == "2022-05-10" and t["planting_date__fr"] == "10-05-2022"
    assert t["planting_week"] == "2022-05-10" and t["planting_week__fr"] == "S19"   # tri chronologique
    assert t["length"] == 4.0 and t["length__fr"] == "4"
    cols = plan_sheet.table_columns(keys)
    assert [c["name"] for c in cols] == keys and cols[3]["align"] == "right" and cols[0]["align"] == "left"


def test_csv_is_french_excel_friendly():
    keys = ["crop", "emplacements", "length", "planting_date"]
    rows = plan_sheet.sheet_rows([row(emplacements='A; "B"', length=4.5)])
    data = plan_sheet.to_csv(rows, keys)
    assert data.startswith(b"\xef\xbb\xbf")
    lines = data.decode("utf-8-sig").splitlines()
    assert lines[0] == "Culture;Emplacements;Longueur (m);Plantation"
    assert lines[1] == 'Tomate;"A; ""B""";4,5;10-05-2022'


def test_xlsx_has_header_typed_numbers_and_freeze_panes():
    keys = ["crop", "length", "planting_date"]
    data = plan_sheet.to_xlsx(plan_sheet.sheet_rows([row()]), keys)
    ws = load_workbook(BytesIO(data)).active
    assert [c.value for c in ws[1]] == ["Culture", "Longueur (m)", "Plantation"]
    assert [c.value for c in ws[2]] == ["Tomate", 4, "10-05-2022"]
    assert isinstance(ws["B2"].value, (int, float)) and ws.freeze_panes == "A2"   # nombre, pas du texte


def test_list_plan_exposes_sheet_fields(db):
    rows = Store(db).list_plan(2022)
    assert rows
    for key in ("code", "dtm", "harvest_window", "spacing_rows", "plants_needed", "yield_per_bed_meter",
                "unit", "average_price", "bed_revenue", "emplacements"):
        assert key in rows[0]
    sheet = plan_sheet.sheet_rows(rows)
    assert all(plan_sheet.display(r, k) is not None for r in sheet for k in plan_sheet.LABELS)
    with_revenue = [r for r in sheet if r["estimated_revenue"]]
    assert with_revenue and all(r["estimated_yield"] for r in with_revenue)


def test_week_numbers_are_iso_and_follow_each_date_column():
    assert plan_sheet.week_label("2022-01-03") == "S1"
    assert plan_sheet.week_label("2022-01-02") == "S52"            # dimanche : encore la dernière semaine de 2021
    assert plan_sheet.week_label("2022-12-31") == "S52" and plan_sheet.week_label("2024-12-30") == "S1"
    assert plan_sheet.week_label(None) == "" and plan_sheet.week_label("") == ""
    keys = [k for k, *_ in plan_sheet.COLUMNS]
    for week_key, date_key in plan_sheet.WEEK_SOURCE.items():
        assert keys.index(week_key) == keys.index(date_key) + 1     # semaine juste après sa date
        assert week_key in plan_sheet.DEFAULT_VISIBLE and plan_sheet.KINDS[week_key] == "week"
    assert plan_sheet.fr_date("2022-05-10") == "10-05-2022" and plan_sheet.fr_date(None) == ""


def test_exports_keep_the_full_date_and_add_the_week():
    keys = ["planting_date", "planting_week", "end_harvest_week"]
    rows = plan_sheet.sheet_rows([row()])
    assert plan_sheet.to_csv(rows, keys).decode("utf-8-sig").splitlines() == [
        "Plantation;Sem. plantation;Sem. fin récolte", "10-05-2022;S19;"]
    ws = load_workbook(BytesIO(plan_sheet.to_xlsx(rows, keys))).active
    assert [c.value for c in ws[2]] in (["10-05-2022", "S19", None], ["10-05-2022", "S19", ""])
