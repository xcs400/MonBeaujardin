import sqlite3
from datetime import date

from monbeaujardin.logic import achat


def serie(pid, crop, variety, ptype, plants, seeds, start, sow=None, company="", to_start=None):
    return {"planting_id": pid, "crop": crop, "variety": variety, "seed_company": company, "planting_type": ptype,
            "plants_needed": plants, "seeds_number": seeds, "plants_to_start": to_start if to_start is not None else plants,
            "planting_date": start, "sowing_date": sow or start}


SERIES = [
    serie(1, "Tomate", "Rio Grande", 3, 12, 0, "2027-05-10", company="Pépinière Martin"),      # plants achetés
    serie(2, "Tomate", "Rio Grande", 3, 8, 0, "2027-06-20", company="Pépinière Martin"),       # même variété : regroupée
    serie(3, "Carotte", "Nantaise", 1, 200, 400, "2027-04-01", company="Graines SA"),          # semis direct, 2 graines/trou
    serie(4, "Poireau", "Bleu", 2, 54, 60, "2027-05-15", sow="2027-03-01", to_start=60),       # pépinière : semée en mars
    serie(5, "Tomate", "Rio Grande", 3, 5, 0, "2028-05-01", company="Pépinière Martin"),       # autre année
    serie(6, "Courge", "Butternut", 3, 0, 0, "2027-05-01"),                                    # rien à acheter
    serie(7, "Radis", "Rond", 1, 100, 100, None),                                              # sans date : ignorée
]


def test_each_planting_type_goes_to_its_own_list():
    lists = achat.purchase_lists(SERIES, 2027)
    assert [r["variety"] for r in lists["plants"]] == ["Rio Grande"]
    assert [r["variety"] for r in lists["seeds_direct"]] == ["Nantaise"]
    assert [r["variety"] for r in lists["seeds_nursery"]] == ["Bleu"]


def test_same_variety_is_grouped_with_the_detail_of_each_series():
    (tomato,) = achat.purchase_lists(SERIES, 2027)["plants"]
    assert tomato["quantity"] == 20 and tomato["series"] == 2 and tomato["company"] == "Pépinière Martin"
    assert tomato["first"] == "2027-05-10"
    assert tomato["detail"] == "10-05-2027 : 12 ; 20-06-2027 : 8"          # dates au format de l'application


def test_seeds_use_the_stored_seed_count_and_nursery_shows_plants_to_produce():
    lists = achat.purchase_lists(SERIES, 2027)
    assert lists["seeds_direct"][0]["quantity"] == 400                      # 200 plants × 2 graines par trou
    nursery = lists["seeds_nursery"][0]
    assert (nursery["quantity"], nursery["to_start"]) == (60, 60) and nursery["first"] == "2027-03-01"   # semis en mars
    assert lists["seeds_direct"][0]["to_start"] == 0


def test_purchase_date_is_sowing_for_nursery_and_planting_otherwise():
    assert achat.buy_date(SERIES[3]) == "2027-03-01" and achat.buy_date(SERIES[0]) == "2027-05-10"


def test_year_filter_and_series_without_quantity_or_date_are_ignored():
    assert achat.purchase_years(SERIES) == [2027, 2028]
    assert achat.totals(achat.purchase_lists(SERIES, 2028)) == {"plants": 5, "seeds_direct": 0, "seeds_nursery": 0}
    assert achat.totals(achat.purchase_lists(SERIES, 2027)) == {"plants": 20, "seeds_direct": 400, "seeds_nursery": 60}
    assert achat.purchase_lists(SERIES, 2030) == {"plants": [], "seeds_direct": [], "seeds_nursery": []}


def test_from_date_keeps_only_what_is_still_to_buy():
    lists = achat.purchase_lists(SERIES, 2027, from_date="2027-03-15")       # le semis en pépinière (01-03) est passé
    assert lists["plants"][0]["quantity"] == 20 and lists["seeds_direct"][0]["quantity"] == 400 and not lists["seeds_nursery"]
    lists = achat.purchase_lists(SERIES, 2027, from_date="2027-05-01")
    assert lists["plants"][0]["quantity"] == 20 and not lists["seeds_direct"] and not lists["seeds_nursery"]
    lists = achat.purchase_lists(SERIES, 2027, from_date="2027-06-01")
    assert lists["plants"][0]["quantity"] == 8 and lists["plants"][0]["series"] == 1


def test_fractional_seed_counts_are_rounded_up_per_series():
    series = [serie(1, "Carotte", "Géantes", 1, 80, 81.6, "2027-04-01"), serie(2, "Carotte", "Géantes", 1, 80, 80, "2027-05-01")]
    (row,) = achat.purchase_lists(series, 2027)["seeds_direct"]
    assert row["quantity"] == 82 + 80 and row["detail"] == "01-04-2027 : 82 ; 01-05-2027 : 80"


def test_default_year_is_the_year_of_the_next_purchase():
    assert achat.default_year(SERIES, date(2026, 12, 20)) == 2027
    assert achat.default_year(SERIES, date(2027, 7, 1)) == 2028
    assert achat.default_year(SERIES, date(2030, 1, 1)) == 2028            # plus rien à venir : la plus récente
    assert achat.default_year([], date(2026, 1, 1)) is None


def test_varieties_of_different_suppliers_are_kept_apart_and_sorted():
    series = [serie(1, "Tomate", "B", 3, 3, 0, "2027-05-01", company="Z"), serie(2, "Tomate", "B", 3, 4, 0, "2027-05-02", company="A"),
              serie(3, "Ail", "Rose", 3, 9, 0, "2027-05-03")]
    rows = achat.purchase_lists(series, 2027)["plants"]
    assert [(r["crop"], r["company"], r["quantity"]) for r in rows] == [("Ail", "", 9), ("Tomate", "A", 4), ("Tomate", "Z", 3)]


# ---------------------------------------------------------------- PMG et poids total
def test_parse_pmg_reads_single_values_and_ranges():
    assert achat.parse_pmg("40") == (40, 40)
    assert achat.parse_pmg("1,5-1,8") == (1.5, 1.8)
    assert achat.parse_pmg("8–12") == (8, 12)
    assert achat.parse_pmg("") is None and achat.parse_pmg(None) is None and achat.parse_pmg("n.c.") is None


def test_pmg_range_spans_all_the_sheets_of_a_crop():
    assert achat.pmg_range("Céleri") == (0.35, 0.4)           # branche 0,4 / rave 0,35
    assert achat.pmg_range("Tomate") == (2.3, 3.5)
    assert achat.pmg_range("Ail") is None                     # pas de fiche de semis


def test_fmt_range_adapts_decimals_and_collapses_equal_bounds():
    assert achat.fmt_range(0.4, 0.8) == "0,4–0,8"
    assert achat.fmt_range(0.024, 0.036) == "0,024–0,036"
    assert achat.fmt_range(12.34, 15.0) == "12,3–15"
    assert achat.fmt_range(1234.4, 1234.4) == "1234"
    assert achat.fmt_range(5, 5) == "5"
    assert achat.fmt_range(None, None) == ""


def test_seed_lines_get_pmg_and_total_weight_range_but_not_plants():
    pmg = {"Carotte": (1, 2), "Poireau": (2.5, 3.5)}
    lists = achat.purchase_lists(SERIES, 2027, pmg_of=pmg.get)
    (carrot,) = lists["seeds_direct"]
    assert carrot["pmg"] == "1–2" and carrot["weight"] == "0,4–0,8"            # 400 graines × 1 à 2 g / 1000
    (leek,) = lists["seeds_nursery"]
    assert leek["pmg"] == "2,5–3,5" and leek["weight"] == "0,15–0,21"          # 60 graines
    (tomato,) = lists["plants"]
    assert tomato["pmg"] == "" and tomato["weight"] == ""


def test_weight_uses_the_total_quantity_of_the_grouped_line():
    series = [serie(1, "Carotte", "N", 1, 0, 300, "2027-04-01"), serie(2, "Carotte", "N", 1, 0, 700, "2027-05-01")]
    (row,) = achat.purchase_lists(series, 2027, pmg_of=lambda crop: (1, 2))["seeds_direct"]
    assert row["quantity"] == 1000 and row["weight"] == "1–2"


def test_unknown_pmg_leaves_the_cells_empty():
    (row,) = achat.purchase_lists(SERIES, 2027, pmg_of=lambda crop: None)["seeds_direct"]
    assert row["pmg"] == "" and row["weight"] == ""


def test_excel_has_pmg_weight_and_a_single_date_column():
    from io import BytesIO
    from openpyxl import load_workbook
    lists = achat.purchase_lists(SERIES, 2027, pmg_of={"Carotte": (1, 2)}.get)
    ws = load_workbook(BytesIO(achat.excel(lists))).active
    headers = [c.value for c in ws[1]]
    assert headers == ["Culture", "Variété", "Fournisseur", "Quantité", "PMG (g)", "Poids total (g)", "Séries",
                       "À planter / à semer à"]
    carrot = next(r for r in ws.iter_rows(min_row=2, values_only=True) if r[0] == "Carotte")
    assert carrot[4] == "1–2" and carrot[5] == "0,4–0,8" and carrot[7] == "01-04-2027 : 400"


# ---------------------------------------------------------------- écran
def _expected(db, year):
    """Totaux recalculés directement en SQL, indépendamment de la logique testée (arrondi au supérieur par série)."""
    import math
    con = sqlite3.connect(db)
    def total(ptype, column, date_column):
        rows = con.execute(f"SELECT {column} FROM planting_view WHERE planting_type=? AND {column}>0 "
                           f"AND substr({date_column},1,4)=?", (ptype, str(year))).fetchall()
        return sum(math.ceil(round(r[0], 6)) for r in rows)
    return {"plants": total(3, "plants_needed", "planting_date"), "seeds_direct": total(1, "seeds_number", "planting_date"),
            "seeds_nursery": total(2, "seeds_number", "sowing_date")}


async def test_achat_tab_lists_plants_and_seeds_for_the_chosen_year(user, db):
    from nicegui import ui
    await user.open("/plan")
    user.find(content="Achat").click()          # le menu recharge la page sur la sous-page choisie
    await user.should_see("Plants à acheter")
    await user.should_see("Graines — semis direct")
    await user.should_see("Graines — semis en pépinière")
    year = next(iter(user.find(marker="achat-year").elements))
    assert year.value in year.options
    for kind, expected in _expected(db, year.value).items():
        label = next(iter(user.find(marker=f"achat-total-{kind}").elements))
        assert label.text.replace("\u202f", "").split()[0] == str(expected), kind
    other = next(y for y in year.options if y != year.value and any(_expected(db, y).values()))
    year.set_value(other)
    import asyncio
    for kind, expected in _expected(db, other).items():
        for _ in range(60):                                          # le rafraîchissement est asynchrone
            label = next(iter(user.find(marker=f"achat-total-{kind}").elements))
            if label.text.replace("\u202f", "").split()[0] == str(expected):
                break
            await asyncio.sleep(0.05)
        assert label.text.replace("\u202f", "").split()[0] == str(expected), (other, kind)
