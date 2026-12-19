import pytest

from monbeaujardin.logic import plan_logic
from monbeaujardin.core.store import DBGardenError, Store


def make(store, year_offset=0, end_year=None):
    """Une série pérenne copiée depuis une série placée de la base de test."""
    source = next(r for r in store.location_occupations()
                  if store.get_planting(r["planting_id"])["planting_type"] == 1)
    pid = source["planting_id"]
    planting = store.get_planting(pid)
    start = int(str(planting["planting_date"])[:4])
    values = {**planting, "perennial_end": f"{end_year or start + 3}-10-31",
              "locations": [{"location_id": r["location_id"], "length": r["length"]}
                            for r in planting["emplacements"]]}
    store.save_planting(values, pid)
    return pid, start, source["location_id"]


def test_perennial_keeps_the_bed_occupied_until_its_end(db):
    store = Store(db)
    pid, start, location = make(store)
    row = next(r for r in store.location_occupations(start + 2) if r["planting_id"] == pid)
    assert row["end"].startswith(f"{start + 3}-10-31")
    assert any(r["planting_id"] == pid for r in store.list_plan(start + 3))
    assert not any(r["planting_id"] == pid for r in store.list_plan(start + 4))


def test_harvest_repeats_on_the_same_dates_every_year(db):
    store = Store(db)
    pid, start, _ = make(store)
    row = next(r for r in store.list_plan(start) if r["planting_id"] == pid)
    first = plan_logic.perennial_harvests(row, start)[0]
    later = plan_logic.perennial_harvests(row, start + 2)
    assert later[0][0][4:] == first[0][4:] and later[0][0][:4] == str(start + 2)
    assert plan_logic.perennial_harvests(row, start + 4) == []


def test_end_date_must_follow_the_first_harvest(db):
    store = Store(db)
    pid, start, _ = make(store)
    planting = store.get_planting(pid)
    with pytest.raises(DBGardenError):
        store.save_planting({**planting, "perennial_end": f"{start - 1}-01-01",
                             "locations": []}, pid)


def test_bed_with_a_perennial_cannot_leave_the_plan(db):
    store = Store(db)
    pid, start, location = make(store)
    with pytest.raises(DBGardenError, match="pérenne"):
        store.delete_location(location, start + 1)
