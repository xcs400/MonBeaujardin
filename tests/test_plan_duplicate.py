"""Plan des parcelles : dupliquer une parcelle et ses sous-parcelles pour une autre année."""
import asyncio
import sqlite3
from datetime import date

import pytest
from nicegui import ui

from monbeaujardin.core import appstate
from monbeaujardin.core.store import DBGardenError, Store
from monbeaujardin.views import views_plan_parcelles as vpp

CENTRE, GAUCHE = 13, 49                 # parcelles de la base de test (Centre : T1R1..T1R4 = 20, 26, 27, 28)
AISLE = {"id": "allee-1", "type": "aisle", "name": "Allée", "x": 1.0, "y": 0.2, "w": 2.0, "h": 0.4}


def sql(db, query, *args):
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in con.execute(query, args).fetchall()]
    finally:
        con.close()


def geometry(db, year, ids):
    marks = ",".join("?" for _ in ids)
    return sql(db, f"SELECT location_id, bed_length, bed_width, x, y, orientation, gx, gy FROM location_year "
                   f"WHERE year=? AND location_id IN ({marks}) ORDER BY location_id", year, *ids)


def aisles(db, year, parent):
    return sql(db, "SELECT aisle_id, name, x, y, w, h FROM aisle WHERE year=? AND parent_id=? ORDER BY aisle_id",
               year, parent)


@pytest.fixture
def store(db):
    store = Store(db)
    # un plan 2026 personnalisé : un lit déplacé et tourné, une allée, une position dans la vue d'ensemble
    store.save_layout(2026, CENTRE, [AISLE, {"id": "20", "type": "bed", "x": 0.5, "y": 1.25, "orientation": "vertical"}])
    store.save_layout(2026, None, [{"id": str(CENTRE), "x": 7.5, "y": 3.0}])
    return store


CENTRE_IDS = [13, 20, 26, 27, 28]


# ---------------------------------------------------------------- copie
def test_duplicate_copies_the_plot_its_beds_and_its_aisles_to_a_new_year(store, db):
    info = store.duplicate_plot(CENTRE, 2026, 2028)
    assert (info["plot"], info["locations"], info["aisles"], info["added"], info["replaced"]) == \
        ("Parcelle Centre", 5, 1, 0, 5)
    assert geometry(db, 2028, CENTRE_IDS) == geometry(db, 2026, CENTRE_IDS)
    assert aisles(db, 2028, CENTRE) == aisles(db, 2026, CENTRE) == [
        {"aisle_id": "allee-1", "name": "Allée", "x": 1.0, "y": 0.2, "w": 2.0, "h": 0.4}]
    bed = next(r for r in geometry(db, 2028, [20]))
    assert (bed["x"], bed["y"], bed["orientation"]) == (0.5, 1.25, "vertical")
    assert next(r for r in geometry(db, 2028, [CENTRE]))["gx"] == 7.5               # position dans la vue d'ensemble
    layout = store.layout(2028)["parcelles"][str(CENTRE)]
    assert {"20", "allee-1"} <= {e["id"] for e in layout["elements"]}                # lit déplacé et allée reprises


def test_the_target_year_gets_its_own_plan_and_other_plots_stay_as_they_were(store, db):
    assert store.plan_source_year(2028) == 2026                                      # hérite avant la copie
    info = store.duplicate_plot(CENTRE, 2026, 2028)
    assert info["plan_created"] is True and store.plan_source_year(2028) == 2028
    others = [r["location_id"] for r in store.location_rows(2026) if r["location_id"] not in CENTRE_IDS]
    assert geometry(db, 2028, others) == geometry(db, 2026, others)                  # le reste du plan est repris tel quel
    assert {r["location_id"] for r in store.location_rows(2028)} == {r["location_id"] for r in store.location_rows(2026)}


def test_existing_version_in_the_target_year_is_overwritten_but_other_plots_are_not(store, db):
    store.save_location({"bed_length": 6}, 20, 2027)                                # 2027 : plan propre, lit 20 de 6 m
    store.save_location({"bed_length": 9}, GAUCHE, 2027)                            # et une autre parcelle modifiée
    store.save_layout(2027, CENTRE, [{**AISLE, "id": "ancienne", "x": 3.0}])
    assert next(r for r in geometry(db, 2027, [20]))["bed_length"] == 6
    info = store.duplicate_plot(CENTRE, 2026, 2027)
    assert info["exists"] is True and info["plan_created"] is False
    assert next(r for r in geometry(db, 2027, [20]))["bed_length"] == 4.0            # écrasé par la version 2026
    assert [a["aisle_id"] for a in aisles(db, 2027, CENTRE)] == ["allee-1"]          # l'ancienne allée a disparu
    assert next(r for r in geometry(db, 2027, [GAUCHE]))["bed_length"] == 9          # l'autre parcelle n'a pas bougé


def test_duplicating_twice_gives_the_same_result(store, db):
    store.duplicate_plot(CENTRE, 2026, 2029)
    once = (geometry(db, 2029, CENTRE_IDS), aisles(db, 2029, CENTRE))
    store.duplicate_plot(CENTRE, 2026, 2029)
    assert (geometry(db, 2029, CENTRE_IDS), aisles(db, 2029, CENTRE)) == once


def test_a_source_year_without_its_own_plan_uses_the_plan_it_inherits(store, db):
    info = store.duplicate_plot(CENTRE, 2031, 2033)                                  # 2031 reprend le plan 2026
    assert info["source_plan"] == 2026
    assert geometry(db, 2033, CENTRE_IDS) == geometry(db, 2026, CENTRE_IDS)


def test_places_beds_and_history_are_kept_not_duplicated(store, db):
    names = {r["location_id"]: r["name"] for r in sql(db, "SELECT location_id, name FROM location")}
    placed = sql(db, "SELECT planting_id, location_id, length FROM planting_location ORDER BY 1, 2")
    store.duplicate_plot(CENTRE, 2026, 2028)
    assert {r["location_id"]: r["name"] for r in sql(db, "SELECT location_id, name FROM location")} == names    # même identité
    assert sql(db, "SELECT planting_id, location_id, length FROM planting_location ORDER BY 1, 2") == placed   # séries intactes


# ---------------------------------------------------------------- ce qui est retiré
def years(db):
    return [r["year"] for r in sql(db, "SELECT year FROM plan_year ORDER BY 1")]


def years(db):
    return [r["year"] for r in sql(db, "SELECT year FROM plan_year ORDER BY 1")]


def test_beds_of_the_target_that_are_not_in_the_source_are_removed_with_a_warning(store, db):
    store.delete_location(52, 2027)                              # plan 2027 sans le lit 52 (T2R3) ; 2026 l'a encore
    name = sql(db, "SELECT name FROM location WHERE location_id=52")[0]["name"]
    assert 52 in {r["location_id"] for r in store.location_rows(2026)}
    assert sql(db, "SELECT 1 FROM planting_location WHERE planting_id=48 AND location_id=52")     # série 2026 placée dessus
    preview = store.preview_duplicate_plot(GAUCHE, 2027, 2026)   # copier 2027 sur 2026 : le lit 52 sera retiré de 2026
    assert preview["removed_ids"] == [52] and preview["removed"] == [name] and preview["exists"] is True
    assert preview["placed_on_removed"] == 1                     # la série 48 (2026) redeviendra « à placer »
    info = store.duplicate_plot(GAUCHE, 2027, 2026)
    assert info["removed"] == [name]
    assert 52 not in {r["location_id"] for r in store.location_rows(2026)}                        # retiré du plan 2026
    assert not sql(db, "SELECT 1 FROM planting_location WHERE planting_id=48 AND location_id=52")  # « à placer »
    assert sql(db, "SELECT 1 FROM planting_location WHERE planting_id=49 AND location_id=51")       # l'autre série reste
    assert geometry(db, 2026, [49, 50, 51, 53]) == geometry(db, 2027, [49, 50, 51, 53])             # le reste vient de la source


def test_series_of_earlier_years_are_never_affected_by_a_removal(store, db):
    """Modifier le plus ancien plan fige le passé dans un plan précédent : les séries de 2022 gardent leur lit."""
    assert years(db) == [2025, 2026]                             # 2025 : « passé figé » créé par la fixture
    store.delete_location(20, 2027)                              # plan 2027 sans le lit 20
    preview = store.preview_duplicate_plot(CENTRE, 2027, 2026)
    assert preview["removed_ids"] == [20] and preview["placed_on_removed"] == 0
    store.duplicate_plot(CENTRE, 2027, 2026)
    assert sql(db, "SELECT 1 FROM planting_location WHERE planting_id=9 AND location_id=20")       # série de 2022 : intacte
    assert 20 in {r["location_id"] for r in store.location_rows(2025)} and 20 in {r["location_id"] for r in store.location_rows(2022)}
    preview = store.preview_duplicate_plot(CENTRE, 2026, 2025)                                        # sur le plus ancien plan
    assert preview["removed_ids"] == [20] and preview["placed_on_removed"] == 0
    store.duplicate_plot(CENTRE, 2026, 2025)
    assert sql(db, "SELECT 1 FROM planting_location WHERE planting_id=9 AND location_id=20")       # figée dans le plan 2024
    assert 20 in {r["location_id"] for r in store.location_rows(2022)}


def test_preview_changes_nothing(store, db):
    before = sql(db, "SELECT year, location_id, bed_length, x, y FROM location_year ORDER BY 1, 2")
    preview = store.preview_duplicate_plot(CENTRE, 2026, 2030)
    assert preview["plan_created"] is True and preview["locations"] == 5 and preview["aisles"] == 1
    assert sql(db, "SELECT year, location_id, bed_length, x, y FROM location_year ORDER BY 1, 2") == before
    assert not sql(db, "SELECT 1 FROM plan_year WHERE year=2030")


# ---------------------------------------------------------------- refus
@pytest.mark.parametrize("plot,source,target,message", [
    (CENTRE, 2026, 2026, "différente"),
    (CENTRE, 2026, 1850, "invalide"),
    (CENTRE, 2026, 2500, "invalide"),
    (20, 2026, 2027, "pas une sous-parcelle"),
    (99999, 2026, 2027, "n'existe plus"),
])
def test_impossible_duplications_are_refused_with_a_message(store, plot, source, target, message):
    with pytest.raises(DBGardenError, match=message):
        store.duplicate_plot(plot, source, target)
    with pytest.raises(DBGardenError, match=message):
        store.preview_duplicate_plot(plot, source, target)


def test_a_plot_missing_from_the_source_plan_cannot_be_duplicated(store, db):
    store.save_location({"bed_length": 5}, GAUCHE, 2027)                            # plan 2027
    new_plot = store.create_locations([None], "Parcelle 2027", 1, 5, 3, 2027)[0]    # parcelle qui n'existe qu'en 2027
    with pytest.raises(DBGardenError, match="n'existe pas dans le plan 2026"):
        store.duplicate_plot(new_plot, 2026, 2028)
    assert not sql(db, "SELECT 1 FROM plan_year WHERE year=2028")                   # rien n'a été créé


def test_read_only_database_refuses_the_duplication(store, db):
    readonly = Store(db, True)
    with pytest.raises(DBGardenError, match="[Ll]ecture seule"):
        readonly.duplicate_plot(CENTRE, 2026, 2028)


# ---------------------------------------------------------------- texte de l'aperçu
def test_preview_text_describes_what_will_happen(store):
    text, warning = vpp.describe_duplication(store.preview_duplicate_plot(CENTRE, 2026, 2030))
    assert "existe déjà dans le plan 2030" in text and "4 sous-parcelles et 1 allée" in text and warning
    assert "n'a pas de plan propre" in text
    store.save_location({"bed_length": 6}, 20, 2027)
    extra = store.create_locations([CENTRE], "Lit en trop", 1, 2, 1, 2027)[0]
    extra_name = next(r["name"] for r in store.location_rows(2027) if r["location_id"] == extra)
    text, warning = vpp.describe_duplication(store.preview_duplicate_plot(CENTRE, 2026, 2027))
    assert "⚠ 1 sous-parcelle(s) du plan 2027" in text and extra_name in text and warning
    # une parcelle absente du plan de destination est « ajoutée », sans avertissement
    con = sqlite3.connect(store.path)
    con.execute(f"DELETE FROM location_year WHERE year=2027 AND location_id IN (13, 20, 26, 27, 28, {extra})")
    con.commit(); con.close()
    text, warning = vpp.describe_duplication(store.preview_duplicate_plot(CENTRE, 2026, 2027))
    assert text.startswith("« Parcelle Centre » sera ajoutée au plan 2027") and not warning


# ---------------------------------------------------------------- écran
async def until(cond, timeout: float = 4.0):
    last = None
    for _ in range(int(timeout / 0.05)):
        try:
            if cond():
                return
        except Exception as exc:
            last = exc
        await asyncio.sleep(0.05)
    raise AssertionError(f"l'interface ne s'est pas mise à jour à temps ({last})")


def mark(user, marker):
    return next(iter(user.find(marker=marker).elements))


async def open_plan(user) -> None:
    await user.open("/parametres")
    user.find("Plan des parcelles").click()
    await user.should_see("Ajouter une parcelle")


async def test_duplicate_button_opens_a_dialog_that_previews_and_copies(user, db):
    store = Store(db)
    store.save_layout(2026, CENTRE, [AISLE])
    await open_plan(user)
    user.find(marker=f"plot-duplicate-{CENTRE}").click()
    await user.should_see("Dupliquer « Parcelle Centre » vers une autre année")
    year = mark(user, "duplicate-year")
    year.set_value(2035)
    await until(lambda: "sera ajoutée" in mark(user, "duplicate-preview").text or "existe déjà" in mark(user, "duplicate-preview").text)
    assert "n'a pas de plan propre" in mark(user, "duplicate-preview").text
    user.find(marker="duplicate-confirm").click()
    await until(lambda: Store(db).plan_source_year(2035) == 2035)
    assert geometry(db, 2035, CENTRE_IDS) == geometry(db, 2026, CENTRE_IDS) and aisles(db, 2035, CENTRE)
    await user.should_see("copiée dans le plan 2035")


async def test_dialog_blocks_an_impossible_destination(user, db):
    await open_plan(user)
    user.find(marker=f"plot-duplicate-{CENTRE}").click()
    await user.should_see("Dupliquer « Parcelle Centre » vers une autre année")
    mark(user, "duplicate-year").set_value(date.today().year)                        # même année que celle affichée
    await until(lambda: "différente" in mark(user, "duplicate-preview").text)
    assert mark(user, "duplicate-confirm").enabled is False


async def test_duplicate_button_is_disabled_on_a_read_only_database(user, db):
    appstate.set_option(read_only=True)
    await open_plan(user)
    assert mark(user, f"plot-duplicate-{CENTRE}").enabled is False
