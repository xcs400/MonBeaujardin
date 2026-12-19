"""Tests du cumul des récoltes (logique pure, sur copie de dbgarden.db)."""
import io

import pandas as pd
import pytest

from monbeaujardin.logic import cumul
from monbeaujardin.views.views_cumul import fixed


@pytest.fixture
def df(db):
    return cumul.load(db)


def test_load_and_filters(df):
    assert len(df) == 36 and cumul.years(df) == [2026]
    assert len(cumul.apply_filters(df, cumul.Filters(year=2026))) == 36
    assert cumul.apply_filters(df, cumul.Filters(year=2025)).empty
    assert len(cumul.apply_filters(df, cumul.Filters(families=["Apiacées"]))) == 15
    assert len(cumul.apply_filters(df, cumul.Filters(crops=["Tomate"]))) == 21
    assert len(cumul.apply_filters(df, cumul.Filters(families=["Apiacées"], crops=["Tomate"]))) == 0
    assert cumul.options(df, 2026) == {"families": ["Apiacées", "Solanacées"],
                                      "crops": ["Carotte", "Tomate"]}
    assert cumul.options(df, 2020) == {"families": [], "crops": []}


def test_reports_and_kpis(df):
    rep = cumul.build_reports(df, "famille")
    k = cumul.kpis(df, rep, "famille")
    assert k["recoltes"] == 36 and k["categories"] == 2
    assert k["totaux"] == [("kg", pytest.approx(20.625))]
    assert k["ca"] == pytest.approx(171.36)
    assert k["surface"] == pytest.approx(6.4) and k["ca_m2"] == pytest.approx(171.36 / 6.4)
    kinds = rep.report["Type"].tolist()
    assert kinds == ["detail", "soustotal", "detail", "soustotal", "total"]
    assert cumul.kpis(df, cumul.build_reports(df, "culture"), "culture")["categories"] == 2


def test_units_are_never_added_together(df):
    mixed = df.copy()
    mixed.loc[mixed["famille"] == "Apiacées", "unite"] = "botte"
    rep = cumul.build_reports(mixed, "famille")
    totals = rep.report[rep.report["Type"] == "total"]
    assert sorted(totals["Unité"]) == ["botte", "kg"]
    k = cumul.kpis(mixed, rep, "famille")
    assert sorted(u for u, _ in k["totaux"]) == ["botte", "kg"]
    labels, series = cumul.evolution(mixed, "famille", "mois")
    assert list(series) == ["Solanacées"]                # la botte n'entre pas dans le graphique kg


def test_table_rows_formatting_and_styles(df):
    rep = cumul.build_reports(df, "famille")
    columns, rows = cumul.table_rows(rep.report, {"Nb récoltes": 0, "Quantité": 3}, fixed)
    assert [c["label"] for c in columns] == ["Catégorie", "Culture", "Variété", "Nb récoltes",
                                             "Quantité", "Unité"]
    assert [c["align"] for c in columns] == ["left", "left", "left", "right", "right", "left"]
    assert [r["_kind"] for r in rows] == ["detail", "soustotal", "detail", "soustotal", "total"]
    total = rows[-1]
    assert total["c0"] == "TOTAL GÉNÉRAL" and total["c3"] == "36" and total["c4"] == "20,625"
    assert rows[0]["c4"] == "4,985" and rows[2]["c4"] == "15,640"
    assert len({r["_id"] for r in rows}) == len(rows)


def test_table_rows_blank_repeated_category(df):
    two = df.copy()
    two.loc[two["culture"] == "Tomate", "variete"] = "Autre"
    two = pd.concat([df, two.assign(variete="Cerise")])
    rep = cumul.build_reports(two[two["famille"] == "Solanacées"], "famille")
    _, rows = cumul.table_rows(rep.report, {"Nb récoltes": 0, "Quantité": 3}, fixed)
    details = [r for r in rows if r["_kind"] == "detail"]
    assert details[0]["c0"] == "Solanacées" and details[1]["c0"] == ""


def test_financial_table_keeps_two_decimals(df):
    rep = cumul.build_reports(df, "famille")
    _, rows = cumul.table_rows(rep.financial, {"Quantité": 3, "Prix moyen (€/unité)": 2,
                                               "CA (€)": 2, "% du CA": 1}, fixed)
    last = rows[-1]
    assert last["c0"] == "TOTAL CONSOLIDÉ" and last["c6"] == "171,36" and last["c7"] == "100,0 %"
    assert rows[2]["c5"] == "10,00"                        # un prix rond garde ses décimales


def test_missing_prices_and_surfaces(df):
    assert cumul.missing_prices(df) == [] and cumul.missing_surfaces(df) == []
    broken = df.copy()
    broken.loc[broken["culture"] == "Tomate", ["prix", "surface_m2"]] = [0, float("nan")]
    assert cumul.missing_prices(broken) == ["Tomate cerise GH"]
    assert cumul.missing_surfaces(broken) == ["Tomate cerise GH"]


@pytest.mark.parametrize("step", ["mois", "semaine"])
def test_evolution_sums_to_total(df, step):
    labels, series = cumul.evolution(df, "famille", step)
    assert labels and set(series) == {"Apiacées", "Solanacées"}
    assert all(len(v) == len(labels) for v in series.values())
    assert sum(sum(v) for v in series.values()) == pytest.approx(20.625, abs=0.01)
    assert cumul.evolution(df.iloc[0:0], "famille", step) == ([], {})


def test_ranking(df):
    rep = cumul.build_reports(df, "famille")
    labels, values = cumul.ranking(rep.financial, "CA (€)")
    assert labels == ["Tomate cerise GH", "Géantes de Tilques"] and values[0] > values[1]
    labels, _ = cumul.ranking(rep.yields, "Rendement (unité/m²)", "kg")
    assert labels[0] == "Tomate cerise GH"


def test_exports(df):
    rep = cumul.build_reports(df, "famille")
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(cumul.excel(rep)))
    assert wb.sheetnames == ["Récoltes", "Financier", "Rendement m2", "Détail"]
    assert wb["Détail"].max_row == 37                      # en-tête + 36 récoltes
    csv = cumul.financial_csv(rep).decode("utf-8-sig")
    assert csv.splitlines()[0].startswith("Catégorie;Culture;Variété") and "TOTAL CONSOLIDÉ" in csv


def test_price_basis_changes_revenue_only_for_grams(db):
    """Carottes saisies en g (prix 3) : « par kg » = 14,96 €, « par unité de la plantation » = 14 955 €.
    Les tomates (en kg) ne changent pas."""
    base, planting = cumul.load(db, "base"), cumul.load(db, "planting")
    by = lambda d: d.groupby("culture")["ca"].sum().round(2).to_dict()
    assert by(base) == {"Carotte": 14.96, "Tomate": 156.4}
    assert by(planting) == {"Carotte": 14955.0, "Tomate": 156.4}


def test_unreadable_database(tmp_path):
    with pytest.raises(Exception):
        cumul.load(tmp_path / "absent.db")
