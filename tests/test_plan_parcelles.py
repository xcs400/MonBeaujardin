from datetime import date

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
