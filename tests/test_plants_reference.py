from monbeaujardin.logic import plants_reference


def test_every_crop_of_the_database_is_decoded_or_explicitly_missing(db):
    from monbeaujardin.core.store import Store
    crops = Store(db).ref_options("crop").values()
    missing = [c for c in crops if not plants_reference.decode(c)]
    assert missing in ([], ["Gombo"])


def test_lines_are_decoded_in_french_and_include_every_step():
    carotte = plants_reference.decode("Carotte")[0]
    assert carotte["name"] == "Carotte" and carotte["variant"] is None
    assert {l["step"] for l in carotte["lines"]} <= {
        "Semis sous abri", "Semis en pleine terre", "Mise en place des plants", "Plantation"}
    ail = plants_reference.decode("Ail")[0]["lines"][0]
    assert ail["window"] == "9 oct. → 23 déc." and ail["harvest"] == "1 juin → 17 juil."


def test_variants_of_one_crop_are_grouped():
    names = [g["name"] for g in plants_reference.decode("Courge")]
    assert "Courge — butternut" in names and "Courge — potimarron" in names
    assert [g["name"] for g in plants_reference.decode("Tomate")] == ["Tomate", "Tomate — cerise"]
    assert plants_reference.day_label({"jour_mois": "05-01", "decalage_annee": 1}) == "5 janv. (année suivante)"


def test_json_keys_are_the_exact_crop_names_of_the_database(db):
    from monbeaujardin.core.store import Store
    keys = set(plants_reference.load()["cultures"])
    crops = set(Store(db).ref_options("crop").values())
    assert crops - keys <= {"Gombo"}              # pas de données pour le gombo
    assert plants_reference.decode("gombo") == [] and plants_reference.decode("ÉPINARD")


# ---------------------------------------------------------------- édition du calendrier théorique
import json
import re

import pytest


def _row(**kw):
    row = plants_reference.blank_row()
    row.update(step_start="09-10", step_end="23-12", harvest_start="01-06", harvest_end="17-07")
    row.update(kw)
    return row


@pytest.mark.parametrize("text,expected", [("15-03", "15-03"), ("5-3", "05-03"), ("05/03", "05-03"),
                                            ("05.03", "05-03"), (" 29-02 ", "29-02")])
def test_parse_day_month_accepts_usual_inputs(text, expected):
    assert plants_reference.parse_day_month(text) == expected


@pytest.mark.parametrize("text", ["", "31-02", "00-05", "15-13", "abc", "2026-03-15", None])
def test_parse_day_month_rejects_invalid(text):
    with pytest.raises(plants_reference.PlantsReferenceError):
        plants_reference.parse_day_month(text)


def test_every_existing_line_survives_the_form_round_trip():
    for crop, lines in plants_reference.load()["cultures"].items():
        for line in lines:
            rebuilt = plants_reference.to_line(plants_reference.to_row(line), line["id"])
            assert rebuilt == line and list(rebuilt) == list(line), (crop, line["id"])


def test_to_line_recomputes_derived_codes_and_keeps_key_order():
    line = plants_reference.to_line(_row(etape="semis_sous_abri", indicateur_final=True, variante="rave"), 7)
    assert list(line)[:3] == ["id", "variante", "etape"]
    assert line["etape_code"] == 0
    assert line["indicateur_final"] == 1 and line["indicateur_final_libelle"] == "recolte_marquee_avec_asterisque"
    assert line["fenetre_etape"]["debut"] == {"jour_mois": "09-10", "decalage_annee": 0}
    assert "variante" not in plants_reference.to_line(_row(variante="  "), 1)


def test_empty_harvest_means_no_harvest_but_half_a_window_is_refused():
    line = plants_reference.to_line(_row(harvest_start="", harvest_end=""), 1)
    assert line["fenetre_recolte"] == {"debut": None, "fin": None}
    with pytest.raises(plants_reference.PlantsReferenceError, match="début et la fin"):
        plants_reference.to_line(_row(harvest_end=""), 1)
    with pytest.raises(plants_reference.PlantsReferenceError, match="début et la fin"):
        plants_reference.to_line(_row(step_start=""), 1)


def test_window_ending_before_it_starts_needs_next_year():
    with pytest.raises(plants_reference.PlantsReferenceError, match="année suivante"):
        plants_reference.to_line(_row(step_start="15-11", step_end="15-02"), 1)
    line = plants_reference.to_line(_row(step_start="15-11", step_end="15-02", step_end_next=True), 1)
    assert line["fenetre_etape"]["fin"] == {"jour_mois": "15-02", "decalage_annee": 1}


def test_save_without_changes_rewrites_the_file_identically():
    before = plants_reference.PATH.read_text("utf-8")
    plants_reference.save_crop("Tomate", plants_reference.editable_rows("Tomate"))
    assert plants_reference.PATH.read_text("utf-8") == before


def test_save_updates_the_file_and_the_decoded_view():
    rows = plants_reference.editable_rows("Ail")
    rows[0]["step_start"] = "1-3"
    rows.append(_row(etape="semis_en_pleine_terre"))
    assert plants_reference.save_crop("ail", rows) == 3               # « ail » : la clé exacte « Ail » est retrouvée
    saved = json.loads(plants_reference.PATH.read_text("utf-8"))["cultures"]["Ail"]
    assert [l["id"] for l in saved] == [1, 2, 3]               # identifiants par culture : le nouveau prend le suivant
    assert saved[0]["fenetre_etape"]["debut"]["jour_mois"] == "01-03"
    windows = [l["window"] for l in plants_reference.decode("Ail")[0]["lines"]]
    assert "1 mars → 23 déc." in windows                       # le cache de lecture est invalidé
    assert set(json.loads(plants_reference.PATH.read_text("utf-8"))["cultures"]) == set(plants_reference.load()["cultures"])


def test_invalid_row_writes_nothing_and_names_the_line():
    before = plants_reference.PATH.read_text("utf-8")
    rows = plants_reference.editable_rows("Ail")
    rows.append(_row(step_end="31-02"))
    with pytest.raises(plants_reference.PlantsReferenceError, match=r"Ligne 3 : .*31-02"):
        plants_reference.save_crop("Ail", rows)
    assert plants_reference.PATH.read_text("utf-8") == before


def test_unknown_crop_gets_a_new_key_and_an_empty_list_removes_it():
    plants_reference.save_crop("Plante test", [_row(), _row(etape="plantation")])
    data = json.loads(plants_reference.PATH.read_text("utf-8"))["cultures"]
    assert [l["id"] for l in data["Plante test"]] == [1, 2]
    assert plants_reference.editable_rows("plante TEST")
    plants_reference.save_crop("Plante test", [])
    assert "Plante test" not in json.loads(plants_reference.PATH.read_text("utf-8"))["cultures"]
    assert plants_reference.editable_rows("Plante test") == []


# ---------------------------------------------------------------- durées, semaines, graphique, vocabulaire
@pytest.mark.parametrize("start,start_next,end,end_next,days", [
    ("01-03", False, "31-03", False, 31),           # bornes comprises
    ("15-11", False, "15-02", True, 93),            # passe le 31 décembre
    ("05-05", False, "05-05", False, 1),
    ("01-01", False, "31-12", False, 365),
    ("29-02", False, "01-03", False, 2),            # le 29 février compte comme le 28 : plus de plantage
])
def test_window_days(start, start_next, end, end_next, days):
    assert plants_reference.window_days(start, start_next, end, end_next) == days


@pytest.mark.parametrize("args", [("", False, "31-03", False), ("01-03", False, "", False), ("31-03", False, "01-03", False),
                                  ("31-02", False, "01-03", False), ("abc", False, "01-03", False)])
def test_window_days_is_none_when_incomplete_or_invalid(args):
    assert plants_reference.window_days(*args) is None and plants_reference.window_summary(*args) == ""


def test_window_summary_gives_dates_weeks_and_duration():
    assert plants_reference.window_summary("01-03", False, "31-03", False, 2026) == "du 01-03 (S9) au 31-03 (S14) · 31 jours"
    assert plants_reference.window_summary("15-11", False, "15-02", True, 2026) == \
        "du 15-11 (S46) au 15-02 (S7, année suivante) · 93 jours"
    assert plants_reference.window_summary("05-05", False, "05-05", False, 2026).endswith("· 1 jour")


def test_week_numbers_follow_the_year_and_handle_29_february():
    assert plants_reference.window_info("01-01", False, "31-12", False, 2026)["start_week"] == 1
    assert plants_reference.window_info("29-02", False, "01-03", False, 2025)["start_week"] == 9      # 29-02 inexistant en 2025 → 28-02
    assert plants_reference.window_info("29-02", False, "01-03", False, 2024)["start_week"] == 9
    assert plants_reference.window_extra(None) == "—" and plants_reference.window_extra({"debut": None, "fin": None}) == "—"
    assert plants_reference.window_extra({"debut": {"jour_mois": "01-03", "decalage_annee": 0},
                                   "fin": {"jour_mois": "31-03", "decalage_annee": 0}}, 2026) == "S9 → S14 · 31 j"


def test_a_window_with_29_february_can_be_saved():
    rows = plants_reference.editable_rows("Ail")
    rows[0]["step_start"], rows[0]["step_end"] = "29-02", "15-03"
    plants_reference.save_crop("Ail", rows)
    assert plants_reference.editable_rows("Ail")[0]["step_start"] == "29-02"


def _bars(svg):
    return svg.count(f'fill="{plants_reference.GREY}"')


def test_bar_graph_has_one_column_per_month_and_a_grey_bar_per_period():
    svg = plants_reference.row_bar_svg({"step_start": "01-03", "step_start_next": False, "step_end": "31-03", "step_end_next": False,
                                 "harvest_start": "01-06", "harvest_start_next": False, "harvest_end": "30-09",
                                 "harvest_end_next": False})
    assert svg.startswith("<svg") and svg.endswith("</svg>")
    assert [m for m in "JFMAMJJASOND"] == [t for t in __import__("re").findall(r">([A-Z])</text>", svg)][:12]   # 12 mois
    assert _bars(svg) == 2
    assert "Étape : du 01-03 au 31-03, 31 jours" in svg and "Récolte : du 01-06 au 30-09, 122 jours" in svg


def test_bar_graph_wraps_a_window_over_new_year_and_skips_missing_periods():
    wrapped = plants_reference.row_bar_svg({"step_start": "15-11", "step_start_next": False, "step_end": "15-02",
                                     "step_end_next": True, "harvest_start": "", "harvest_end": ""})
    assert _bars(wrapped) == 2                                         # fin d'année + début d'année
    assert _bars(plants_reference.row_bar_svg({"step_start": "01-03", "step_end": "31-03"})) == 1
    assert plants_reference.row_bar_svg({}) == "" and plants_reference.row_bar_svg({"step_start": "31-03", "step_end": "01-03"}) == ""


def test_decode_carries_the_durations_and_the_graph_for_the_help_window():
    line = plants_reference.decode("Tomate")[0]["lines"][0]
    assert re.fullmatch(r"S\d+ → S\d+ · \d+ j", line["window_extra"]) and line["bar"].startswith("<svg")

# ---------------------------------------------------------------- « risque de gel » et « code secondaire » supprimés
def test_frost_risk_and_secondary_code_are_gone_from_the_data_and_the_model():
    for crop, lines in plants_reference.load()["cultures"].items():
        for line in lines:
            assert not {"risque_gel", "risque_gel_code", "code_secondaire"} & set(line), (crop, line["id"])
    assert set(plants_reference.load()["codes"]) == {"etape", "indicateur_final"}
    assert not hasattr(plants_reference, "FROST") and not hasattr(plants_reference, "FROST_LABELS")
    row = plants_reference.blank_row()
    assert "risque_gel" not in row and "code_secondaire" not in row
    assert not {"risque_gel", "risque_gel_code", "code_secondaire"} & set(plants_reference.to_line(_row(), 1))
    line = plants_reference.decode("Tomate")[0]["lines"][0]
    assert "frost" not in line and "secondary" not in line and line["row"]["etape"]


def test_a_file_in_the_old_format_still_loads_and_loses_the_fields_when_the_crop_is_saved():
    data = json.loads(plants_reference.PATH.read_text("utf-8"))
    for line in data["cultures"]["Ail"]:
        line.update(risque_gel="modere", risque_gel_code=2, code_secondaire=1)      # ancien format (volume Docker, sauvegarde)
    data["codes"]["risque_gel"] = {"2": "modere"}
    plants_reference.PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False), "utf-8")
    plants_reference.load.cache_clear()
    rows = plants_reference.editable_rows("Ail")
    assert rows and "risque_gel" not in rows[0]
    plants_reference.save_crop("Ail", rows)
    assert not {"risque_gel", "code_secondaire"} & set(json.loads(plants_reference.PATH.read_text("utf-8"))["cultures"]["Ail"][0])


# ---------------------------------------------------------------- « Utiliser » : une ligne → une série
from datetime import date, timedelta

from monbeaujardin.logic import plan_logic


def line(step="plantation", start="01-04", end="30-04", h0="10-06", h1="30-09", **kw):
    row = plants_reference.blank_row()
    row.update(etape=step, step_start=start, step_end=end, harvest_start=h0, harvest_end=h1)
    row.update(kw)
    return row


def test_use_a_planting_line_sets_planting_date_and_harvest_timing():
    plan = plants_reference.plan_from_line(line(), current_type=3, year=2027)
    assert (plan["planting_type"], plan["planting_date"]) == (3, "2027-04-01")        # type de la série conservé
    assert (plan["dtm"], plan["harvest_window"]) == (70, 112)                          # 01-04 → 10-06 ; 10-06 → 30-09
    assert (plan["harvest_start"], plan["harvest_end"]) == ("2027-06-10", "2027-09-30") and plan["notes"] == []
    assert plan["summary"].startswith("Plant acheté") and "récolte du 10-06-2027 (S23) au 30-09-2027 (S39)" in plan["summary"]


def test_the_step_decides_the_series_type():
    assert plants_reference.plan_from_line(line("semis_en_pleine_terre"), current_type=3, year=2027)["planting_type"] == 1
    assert plants_reference.plan_from_line(line("semis_sous_abri"), current_type=1, year=2027)["planting_type"] == 2
    assert plants_reference.plan_from_line(line("mise_en_place_des_plants"), current_type=1, year=2027)["planting_type"] == 2
    assert plants_reference.plan_from_line(line("mise_en_place_des_plants"), current_type=3, year=2027)["planting_type"] == 3
    assert plants_reference.plan_from_line(line("plantation"), current_type=2, year=2027)["planting_type"] == 2


def test_a_nursery_sowing_line_sets_the_sowing_date_and_plants_later_by_the_nursery_days():
    plan = plants_reference.plan_from_line(line("semis_sous_abri", start="15-02", end="31-03", h0="01-07", h1="30-09"),
                                    current_type=1, dtt=40, year=2027)
    assert plan["sowing_date"] == "2027-02-15" and plan["planting_date"] == "2027-03-27"      # semis + 40 jours
    assert plan["dtm"] == (date(2027, 7, 1) - date(2027, 3, 27)).days
    assert "semis 15-02-2027 (S7)" in plan["summary"] and "plantation 27-03-2027 (S12)" in plan["summary"]


def test_year_is_the_given_one_or_the_next_occurrence_from_today():
    assert plants_reference.plan_from_line(line(), year=2025)["planting_date"] == "2025-04-01"
    assert plants_reference.plan_from_line(line(), today=date(2026, 12, 20))["planting_date"] == "2027-04-01"
    assert plants_reference.plan_from_line(line(), today=date(2026, 3, 1))["planting_date"] == "2026-04-01"
    assert plants_reference.plan_from_line(line(start="20-12"), today=date(2026, 12, 20))["planting_date"] == "2026-12-20"   # aujourd'hui compte


def test_windows_over_new_year_and_29_february():
    plan = plants_reference.plan_from_line(line(start="15-11", end="15-12", h0="01-02", h1="31-03", harvest_start_next=True,
                                         harvest_end_next=True), year=2026)
    assert plan["planting_date"] == "2026-11-15" and plan["harvest_start"] == "2027-02-01" and plan["dtm"] == 78
    leap = plants_reference.plan_from_line(line(start="29-02", end="31-03", h0="29-02", h1="31-03"), year=2025)
    assert leap["planting_date"] == "2025-02-28"                                  # pas de 29 février en 2025
    assert plants_reference.plan_from_line(line(start="29-02", end="31-03"), year=2028)["planting_date"] == "2028-02-29"


def test_a_line_without_harvest_leaves_the_harvest_fields_alone():
    plan = plants_reference.plan_from_line(line(h0="", h1=""), year=2027)
    assert plan["dtm"] is None and plan["harvest_window"] is None and plan["harvest_start"] is None
    assert any("pas de récolte" in note for note in plan["notes"])


def test_a_harvest_earlier_in_the_calendar_than_the_planting_is_the_year_after():
    """Ail planté en octobre, récolté en juin : le fichier ne marque pas l'année suivante, l'application la déduit."""
    plan = plants_reference.plan_from_line(line(start="09-10", end="23-12", h0="01-06", h1="17-07"), current_type=1, year=2027)
    assert plan["planting_date"] == "2027-10-09" and plan["harvest_start"] == "2028-06-01" and plan["harvest_end"] == "2028-07-17"
    assert plan["dtm"] == (date(2028, 6, 1) - date(2027, 10, 9)).days == 236 and plan["harvest_window"] == 46
    assert any("année suivante" in note for note in plan["notes"])
    garlic = plants_reference.editable_rows("Ail")[0]                             # la vraie ligne
    assert plants_reference.plan_from_line(garlic, year=2027)["dtm"] == 236
    shifted = plants_reference.plan_from_line(line(start="01-06", end="30-06", h0="01-04", h1="30-04"), year=2027)
    assert shifted["harvest_start"] == "2028-04-01" and shifted["harvest_end"] == "2028-04-30"
    assert plants_reference.plan_from_line(line(), year=2027)["notes"] == []        # récolte normale : aucune remarque


def test_a_line_without_start_date_or_step_is_refused():
    with pytest.raises(plants_reference.PlantsReferenceError, match="début d'étape"):
        plants_reference.plan_from_line(line(start=""))
    with pytest.raises(plants_reference.PlantsReferenceError, match="étape"):
        plants_reference.plan_from_line({**line(), "etape": "inconnue"})


def test_using_any_line_of_the_file_gives_a_series_whose_harvest_matches_the_line():
    """Propriété sur les 238 lignes : la série calculée par l'application retombe sur les dates de la ligne."""
    checked = 0
    for crop in plants_reference.load()["cultures"]:
        for group in plants_reference.decode(crop):
            for item in group["lines"]:
                row = item["row"]
                if not row["harvest_start"]:
                    continue
                plan = plants_reference.plan_from_line(row, current_type=1, dtt=30, year=2027)
                assert plan["dtm"] is not None and plan["dtm"] >= 0 and plan["harvest_window"] >= 0, (crop, row)
                dates_ = plan_logic.compute_dates(plan["planting_type"], plan["planting_date"], 30, plan["dtm"],
                                                  plan["harvest_window"])
                assert (dates_["beg_harvest"], dates_["end_harvest"]) == (plan["harvest_start"], plan["harvest_end"]), (crop, row)
                assert date.fromisoformat(plan["planting_date"]).strftime("%d-%m") == row["step_start"] or \
                    row["etape"] == "semis_sous_abri" or row["step_start"] == "29-02", (crop, row)
                checked += 1
    assert checked == sum(1 for c in plants_reference.load()["cultures"].values() for l in c if l["fenetre_recolte"]["debut"])


# ---------------------------------------------------------------- graphique de vraies dates
def test_segments_cover_any_span():
    assert plants_reference._segments(60, 90) == [(59, 90)]
    assert plants_reference._segments(320, 410) == [(319, 365), (0, 45)]                  # passe le 31 décembre
    assert plants_reference._segments(376, 386) == [(10, 21)]                              # tout dans l'année suivante
    assert plants_reference._segments(1, 365) == [(0, 365)] and plants_reference._segments(30, 600) == [(0, 365)]   # un an ou plus : tout
    assert plants_reference._segments(400, 430) == [(34, 65)]                              # début l'année suivante


def test_dates_bar_graph_draws_real_dates_on_month_columns():
    svg = plants_reference.dates_bar_svg([{"label": "Pépinière", "start": "2027-02-15", "end": "2027-03-27"},
                                   {"label": "Culture", "start": "2027-03-27", "end": "2027-06-10"},
                                   {"label": "Récolte", "start": "2027-06-10", "end": "2027-09-30"}])
    assert svg.startswith("<svg") and svg.count(f'fill="{plants_reference.GREY}"') == 3
    assert "Pépinière : du 15-02-2027 au 27-03-2027, 41 jours" in svg and "Récolte : du 10-06-2027 au 30-09-2027, 113 jours" in svg
    assert "".join(__import__("re").findall(r">([A-Z])</text>", svg))[:12] == "JFMAMJJASOND"


def test_dates_bar_graph_wraps_over_new_year_and_ignores_invalid_periods():
    wrapped = plants_reference.dates_bar_svg([{"label": "Récolte", "start": "2026-11-20", "end": "2027-02-10"}])
    assert wrapped.count(f'fill="{plants_reference.GREY}"') == 2                          # novembre-décembre puis janvier-février
    assert plants_reference.dates_bar_svg([{"label": "x", "start": "", "end": ""}]) == ""
    assert plants_reference.dates_bar_svg([{"label": "x", "start": "2027-05-01", "end": "2027-04-01"}]) == ""    # fin avant début
    mixed = plants_reference.dates_bar_svg([{"label": "ok", "start": "2027-05-01", "end": "2027-05-31"},
                                     {"label": "ko", "start": "n'importe quoi", "end": "2027-05-31"}])
    assert mixed.count(f'fill="{plants_reference.GREY}"') == 1 and ">ko<" in mixed          # la ligne reste, sans barre
