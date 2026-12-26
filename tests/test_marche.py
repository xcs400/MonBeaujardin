"""Tests de la comparaison prix DBGarden / prix bio du marché (sans réseau : pages fictives)."""
import io

import pandas as pd
import pytest

from monbeaujardin.logic import marche
from monbeaujardin.logic import rnm
import rnm_fixtures as fx
from monbeaujardin.views.views_cumul import fixed

PAGES = {"carotte": fx.CARROT, "tomate": fx.TOMATO}


@pytest.fixture
def net(monkeypatch):
    monkeypatch.setattr(rnm, "fetch_html", fx.fake_fetch(PAGES))


@pytest.fixture
def entries(net):
    return {c: marche.fetch_entry(c, c.lower()) for c in ("Carotte", "Tomate")}


@pytest.fixture
def qp(db):
    return marche.dbgarden_prices(db)


def row(df, variete):
    return df[df["Variété"] == variete].iloc[0]


def test_fetch_entry_parses_prices(entries):
    e = entries["Carotte"]
    assert e.error is None and not e.saved and e.url.endswith("?carotte")
    assert len(e.rows) == 4 and e.rows["bio"].tolist() == [True, True, True, False]
    assert marche.stages(entries) == ["Expédition", "Grossistes"]
    assert marche.default_stage(marche.stages(entries)) == "Grossistes"
    assert marche.default_stage(["Détail", "Expédition"]) == "Détail"
    assert marche.default_stage([]) is None


def test_errors_are_kept_in_the_entry(monkeypatch):
    monkeypatch.setattr(rnm, "fetch_html", fx.fake_fetch({"vide": fx.EMPTY}))
    e = marche.fetch_entry("Ail", "vide")
    assert e.error == marche.NO_ROWS and e.rows.empty and not e.fatal
    unknown = marche.fetch_entry("Ail", "inconnu")
    assert "inconnu" in unknown.error and not unknown.fatal

    def down(url):
        raise rnm.RnmError("Connexion impossible", fatal=True)
    monkeypatch.setattr(rnm, "fetch_html", down)
    assert marche.fetch_entry("Ail", "ail").fatal
    assert set(marche.errors({"a": unknown, "b": marche.fetch_entry("Ail", "ail")})) == {"a", "b"}


def test_compare_against_market(qp, entries):
    cmp_df = marche.compare(qp, entries, "Grossistes", tolerance_pct=10)
    assert list(cmp_df.columns) == marche.COMPARE_COLUMNS
    geantes = row(cmp_df, "Géantes de Tilques")                # 3,00 € face à 2,60 €
    assert geantes["Prix marché bio (€/kg)"] == 2.6 and geantes["Écart (€)"] == 0.4
    assert geantes["Écart (%)"] == 15.4 and geantes["Variantes"] == 1
    assert geantes["Suggestion"] == "⬇️ au-dessus du marché (2.60 €)"
    assert geantes["Min–max marché"] == "2.40 – 2.90" and str(geantes["Cotation du"]) == "2026-10-08"
    assert geantes["Lien RNM"].endswith("?carotte")
    rothild = row(cmp_df, "Rothild")                            # 1,90 € : trop bas
    assert rothild["Suggestion"] == "⬆️ à relever vers 2.60 €" and rothild["Écart (%)"] == -26.9
    tomate = row(cmp_df, "Tomate cerise GH")                    # 10 € face à la médiane 6 €
    assert tomate["Prix marché bio (€/kg)"] == 6.0
    ail = row(cmp_df, "Ail rose")                               # pas de page lue
    assert pd.isna(ail["Prix marché bio (€/kg)"]) and ail["Suggestion"] == "— pas de prix bio"
    assert pd.isna(ail["Lien RNM"]) and ail["Variantes"] == 0
    assert marche.compare(qp, entries, "Grossistes", tolerance_pct=20).pipe(
        row, "Géantes de Tilques")["Suggestion"] == "✅ cohérent"


def test_compare_stage_and_excluded_variants(qp, entries):
    exp = marche.compare(qp, entries, "Expédition")
    assert row(exp, "Rothild")["Prix marché bio (€/kg)"] == 2.7 and row(exp, "Rothild")["Variantes"] == 2
    excl = marche.compare(qp, entries, "Expédition", {"Carotte": {"Carotte bio sablée"}})
    assert row(excl, "Rothild")["Prix marché bio (€/kg)"] == 2.4 and row(excl, "Rothild")["Variantes"] == 1
    none_left = marche.compare(qp, entries, "Expédition",
                               {"Carotte": {"Carotte bio sablée", "Carotte bio lavée"}})
    assert pd.isna(row(none_left, "Rothild")["Prix marché bio (€/kg)"])
    assert pd.isna(row(marche.compare(qp, entries, "Détail"), "Rothild")["Prix marché bio (€/kg)"])


def test_only_kg_prices_are_compared(qp, entries):
    cmp_df = marche.compare(qp, entries, "Grossistes")
    assert len(cmp_df) == 14 and "pommé vert" not in set(cmp_df["Variété"])
    assert marche.not_compared(qp) == ["pommé vert (pc)", "Cucurbita pepo (pc)", "de printemps (pc)"]


def test_compare_rows_french_format(qp, entries):
    cmp_df = marche.compare(qp, entries, "Grossistes")
    rows = {r["variete"]: r for r in marche.compare_rows(cmp_df, fixed)}
    g = rows["Géantes de Tilques"]
    assert (g["prix_dbgarden"], g["prix_marche"], g["ecart"], g["ecart_pct"]) == ("3,00", "2,60", "+0,40", "+15,4 %")
    assert g["date"] == "08-10-2026" and g["n"] == 1 and g["url"].endswith("?carotte")
    assert rows["Rothild"]["ecart"] == "−0,70" and rows["Rothild"]["ecart_pct"] == "−26,9 %"
    a = rows["Ail rose"]
    assert (a["prix_marche"], a["ecart"], a["ecart_pct"], a["date"], a["url"]) == ("", "", "", "", "")


def test_detail_view(entries):
    e = entries["Carotte"]
    assert marche.variants(e) == ["Carotte bio lavée", "Carotte bio sablée", "Carotte lavée"]
    bio = marche.detail(e, "Expédition", {"Carotte bio sablée"}, False)
    assert len(bio) == 3 and bio["dans_ref"].tolist() == [True, False, False]
    conv = marche.detail(e, "Expédition", set(), True)
    assert len(conv) == 4 and conv["dans_ref"].sum() == 2
    rows = marche.detail_rows(bio, fixed)
    assert rows[0]["libelle"] == "Carotte bio lavée" and rows[0]["prix_moyen"] == "2,40"
    assert rows[0]["bio"] == "✓" and rows[0]["dans_ref"] == "✓" and rows[0]["date"] == "08-10-2026"
    assert rows[1]["dans_ref"] == ""


def test_history_series(entries, net):
    hist = marche.fetch_history(entries["Carotte"])
    assert len(hist) == 6
    labels, series = marche.history_series(hist)
    assert labels == ["01-09-2026", "08-09-2026", "15-09-2026"]
    assert series == {"Carotte bio": [2.1, 2.3, 2.5]}          # seule la série bio est tracée
    assert marche.history_series(pd.DataFrame(columns=["date", "serie", "prix"])) == ([], {})
    assert marche.history_url(entries["Carotte"]).endswith("?carotte&12MOIS")


def test_mapping_defaults_and_merge(tmp_path):
    assert marche.load_mapping() == {}
    assert marche.mapping_rows(["Chou pommé", "Tomate"]) == [
        {"culture": "Chou pommé", "code": "chou-pomme"}, {"culture": "Tomate", "code": "tomate"}]
    marche.save_mapping({"Tomate": " M3027 ", "Carotte": ""})
    assert marche.load_mapping() == {"Carotte": "", "Tomate": "M3027"}
    marche.save_mapping({"Ail": "ail"})                         # n'efface pas les autres cultures
    assert marche.load_mapping() == {"Ail": "ail", "Carotte": "", "Tomate": "M3027"}
    assert marche.mapping_rows(["Tomate"]) == [{"culture": "Tomate", "code": "M3027"}]
    marche.MAP_FILE.write_text("pas du json", "utf-8")
    assert marche.load_mapping() == {}


def no_network(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("accès réseau interdit")
    monkeypatch.setattr(rnm, "fetch_html", boom)


def test_last_search_is_saved_and_reread_without_network(entries, monkeypatch):
    saved = marche.load_snapshot()
    assert set(saved) == {"carotte", "tomate"} and saved["carotte"]["name"] == "Carotte"
    assert len(saved["carotte"]["rows"]) == 4
    no_network(monkeypatch)
    got = marche.saved_entries({"Carotte": "carotte", "Tomate": "tomate", "Ail": "", "Navet": "navet"})
    assert set(got) == {"Carotte", "Tomate"} and got["Carotte"].saved and len(got["Carotte"].rows) == 4
    rows = got["Carotte"].rows
    assert rows["bio"].tolist() == [True, True, True, False] and rows["prix_moyen"].tolist() == [2.4, 3.0, 2.6, 1.1]
    assert str(rows["date"].iloc[0]) == "2026-10-08" and got["Carotte"].when.year == 2026
    nothing = pd.DataFrame(columns=["culture", "variete", "unite", "prix_dbgarden"])     # aucun prix saisi
    assert marche.compare(nothing, got, "Grossistes")["Culture"].tolist() == ["Carotte", "Tomate"]


def test_failed_refresh_keeps_the_last_saved_rows(entries, monkeypatch):
    def down(url):
        raise rnm.RnmError("Connexion impossible : réseau coupé", fatal=True)
    monkeypatch.setattr(rnm, "fetch_html", down)
    e = marche.fetch_entry("Carotte", "carotte")
    assert e.fatal and e.saved and len(e.rows) == 4
    assert e.error == "Connexion impossible : réseau coupé (relevé du 08-10-2026 conservé)"
    assert len(marche.load_snapshot()["carotte"]["rows"]) == 4        # le relevé enregistré n'est pas touché
    assert marche.fetch_entry("Ail", "ail").rows.empty                # jamais lu : rien à reprendre


def test_corrupt_snapshot_is_ignored():
    assert marche.load_snapshot() == {} and marche.saved_entries({"Carotte": "carotte"}) == {}
    marche.SNAPSHOT_FILE.write_text("pas du json", "utf-8")
    assert marche.load_snapshot() == {}
    marche.SNAPSHOT_FILE.write_text('{"products": {"carotte": {"rows": "x"}}}', "utf-8")
    assert marche.load_snapshot() == {}


def test_several_codes_for_one_crop(net):
    e = marche.fetch_entry("Légumes", "carotte, Tomate ; carotte")
    assert e.urls == [rnm.product_url("carotte"), rnm.product_url("tomate")] and e.first_code == "carotte"
    assert len(e.rows) == 6 and e.error is None and set(marche.load_snapshot()) == {"carotte", "tomate"}
    partial = marche.fetch_entry("Légumes", "M3027, carotte")
    assert len(partial.rows) == 4 and "M3027" in partial.error and not partial.fatal
    assert marche.history_url(e).endswith("?carotte&12MOIS")


def test_reference_for_crop_gives_one_bio_price_per_stage_from_the_saved_search(entries, monkeypatch):
    no_network(monkeypatch)
    ref = marche.reference_for_crop("Carotte")
    assert [(l["stade"], round(l["prix"], 2), l["n"]) for l in ref["lines"]] == [
        ("Grossistes", 2.6, 1), ("Expédition", 2.7, 2)]               # stade par défaut en premier
    assert ref["entry"].saved and ref["entry"].urls[0].endswith("?carotte")
    assert marche.reference_for_crop("Ail") is None                   # produit jamais lu
    marche.save_mapping({"Ail": "tomate"})                            # correspondance enregistrée
    assert marche.reference_for_crop("Ail")["lines"][0]["prix"] == 6.0


def test_catalog_suggestions_and_choices(entries):
    items = marche.catalog()
    assert [(i["code"], i["name"]) for i in items] == [("carotte", "Carotte"), ("tomate", "Tomate")]
    assert [i["code"] for i in marche.suggestions("Carottes", items)] == ["carotte"]
    assert marche.suggestions("Chou pommé", items) == []
    options = marche.mapping_options("Tomate", items, ["M3027"])
    assert list(options) == ["M3027", "tomate", "carotte"]           # codes choisis, proches, puis le reste
    assert options["tomate"] == "Tomate (tomate)" and options["M3027"] == "M3027"


def test_rnm_code_helpers():
    assert rnm.split_codes("m3027, M3028 ;Carotte\nm3027") == ["M3027", "M3028", "carotte"]
    assert rnm.split_codes(None) == [] and rnm.split_codes(" , ") == []
    assert rnm.matches("Chou pommé", ["Choux pommés blancs"]) and not rnm.matches("Pomme de terre", ["Pomme"])
    assert rnm.product_name(["Carotte bio lavée", "Carotte bio sablée", "Carotte lavée"]) == "Carotte"
    assert rnm.product_name([]) == ""


def test_markets_without_a_saved_price_are_listed_apart(qp, entries):
    entries["Radis noir"] = entries["Carotte"]                         # cotations connues, aucun prix saisi
    cmp_df = marche.compare(qp, entries, "Grossistes")
    only = cmp_df[cmp_df["Culture"] == "Radis noir"]
    assert len(cmp_df) == 15 and len(only) == 1
    line = only.iloc[0]
    assert line["Variété"] == "" and pd.isna(line["Prix DBGarden (€/kg)"]) and line["Prix marché bio (€/kg)"] == 2.6
    assert line["Suggestion"] == "— prix de vente non saisi" and line["Lien RNM"].endswith("?carotte")
    shown = {r["culture"]: r for r in marche.compare_rows(cmp_df, fixed)}["Radis noir"]
    assert (shown["prix_dbgarden"], shown["ecart"], shown["prix_marche"]) == ("", "", "2,60")


def test_excel_export(qp, entries):
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(marche.excel(marche.compare(qp, entries, "Grossistes"))))
    ws = wb["Prix marché bio"]
    assert ws.max_row == 15 and "Lien RNM" not in [c.value for c in ws[1]]
