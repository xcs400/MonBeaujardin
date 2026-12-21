from datetime import date

from nicegui import ui

from monbeaujardin.core.store import Store
from monbeaujardin.views import views_plan_parcelles as vpp


def child(i, length=2, width=1):
    return {"location_id": i, "name": f"P{i}", "bed_length": length, "bed_width": width}


def test_stored_positions_are_kept_even_outside_or_overlapping():
    plot = {"bed_length": 4, "bed_width": 4}
    stored = {"elements": [
        {"id": "1", "type": "bed", "x": -1.0, "y": 3.5, "orientation": "horizontal"},
        {"id": "2", "type": "bed", "x": -1.0, "y": 3.5, "orientation": "vertical"},
        {"id": "a", "type": "aisle", "x": 3.5, "y": 0, "w": 2, "h": 0.4},
    ]}
    result = {e["id"]: e for e in vpp.prepare_elements(plot, [child(1), child(2)], stored)}
    assert (result["1"]["x"], result["1"]["y"]) == (-1.0, 3.5)
    assert (result["2"]["x"], result["2"]["w"], result["2"]["h"]) == (-1.0, 1, 2)
    assert result["a"]["x"] == 3.5


def test_bed_too_large_is_still_drawn():
    result = vpp.prepare_elements({"bed_length": 1, "bed_width": 1}, [child(1, 3, 2)], {})
    assert (result[0]["x"], result[0]["y"], result[0]["w"]) == (0, 0, 3)


async def test_settings_tab_opens_the_editor(user, db):
    await user.open("/parametres")
    user.find("Plan des parcelles").click()
    await user.should_see("Ajouter une parcelle")


def test_global_view_keeps_positions_and_places_new_plots_below():
    plots = [{"location_id": i, "name": f"G{i}", "bed_length": 4, "bed_width": 3} for i in (1, 2)]
    data = {"parcelles": {"1": {"global": {"x": -2.0, "y": 1.0}, "elements": []}}}
    first, second = vpp.prepare_global(plots, data)
    assert (first["x"], first["y"]) == (-2.0, 1.0)
    assert (second["x"], second["y"]) == (0, 5)


def test_each_year_keeps_its_own_plan(db):
    store = Store(db)

    def length(year):
        return next(r["bed_length"] for r in store.location_rows(year) if r["location_id"] == 20)

    base = date.today().year
    store.save_location({"bed_length": 6}, 20, base + 1)
    assert (length(base), length(base + 1), length(base + 5)) == (4, 6, 6)
    store.save_layout(base, 13, [{"id": "a", "type": "aisle", "x": 1, "y": 0, "w": 2, "h": 0.4}])
    assert store.layout(base)["parcelles"]["13"]["elements"][0]["id"] == "a"
    assert "13" not in store.layout(base + 1)["parcelles"]
    store.delete_location(20, base + 1)
    assert 20 in {r["location_id"] for r in store.location_rows(base)}
    assert 20 not in {r["location_id"] for r in store.location_rows(base + 1)}


# ---------------------------------------------------------------- vue d'ensemble : les planches (vertes) doivent s'afficher
def test_global_view_draws_the_beds_of_each_plot_with_their_dimensions():
    plots = [{"location_id": 1, "name": "G1", "bed_length": 8, "bed_width": 4}]
    stored = {"parcelles": {"1": {"global": {"x": 0, "y": 0}, "elements": [
        {"id": "10", "type": "bed", "x": 0.0, "y": 0.0, "orientation": "horizontal"},      # tel que le rend load_layout : sans w ni h
        {"id": "a", "type": "aisle", "name": "Allée", "x": 2.0, "y": 0.0, "w": 1.0, "h": 0.4}]}}}
    (plain,) = vpp.prepare_global(plots, stored)                                           # sans éléments préparés
    assert [c["id"] for c in plain["children"]] == ["a"]                                    # jamais un enfant non dessinable
    prepared = {1: vpp.prepare_elements(plots[0], [child(10, 3, 1)], stored["parcelles"]["1"])}
    (item,) = vpp.prepare_global(plots, stored, prepared)
    assert {c["id"]: (c["type"], c["w"], c["h"]) for c in item["children"]} == {"a": ("aisle", 1.0, 0.4), "10": ("bed", 3, 1)}


def test_drawable_keeps_only_elements_with_a_width_and_a_height():
    items = [{"w": 2, "h": 1}, {"w": 0, "h": 1}, {"x": 1}, {"w": "3", "h": "1.5"}, "pas un dict", {"w": None, "h": 2}]
    assert vpp.drawable(items) == [{"w": 2, "h": 1}, {"w": "3", "h": "1.5"}]


async def test_overview_receives_every_bed_with_its_size_without_editing_a_plot_first(user, db):
    """Avant la correction, les planches n'apparaissaient dans la vue d'ensemble qu'après modification d'un terrain."""
    import html as htmllib
    import json
    import re
    from monbeaujardin.core import appstate
    await user.open("/parametres")
    user.find("Plan des parcelles").click()
    await user.should_see("Vue d'ensemble")
    content = next(e.content for e in user.find(kind=ui.html).elements if 'data-mode="global"' in e.content)
    items = json.loads(htmllib.unescape(re.search(r'<div class="garden-data" hidden>(.*?)</div>', content, re.S).group(1)))
    rows = appstate.STORE.location_rows(date.today().year)
    assert items
    for plot in items:
        beds = [r for r in rows if r["parent_id"] == int(plot["id"]) and r["bed_length"] and r["bed_width"]]
        drawn = [c for c in plot["children"] if c["type"] == "bed"]
        assert {c["id"] for c in drawn} == {str(r["location_id"]) for r in beds}, plot["name"]      # toutes les planches
        for c in drawn:
            assert c["w"] > 0 and c["h"] > 0
            source = next(r for r in beds if str(r["location_id"]) == c["id"])
            assert sorted((c["w"], c["h"])) == sorted((source["bed_length"], source["bed_width"]))  # dimensions de la planche
