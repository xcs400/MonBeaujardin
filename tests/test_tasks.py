import sqlite3
from datetime import date

import pytest

from monbeaujardin.logic import task_logic
from monbeaujardin.core.store import DBGardenError, Store


def q(db, sql, *a):
    c = sqlite3.connect(db)
    try:
        return c.execute(sql, a).fetchall()
    finally:
        c.close()


@pytest.fixture
def store(db):
    return Store(db)


def T(**kw):
    base = {"task_id": 1, "assigned_date": "2022-05-15", "completed_date": None, "type": "Irrigation",
            "method": None, "implement": None, "description": None, "targets": "", "task_type_id": 6,
            "kind": "planting"}
    return {**base, **kw}


# ---------------------------------------------------------------- logique pure
def test_week_bounds_and_navigation():
    assert task_logic.week_bounds(2022, 19) == ("2022-05-09", "2022-05-15")
    assert task_logic.shift_week(2022, 52, 1) == (2023, 1)
    assert task_logic.shift_week(2021, 1, -1) == (2020, 53)
    assert task_logic.clamp_week(2022, 99) == (2022, 52)
    assert task_logic.clamp_week(2022, 0) == (2022, 1)


def test_status_and_visibility():
    today = date(2022, 5, 12)
    assert task_logic.status(T(), today) == task_logic.TODO
    assert task_logic.status(T(assigned_date="2022-05-01"), today) == task_logic.LATE
    assert task_logic.status(T(completed_date="2022-05-02"), today) == task_logic.DONE
    mon, sun = "2022-05-09", "2022-05-15"
    old = T(assigned_date="2022-04-01")
    assert task_logic.visible_in_week(old, mon, sun, today)             # rappel dans la semaine courante
    assert not task_logic.visible_in_week(old, "2022-05-16", "2022-05-22", today)   # semaine future : pas de rappel
    assert not task_logic.visible_in_week(old, "2022-04-04", "2022-04-10", today)   # semaine passée sans la tâche
    done = T(assigned_date="2022-04-01", completed_date="2022-05-10")
    assert task_logic.visible_in_week(done, mon, sun, today)            # rangée à sa date de réalisation


def test_filter_and_sort():
    today = date(2022, 5, 12)
    tasks = [T(task_id=1, assigned_date="2022-05-10"),
             T(task_id=2, assigned_date="2022-05-20"),
             T(task_id=3, assigned_date="2022-05-11", completed_date="2022-05-11", type="Désherber"),
             T(task_id=4, assigned_date="2022-05-02", targets="Carotte — Nantaise")]
    got = task_logic.filter_tasks(tasks, "2022-05-09", "2022-05-15", today=today)
    assert [t["task_id"] for t in got] == [4, 1, 3]                     # retard, à faire, faite
    only_done = task_logic.filter_tasks(tasks, "2022-05-09", "2022-05-15", show_todo=False,
                                        show_late=False, today=today)
    assert [t["task_id"] for t in only_done] == [3]
    found = task_logic.filter_tasks(tasks, "2022-05-09", "2022-05-15", needle="carotte", today=today)
    assert [t["task_id"] for t in found] == [4]


def test_group_by_type_follows_type_order_and_keeps_inner_order():
    tasks = [T(task_id=1, task_type_id=6, type="Irrigation"),
             T(task_id=2, task_type_id=3, type="Planter"),
             T(task_id=3, task_type_id=1, type="Semis direct"),
             T(task_id=4, task_type_id=6, type="Irrigation")]
    groups = task_logic.group_by_type(tasks)
    assert [h["type"] for h, _ in groups] == ["Semis direct", "Planter", "Irrigation"]
    assert [t["task_id"] for t in groups[2][1]] == [1, 4]
    assert task_logic.group_by_type([]) == []


def test_can_delete_refuses_planting_tasks():
    assert task_logic.can_delete(T(task_type_id=3, planting_ids=[42]))
    assert not task_logic.can_delete(T(task_type_id=3, planting_ids=[]))
    assert not task_logic.can_delete(T(task_type_id=6))
    assert not task_logic.can_delete(T(task_type_id=3, kind="location", planting_ids=[42]))


# ---------------------------------------------------------------- store
def test_list_tasks_week_and_late(store, db):
    week = store.list_tasks("2022-05-09", "2022-05-15")
    assert [t["task_id"] for t in week if t["task_id"] == 1]            # semis/plantation du 15/05
    t1 = next(t for t in week if t["task_id"] == 1)
    assert t1["type"] == "Planter" and t1["target_labels"] and t1["kind"] == "planting"
    later = store.list_tasks("2022-05-16", "2022-05-22", include_late=True)
    assert any(t["assigned_date"] < "2022-05-16" for t in later)
    assert not any(t["assigned_date"] < "2022-05-16" for t in store.list_tasks("2022-05-16", "2022-05-22"))


def test_save_task_for_series_and_edit(store, db):
    pids = [r[0] for r in q(db, "SELECT planting_id FROM planting ORDER BY planting_id LIMIT 3")]
    tid = store.save_task({"task_type_id": 6, "assigned_date": "2022-06-01", "labor_time": "1h30",
                           "duration": 2, "description": " arroser ", "planting_ids": pids[:2]})
    t = store.get_task(tid)
    assert t["labor_time"] == "01:30" and t["description"] == "arroser" and t["duration"] == 2
    assert set(t["planting_ids"]) == set(pids[:2])
    store.save_task({"task_type_id": 14, "assigned_date": "2022-06-02", "planting_ids": [pids[1], pids[2]]}, tid)
    t = store.get_task(tid)
    assert t["type"] == "Désherber" and set(t["planting_ids"]) == {pids[1], pids[2]}


def test_save_task_for_locations_and_kind_switch_refused(store, db):
    lid = q(db, "SELECT location_id FROM location LIMIT 1")[0][0]
    pid = q(db, "SELECT planting_id FROM planting LIMIT 1")[0][0]
    tid = store.save_task({"task_type_id": 16, "assigned_date": "2022-06-01", "location_ids": [lid]})
    t = store.get_task(tid)
    assert t["kind"] == "location" and t["location_ids"] == [lid]
    with pytest.raises(DBGardenError, match="Impossible de passer"):
        store.save_task({"task_type_id": 16, "assigned_date": "2022-06-01", "planting_ids": [pid]}, tid)
    assert store.get_task(tid)["location_ids"] == [lid]                 # rien n'a changé


@pytest.mark.parametrize("bad, msg", [
    ({"task_type_id": None, "planting_ids": [1]}, "type de tâche"),
    ({"task_type_id": 6, "assigned_date": "31/12/2022", "planting_ids": [1]}, "Date invalide"),
    ({"task_type_id": 6, "assigned_date": "2022-06-01"}, "au moins une série"),
    ({"task_type_id": 6, "assigned_date": "2022-06-01", "planting_ids": [1], "location_ids": [1]}, "pas les deux"),
    ({"task_type_id": 6, "assigned_date": "2022-06-01", "planting_ids": [1], "duration": -1}, "négative"),
    ({"task_type_id": 6, "assigned_date": "2022-06-01", "planting_ids": [1], "labor_time": "abc"}, "Temps"),
])
def test_save_task_validation_writes_nothing(store, db, bad, msg):
    before = q(db, "SELECT COUNT(*) FROM task")[0][0]
    with pytest.raises(DBGardenError, match=msg):
        store.save_task(bad)
    assert q(db, "SELECT COUNT(*) FROM task")[0][0] == before


def test_done_shift_and_delete(store, db):
    pid = q(db, "SELECT planting_id FROM planting LIMIT 1")[0][0]
    tid = store.save_task({"task_type_id": 6, "assigned_date": "2022-06-01", "planting_ids": [pid]})
    assert store.shift_task(tid, 7) == "2022-06-08"
    assert store.shift_task(tid, -14) == "2022-05-25"
    store.set_task_done(tid, "2022-05-26")
    assert store.get_task(tid)["completed_date"] == "2022-05-26"
    with pytest.raises(DBGardenError, match="déjà faite"):
        store.shift_task(tid, 7)
    store.set_task_done(tid, None)
    assert store.get_task(tid)["completed_date"] is None
    store.delete_task(tid)
    assert store.get_task(tid) is None
    assert q(db, "SELECT COUNT(*) FROM planting_task WHERE task_id=?", tid)[0][0] == 0


def test_cannot_delete_planting_task_and_shift_moves_linked_task(store, db):
    row = q(db, "SELECT task_id FROM task WHERE task_type_id IN (1,2,3) AND link_task_id IS NULL "
                "AND task_id IN (SELECT task_id FROM planting_task) LIMIT 1")[0]
    with pytest.raises(DBGardenError, match="définit les dates"):
        store.delete_task(row[0])
    linked = q(db, "SELECT task_id, link_task_id, link_days, assigned_date FROM task "
                   "WHERE link_task_id IS NOT NULL AND completed_date IS NULL LIMIT 1")
    if linked:
        tid, parent, days, _ = linked[0]
        store.shift_task(parent, 7)
        new_parent = q(db, "SELECT assigned_date FROM task WHERE task_id=?", parent)[0][0]
        assert store.get_task(tid)["assigned_date"] == task_logic.shift_date(new_parent, days)


def test_task_writes_blocked_when_read_only(store, db):
    store.read_only = True
    with pytest.raises(DBGardenError):
        store.set_task_done(1, "2022-05-20")


# ---------------------------------------------------------------- calendrier global : logique pure
def test_icons_and_legend():
    assert task_logic.icon_for(6)[0] == "water_drop" and task_logic.icon_for(23)[0] == "shopping_basket"
    assert task_logic.icon_for(9999) == task_logic.DEFAULT_ICON
    assert all(color.startswith("#") for _, color in task_logic.TASK_ICONS.values())
    tasks = [T(task_id=1, task_type_id=6, type="Arroser"), T(task_id=2, task_type_id=1, type="Semis direct"),
             T(task_id=3, task_type_id=6, type="Arroser")]
    legend = task_logic.legend_for(tasks)
    assert [(tid, name) for tid, name, *_ in legend] == [(1, "Semis direct"), (6, "Arroser")]
    assert task_logic.legend_for([]) == []


def test_week_and_month_grids():
    assert task_logic.monday_of("2026-12-13") == "2026-12-07"                  # dimanche → lundi précédent
    days = task_logic.week_days("2026-12-09")
    assert days[0] == "2026-12-07" and days[-1] == "2026-12-13" and len(days) == 7
    weeks = task_logic.month_weeks("2026-12-15")
    assert weeks[0][0] == "2026-11-30" and weeks[-1][-1] == "2027-01-03"       # semaines complètes autour du mois
    assert all(len(w) == 7 for w in weeks) and len(weeks) == 5
    assert task_logic.calendar_range("week", "2026-12-09") == ("2026-12-07", "2026-12-13")
    assert task_logic.calendar_range("month", "2026-12-15") == ("2026-11-30", "2027-01-03")


def test_shift_anchor_and_labels():
    assert task_logic.shift_anchor("week", "2026-12-30", 1) == "2027-01-06"
    assert task_logic.shift_anchor("week", "2026-01-05", -1) == "2025-12-29"
    assert task_logic.shift_anchor("month", "2026-01-31", 1) == "2026-02-28"      # jour ramené à la fin du mois
    assert task_logic.shift_anchor("month", "2026-01-15", -1) == "2025-12-15"
    assert task_logic.shift_anchor("month", "2026-12-15", 1) == "2027-01-15"
    assert task_logic.period_label("month", "2026-12-15") == "Décembre 2026"
    assert task_logic.period_label("week", "2026-12-09") == "S50 · 7 – 13 décembre 2026"
    assert task_logic.period_label("week", "2026-12-30") == "S53 · 28 décembre – 3 janvier 2027"


def test_planned_by_day_keeps_only_planned_tasks_in_range():
    tasks = [T(task_id=1, assigned_date="2026-12-08", task_type_id=6),
             T(task_id=2, assigned_date="2026-12-08", task_type_id=1),
             T(task_id=3, assigned_date="2026-12-01", completed_date="2026-12-09"),      # faite : exclue
             T(task_id=4, assigned_date="2026-12-20"),                                    # hors période
             T(task_id=5, assigned_date="2026-12-07")]
    by_day = task_logic.planned_by_day(tasks, "2026-12-07", "2026-12-13")
    assert sorted(by_day) == ["2026-12-07", "2026-12-08"]
    assert [t["task_id"] for t in by_day["2026-12-08"]] == [2, 1]                 # trié par type puis id
    with_done = task_logic.planned_by_day(
        tasks, "2026-12-07", "2026-12-13", include_done=True)
    assert [t["task_id"] for t in with_done["2026-12-09"]] == [3]                 # rangée à la date faite


def test_distinct_series_one_photo_per_variety():
    task = {"series": [{"crop": "Carotte", "variety": "Nantaise"}, {"crop": "Carotte", "variety": "Nantaise"},
                       {"crop": "Carotte", "variety": "Chantenay"}, {"crop": "Radis", "variety": "Cerise"}]}
    assert [s["variety"] for s in task_logic.distinct_series(task)] == ["Nantaise", "Chantenay", "Cerise"]
    assert task_logic.distinct_series({}) == []


def test_set_task_date_moves_only_planned_tasks(store, db):
    pid = q(db, "SELECT planting_id FROM planting LIMIT 1")[0][0]
    tid = store.save_task({"task_type_id": 6, "assigned_date": "2030-01-10", "planting_ids": [pid]})
    assert store.set_task_date(tid, "2030-01-15") == "2030-01-15"
    assert store.get_task(tid)["assigned_date"] == "2030-01-15"
    with pytest.raises(DBGardenError, match="Date invalide"):
        store.set_task_date(tid, "15/01/2030")
    assert store.get_task(tid)["assigned_date"] == "2030-01-15"
    store.set_task_done(tid, "2030-01-16")
    with pytest.raises(DBGardenError, match="déjà faite"):
        store.set_task_date(tid, "2030-01-20")
    with pytest.raises(DBGardenError, match="n'existe plus"):
        store.set_task_date(987654, "2030-01-20")
