from datetime import date, timedelta

from monbeaujardin.core.store import Store


def placed(store, planting_type):
    for row in store.location_occupations():
        planting = store.get_planting(row["planting_id"])
        if planting["planting_type"] == planting_type and len(planting["emplacements"]) == 1:
            return planting, row["location_id"]
    raise AssertionError("aucune série de ce type")


def day(value):
    return date.fromisoformat(str(value)[:10])


def test_dragging_a_nursery_series_keeps_the_sowing_date(db):
    store = Store(db)
    before, _ = placed(store, 2)
    store.shift_planting(before["planting_id"], 7, keep_sowing=True)
    after = store.get_planting(before["planting_id"])
    assert day(after["planting_date"]) == day(before["planting_date"]) + timedelta(7)
    assert after["dtt"] == before["dtt"] + 7          # donc semis inchangé


def test_move_to_another_bed_keeps_length_and_dates(db):
    store = Store(db)
    before, source = placed(store, 2)
    year = day(before["planting_date"]).year
    target = next(r["location_id"] for r in store.location_rows(year)
                  if r["is_leaf"] and r["location_id"] != source)
    store.move_assignment(before["planting_id"], source, target, year)
    after = store.get_planting(before["planting_id"])
    assert [r["location_id"] for r in after["emplacements"]] == [target]
    assert after["planting_date"] == before["planting_date"]


def test_series_without_length_is_still_to_place(db):
    store = Store(db)
    planting, _ = placed(store, 2)
    pid, year = planting["planting_id"], day(planting["planting_date"]).year
    store.unassign_planting(pid)
    store.set_planting_length(pid, 0)
    row = next(r for r in store.plantings_to_place(year) if r["planting_id"] == pid)
    assert row["no_length"]
    store.set_planting_length(pid, 3)
    after = store.get_planting(pid)
    assert after["length"] == 3 and after["planting_date"] == planting["planting_date"]


async def test_unplaced_checkbox_is_remembered(user, db):
    from nicegui import ui
    await user.open("/parcellaire")
    box = next(c for c in user.find(kind=ui.checkbox).elements if c.text == "Séries à placer")
    assert box.value is True
    box.set_value(False)
    await user.open("/plan")
    await user.open("/parcellaire")
    box = next(c for c in user.find(kind=ui.checkbox).elements if c.text == "Séries à placer")
    assert box.value is False
