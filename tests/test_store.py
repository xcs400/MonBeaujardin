import sqlite3
from pathlib import Path

import pytest

from monbeaujardin.core import store
from monbeaujardin.core.store import DBGardenError, Store


def rows(path, sql, *a):
    c = sqlite3.connect(path)
    try:
        return c.execute(sql, a).fetchall()
    finally:
        c.close()


def test_parsers():
    assert store.parse_qty("1,5") == 1.5
    for bad in ("", "abc", "0", "-2"):
        with pytest.raises(DBGardenError):
            store.parse_qty(bad)
    assert store.norm_time("") == "00:00" and store.norm_time("5") == "00:05"
    assert store.norm_time("1h30") == "01:30" and store.norm_time("0:5") == "00:05"
    with pytest.raises(DBGardenError):
        store.norm_time("12:75")
    with pytest.raises(DBGardenError):
        store.parse_date("12/10/2026")


def test_split_equally_keeps_totals():
    parts = store.split_equally(10.0, 10, 3)
    assert round(sum(q for q, _ in parts), 3) == 10.0 and sum(m for _, m in parts) == 10
    assert store.split_equally(1.0, 0, 1) == [(1.0, 0)]


def test_v19_base_is_migrated_to_the_current_schema(db, tmp_path, monkeypatch):
    """La base figée v19 (tests/data/dbgarden_test_v19.db) est mise à jour automatiquement,
    sans perte de données, et une sauvegarde « avant-migration » est posée."""
    shutil = __import__("shutil")
    base = tmp_path / "v19.db"
    shutil.copy(Path(__file__).parent / "data" / "dbgarden_test_v19.db", base)
    monkeypatch.setattr(store, "BACKUP_DIR", tmp_path / "backups")
    s = Store(base)
    assert s.schema_version == store.EXPECTED_SCHEMA and s.writable
    before = rows("tests/data/dbgarden_test_v19.db", "select count(*) from planting")[0][0]
    assert rows(base, "select count(*) from planting")[0][0] == before
    assert rows(base, "select count(*) from planting_view")[0][0] == before
    c = sqlite3.connect(base)
    assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert c.execute("PRAGMA foreign_key_check").fetchall() == []
    dropped = {r[0] for r in c.execute("select name from sqlite_master where type='table'")}
    assert not (dropped & {"seeder", "user", "role", "expense", "template_task", "finished_reason"})
    c.close()
    assert any("avant-migration" in b["nom"] for b in s.list_backups())
    assert Store(base).schema_version == store.EXPECTED_SCHEMA     # idempotente


def test_read_only_and_schema(db):
    s = Store(db)
    assert s.writable and s.schema_version == store.EXPECTED_SCHEMA
    s.read_only = True
    with pytest.raises(DBGardenError):
        s.add_harvests("2026-10-01", 1, [49])
    assert Store("/nexiste/pas.db").status == "Aucune base sélectionnée."
    assert Store.check_file(db) == "" and "introuvable" in Store.check_file("/x.db")


def test_schema_mismatch_blocks_writes(db):
    c = sqlite3.connect(db); c.execute("PRAGMA user_version = 21"); c.commit(); c.close()
    s = Store(db)
    assert not s.writable and "21" in s.status
    with pytest.raises(DBGardenError):
        s.add_harvests("2026-10-01", 1, [49])


def test_add_split_update_delete_harvest(db):
    s = Store(db)
    before = rows(db, "select count(*) from harvest")[0][0]
    assert s.add_harvests("2026-11-01", 3.0, [48, 49]) == 2
    new = rows(db, "select date,time,quantity,planting_id from harvest order by harvest_id desc limit 2")
    assert {r[3] for r in new} == {48, 49} and round(sum(r[2] for r in new), 3) == 3.0
    assert all(r[1] == "00:00" for r in new)               # le temps n'est plus suivi
    hid = rows(db, "select max(harvest_id) from harvest")[0][0]
    s.update_harvest(hid, "2026-11-02", 9.5, 49)
    assert rows(db, "select date,time,quantity,planting_id from harvest where harvest_id=?", hid) \
        == [("2026-11-02", "00:00", 9.5, 49)]
    s.delete_harvest(hid)
    assert rows(db, "select count(*) from harvest")[0][0] == before + 1
    with pytest.raises(DBGardenError):
        s.update_harvest(999999, "2026-11-02", 1, 49)


def test_backup_made_once_before_first_write_and_valid(db):
    s = Store(db)
    assert s.list_backups() == []
    s.add_harvests("2026-11-01", 1, [49])
    s.add_harvests("2026-11-01", 1, [49])
    b = s.list_backups()
    assert len(b) == 1                                    # une seule sauvegarde par session
    copy = store.BACKUP_DIR / b[0]["nom"]
    n = sqlite3.connect(copy).execute("select count(*) from harvest").fetchone()[0]
    assert n == 36                                        # état d'avant l'écriture


def test_no_connection_left_open(db):
    import os
    s = Store(db)
    def opened():
        return sum("dbgarden.db" in os.path.realpath(f"/proc/self/fd/{f}") for f in os.listdir("/proc/self/fd"))
    for _ in range(3):
        s.list_harvests(2026); s.add_harvests("2026-11-01", 1, [49]); s.ref_list("family")
    assert opened() == 0


def test_series_in_progress_uses_dates_from_tasks(db):
    s = Store(db)
    allp = s.list_series()
    assert len(allp) == 38
    active = s.list_series(on_date="2026-10-12", only_active=True)
    assert {x["planting_id"] for x in active} == {48, 49}          # carotte + tomate cerise
    assert s.list_series(on_date="2026-12-01", only_active=True)[0]["planting_id"] == 48
    assert all(x["beg_harvest_date"] <= "2026-10-12" <= x["end_harvest_date"] for x in active)
    carrots = s.list_series(crop_id=allp[0]["crop_id"])
    assert carrots and all(x["crop_id"] == allp[0]["crop_id"] for x in carrots)
    assert s.get_series(49)["crop"] == "Tomate"


def test_referentials_crud_and_protection(db):
    s = Store(db)
    fid = s.ref_save("family", {"family": "Test famille", "interval": 3, "color": "#112233"})
    cid = s.ref_save("crop", {"crop": "Test espèce", "color": "#000000"}, parent_id=fid)
    vid = s.ref_save("variety", {"variety": "V1", "is_default": True}, parent_id=cid)
    vid2 = s.ref_save("variety", {"variety": "V2", "is_default": True}, parent_id=cid)
    assert rows(db, "select is_default from variety where variety_id in (?,?) order by 1", vid, vid2) == [(0,), (1,)]
    assert [u[0] for u in s.ref_usage("family", fid)] == ["espèces (supprimées avec la famille)"]
    s.ref_save("family", {"family": "Renommée", "interval": 4, "color": "#112233"}, item_id=fid)
    assert rows(db, "select family,interval from family where family_id=?", fid) == [("Renommée", 4)]
    s.ref_delete("family", fid)                           # cascade espèces/variétés sans séries
    assert rows(db, "select count(*) from variety where variety_id in (?,?)", vid, vid2) == [(0,)]
    used = rows(db, "select crop_id from variety v join planting using(variety_id) limit 1")[0][0]
    with pytest.raises(DBGardenError, match="séries"):
        s.ref_delete("crop", used)
    tt = rows(db, "select task_type_id from task limit 1")[0][0]
    with pytest.raises(DBGardenError, match="tâches"):
        s.ref_delete("task_type", tt)


def test_validation_and_unique(db):
    s = Store(db)
    with pytest.raises(DBGardenError, match="obligatoire"):
        s.ref_save("seed_company", {"seed_company": "  "})
    s.ref_save("seed_company", {"seed_company": "Graines Test"})
    with pytest.raises(DBGardenError, match="existe déjà"):
        s.ref_save("seed_company", {"seed_company": "Graines Test"})
    with pytest.raises(DBGardenError):
        s.ref_save("family", {"family": "X", "interval": -1, "color": "#000000"})
    with pytest.raises(DBGardenError, match="parent"):
        s.ref_save("crop", {"crop": "Orpheline", "color": "#000000"})


def test_plan_reading(db):
    s = Store(db)
    assert s.default_plan_year() == 2022
    assert len(s.list_plan(2022)) == 34
    assert len(s.list_plan(2020)) == 2
    planting = s.get_planting(1)
    assert planting["planting_type"] == 2
    assert planting["sowing_task_id"] == 29
    assert planting["planting_task_id"] == 1
    assert s.get_planting(99999) is None


def test_plan_creation_types(db):
    s = Store(db)
    base = {
        "crop_id": 29,
        "variety_id": 34,
        "unit_id": 1,
        "in_greenhouse": False,
        "dtm": 60,
        "harvest_window": 30,
        "length": 4,
        "rows": 1,
        "spacing_plants": 80,
        "spacing_rows": 50,
        "estimated_gh_loss": 0,
        "seeds_per_hole": 2,
        "yield_per_bed_meter": 1,
        "average_price": 2,
        "locations": [],
        "keyword_ids": [],
    }
    for ptype, dtt, task_count in ((1, 0, 1), (2, 40, 2), (3, 0, 1)):
        values = {**base, "planting_type": ptype, "dtt": dtt,
                  "planting_date": "2022-06-01"}
        pid = s.save_planting(values)
        planting = s.get_planting(pid)
        assert planting["planting_type"] == ptype
        count = rows(db, """
            SELECT COUNT(*) FROM planting_task pt JOIN task t USING(task_id)
            WHERE pt.planting_id=?""", pid)[0][0]
        assert count == task_count
    c = sqlite3.connect(db)
    assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert c.execute("PRAGMA foreign_key_check").fetchall() == []
    c.close()


# ---------------------------------------------------------------- plan : écriture
def run(path, sql, *a):
    """Écriture de test (le helper `rows` ne valide pas la transaction)."""
    c = sqlite3.connect(path)
    try:
        cur = c.execute(sql, a)
        c.commit()
        return cur.lastrowid
    finally:
        c.close()


def _plan_values(**kw):
    base = {"crop_id": 29, "variety_id": 34, "unit_id": 1, "planting_type": 2, "dtt": 40,
            "dtm": 60, "harvest_window": 30, "length": 4, "rows": 1, "spacing_plants": 80,
            "planting_date": "2022-06-01", "locations": [], "keyword_ids": []}
    return {**base, **kw}


def _assert_db_ok(db):
    c = sqlite3.connect(db)
    try:
        assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert c.execute("PRAGMA foreign_key_check").fetchall() == []
    finally:
        c.close()


def test_plan_edit_moves_dates_and_keeps_finished(db):
    s = Store(db)
    pid = s.save_planting(_plan_values())
    run(db, "UPDATE planting SET finished=1 WHERE planting_id=?", pid)
    s.save_planting({k: v for k, v in _plan_values(planting_date="2022-07-01", dtt=30).items()},
                    planting_id=pid)
    p = s.get_planting(pid)
    assert (p["sowing_date"], p["planting_date"]) == ("2022-06-01", "2022-07-01")
    assert p["finished"] == 1                       # non fourni : conservé
    link = rows(db, "SELECT link_days FROM task WHERE task_id=?", p["planting_task_id"])[0][0]
    assert link == 30
    _assert_db_ok(db)


def test_plan_edit_moves_completed_planting_date(db):
    s = Store(db)
    pid = s.save_planting(_plan_values())
    planting_task_id = s.get_planting(pid)["planting_task_id"]
    run(db, "UPDATE task SET completed_date='2022-06-02' WHERE task_id=?",
        planting_task_id)

    s.save_planting(_plan_values(planting_date="2022-07-01"), planting_id=pid)

    planting = s.get_planting(pid)
    assert planting["planting_date"] == "2022-07-01"
    assert rows(db, "SELECT assigned_date, completed_date FROM task WHERE task_id=?",
                planting_task_id) == [("2022-07-01", "2022-07-01")]


def test_plan_type_change_and_refusal_when_task_done(db):
    s = Store(db)
    pid = s.save_planting(_plan_values())
    s.save_planting(_plan_values(planting_type=1, dtt=0), planting_id=pid)
    p = s.get_planting(pid)
    assert p["planting_type"] == 1 and p["sowing_task_id"] is None
    assert rows(db, "SELECT COUNT(*) FROM planting_task WHERE planting_id=?", pid)[0][0] == 1
    run(db, "UPDATE task SET completed_date='2022-06-02' WHERE task_id=?", p["planting_task_id"])
    with pytest.raises(DBGardenError, match="réalisée"):
        s.save_planting(_plan_values(planting_type=3, dtt=0), planting_id=pid)
    _assert_db_ok(db)


def test_plan_delete_removes_harvests_and_exclusive_tasks_only(db):
    s = Store(db)
    pid = s.save_planting(_plan_values())
    other = s.save_planting(_plan_values(planting_type=3, dtt=0))
    tid = run(db, "INSERT INTO task (assigned_date, task_type_id) VALUES ('2022-06-05', 14)")
    run(db, "INSERT INTO planting_task VALUES (?,?)", pid, tid)
    run(db, "INSERT INTO planting_task VALUES (?,?)", other, tid)
    run(db, "INSERT INTO harvest (date, time, quantity, planting_id) VALUES ('2022-09-01','00:10',1,?)", pid)
    s.delete_planting(pid)
    assert s.get_planting(pid) is None
    assert rows(db, "SELECT COUNT(*) FROM harvest WHERE planting_id=?", pid)[0][0] == 0
    assert rows(db, "SELECT COUNT(*) FROM task WHERE task_id=?", tid)[0][0] == 1   # tâche partagée gardée
    _assert_db_ok(db)


def test_plan_duplicate_and_notes(db):
    s = Store(db)
    pid = s.save_planting(_plan_values(locations=[{"location_id": 20, "length": 4}], keyword_ids=[]))
    s.add_planting_note(pid, "À surveiller")
    run(db, "INSERT INTO harvest (date, time, quantity, planting_id) VALUES ('2022-09-01','00:10',1,?)", pid)
    new = s.duplicate_planting(pid, 365)
    d = s.get_planting(new)
    assert d["planting_date"] == "2023-06-01" and d["notes"] == []
    assert [e["location_id"] for e in d["emplacements"]] == [20]
    assert rows(db, "SELECT COUNT(*) FROM harvest WHERE planting_id=?", new)[0][0] == 0
    assert [n["content"] for n in s.get_planting(pid)["notes"]] == ["À surveiller"]
    with pytest.raises(DBGardenError):
        s.add_planting_note(pid, "  ")
    _assert_db_ok(db)


def test_plan_write_refused_when_read_only(db):
    s = Store(db, read_only=True)
    with pytest.raises(DBGardenError):
        s.save_planting(_plan_values())
    with pytest.raises(DBGardenError):
        s.delete_planting(1)


def test_location_read_methods_and_season_filters(db):
    s = Store(db)
    tree = s.location_tree()
    assert len(tree) == 24
    assert round(sum(row["area"] or 0 for row in tree if row["is_leaf"]), 1) == 89.8
    assert s.get_location(28)["usage"]["series"] == 2
    assert s.get_location(99999) is None
    centre = next(row for row in s.list_locations() if row["location_id"] == 20)
    assert centre["path"] == "Parcelle Centre › T1R1"
    assert centre["depth"] == 1 and centre["is_leaf"]
    spring = [row for row in s.location_occupations(2022, 0)
              if row["location_id"] == 28]
    assert [row["crop"] for row in spring] == ["Laitue"]
    summer = [row for row in s.location_occupations(2022, 2)
              if row["location_id"] == 28]
    assert [row["crop"] for row in summer] == ["Aubergine"]
    assert len(s.location_history(28)) == 2
    not_placed = s.plantings_to_place(2022)
    assert all(row["planting_id"] != 1 for row in not_placed)
    assert all(row["to_place"] > 0 or row["no_length"] for row in not_placed)
    assert any(row["crop"] == "Tomate" for row in s.plantings_to_place(2022, search="tomate"))


def test_location_crud_is_transactional_and_preserves_unedited_fields(db):
    s = Store(db)
    ids = s.create_locations([None], "J", 3, 8, 4)
    assert [rows(db, "SELECT name FROM location WHERE location_id=?", lid)[0][0]
            for lid in ids] == ["J", "K", "L"]
    before = rows(db, "SELECT COUNT(*) FROM location")[0][0]
    with pytest.raises(DBGardenError, match="existe déjà"):
        s.create_locations([None], "J", 1, 4, 0.8)
    assert rows(db, "SELECT COUNT(*) FROM location")[0][0] == before
    s.save_location({"name": "T1R1 modifiée"}, 20)
    bed = next(r for r in s.location_rows() if r["location_id"] == 20)
    assert (bed["name"], bed["bed_length"], bed["bed_width"]) == ("T1R1 modifiée", 4, 0.8)
    duplicated = s.duplicate_location(13)
    assert rows(db, "SELECT name FROM location WHERE location_id=?", duplicated)[0][0] == \
        "Parcelle Centre (copie)"
    assert rows(db, "SELECT COUNT(*) FROM location WHERE parent_id=?", duplicated)[0][0] == 4
    duplicate_again = s.duplicate_location(13)
    assert rows(db, "SELECT name FROM location WHERE location_id=?", duplicate_again)[0][0] == \
        "Parcelle Centre (copie 2)"
    new_children = s.create_locations([13, 49], "1", 2, 4, 0.8)
    assert len(new_children) == 4
    s.move_location(20, 49)
    with pytest.raises(DBGardenError, match="sous lui-même"):
        s.move_location(49, 20)
    _assert_db_ok(db)


def test_location_assignment_removal_and_read_only(db):
    s = Store(db)
    pid = s.save_planting(_plan_values(length=6, planting_date="2022-06-01"))
    placement = s.assign_planting(pid, 49)
    assert placement == [{"location_id": 50, "length": 4}, {"location_id": 51, "length": 2}]
    assert [entry["length"] for entry in s.get_planting(pid)["emplacements"]] == [4.0, 2.0]
    s.save_planting(_plan_values(length=6, planting_date="2022-06-01",
                                 locations=[{"location_id": 50, "length": 4},
                                            {"location_id": 51, "length": 2}]),
                    planting_id=pid)
    assert [entry["length"] for entry in s.get_planting(pid)["emplacements"]] == [4.0, 2.0]
    s.unassign_planting(pid, 50)
    assert [entry["location_id"] for entry in s.get_planting(pid)["emplacements"]] == [51]
    s.unassign_planting(pid)
    assert s.get_planting(pid)["emplacements"] == []
    readonly = Store(db, read_only=True)
    with pytest.raises(DBGardenError):
        readonly.create_locations([None], "X", 1, 4, 1)
    _assert_db_ok(db)


def test_location_delete_keeps_plantings_and_harvests(db):
    s = Store(db)
    impact = s.location_delete_impact(13)
    assert impact["locations"] == 5 and impact["plantings"] == 5
    before_harvests = rows(db, "SELECT COUNT(*) FROM harvest")[0][0]
    s.delete_location(13)
    assert 13 not in {r["location_id"] for r in s.location_rows()}
    assert 13 in {r["location_id"] for r in s.location_rows(2022)}     # le passé est conservé
    assert rows(db, "SELECT COUNT(*) FROM planting WHERE planting_id IN (1,17)")[0][0] == 2
    assert rows(db, "SELECT COUNT(*) FROM planting_location WHERE location_id IN (13,20,26,27,28)")[0][0] > 0
    assert rows(db, "SELECT COUNT(*) FROM harvest")[0][0] == before_harvests
    _assert_db_ok(db)


def test_location_alerts_cover_capacity_and_rotation(db):
    s = Store(db)
    values = _plan_values(crop_id=29, variety_id=34, planting_date="2024-05-01",
                          length=3, locations=[])
    preview = s.alerts_for_planting({
        "location_ids": [28], "planting_date": "2024-05-01",
        "end_harvest_date": "2024-08-01", "length": 3, "family_id": 8,
    })
    assert any("Solanacées" in item and "2022" in item for item in preview)
    first = s.save_planting({**values, "locations": [{"location_id": 28, "length": 3}]})
    second_preview = s.alerts_for_planting({
        "location_ids": [28], "planting_date": "2024-06-01",
        "end_harvest_date": "2024-09-01", "length": 3, "family_id": 8,
    })
    assert any("6 m prévus pour 4 m" in item for item in second_preview)
    second = s.save_planting({
        **_plan_values(crop_id=29, variety_id=34, planting_date="2024-06-01",
                       length=3, locations=[{"location_id": 28, "length": 3}])
    })
    alerts = s.location_alerts(2024)
    assert len(alerts["capacity"]) == 1
    assert {first, second}.issubset(set(alerts["capacity"][0]["planting_ids"]))
    assert any(item["planting_id"] == first for item in alerts["rotation"])
    assert s.location_alerts(2024, 0)["capacity"] == []
    _assert_db_ok(db)


# ---------------------------------------------------------------- prix de vente d'une variété
def _kg_series(s, year, price, variety_id=34, crop_id=29):
    return s.save_planting(_plan_values(planting_type=3, dtt=0, unit_id=1, average_price=price,
                                        planting_date=f"{year}-06-01", variety_id=variety_id,
                                        crop_id=crop_id))


def _prices(db, variety):
    return rows(db, "SELECT p.average_price FROM planting p JOIN variety v USING(variety_id) "
                    "WHERE v.variety=? ORDER BY p.planting_id", variety)


def test_price_constants_match_dbgarden_db():
    from monbeaujardin.core import dbgarden_db
    assert {u for u, (_, base) in dbgarden_db.UNIT_TO_BASE.items() if base == "kg"} == set(store.MASS_UNITS)
    assert store.price_multiplier("g", "planting") == 1000 and store.price_multiplier("g", "base") == 1
    assert store.price_multiplier("kg", "planting") == 1 and store.price_multiplier(None) == 1


@pytest.mark.parametrize("basis", ["base", "planting"])
def test_variety_price_plantings_agree_with_the_analysis(db, basis):
    from monbeaujardin.core import dbgarden_db
    s = Store(db)
    shown = dbgarden_db.load_dbgarden_prices(db, basis).set_index("variete")["prix_dbgarden"]
    for crop, variety in (("Carotte", "Géantes de Tilques"), ("Tomate", "Tomate cerise GH")):
        (p,) = s.variety_price_plantings(crop, variety, basis)
        assert p["price_kg"] == pytest.approx(shown[variety])
    assert s.variety_price_plantings("Carotte", "Géantes de Tilques")[0]["unit"] == "g"
    assert s.variety_price_plantings("Chou pommé", "pommé vert") == []          # vendu à la pièce


def test_set_variety_price_converts_to_the_series_unit(db):
    s = Store(db)
    assert s.set_variety_price("Carotte", "Géantes de Tilques", 2.6) == 1       # base : déjà au kg
    assert _prices(db, "Géantes de Tilques") == [(2.6,)]
    s.set_variety_price("Carotte", "Géantes de Tilques", 2.6, basis="planting")  # g : 2,6 €/kg = 0,0026 €/g
    assert _prices(db, "Géantes de Tilques") == [(0.0026,)]
    assert s.variety_price_plantings("Carotte", "Géantes de Tilques", "planting")[0]["price_kg"] == 2.6
    s.set_variety_price("Tomate", "Tomate cerise GH", 9.5, basis="planting")     # kg : inchangé
    assert _prices(db, "Tomate cerise GH") == [(9.5,)]
    _assert_db_ok(db)


def test_set_variety_price_by_year(db):
    s = Store(db)
    _kg_series(s, 2023, 4)
    _kg_series(s, 2024, 4)
    before = _prices(db, "Black beauty")
    assert len(before) == 3                                                       # 2022 + 2023 + 2024
    assert s.set_variety_price("Aubergine", "Black beauty", 5, year=2024) == 1
    got = _prices(db, "Black beauty")
    assert got[:2] == before[:2] and got[2] == (5.0,)                             # seule 2024 change
    infos = s.variety_price_plantings("Aubergine", "Black beauty")
    assert [p["year"] for p in infos] == [2022, 2023, 2024]
    assert s.set_variety_price("Aubergine", "Black beauty", 6) == 3
    assert {r[0] for r in _prices(db, "Black beauty")} == {6.0}
    with pytest.raises(DBGardenError, match="2030"):
        s.set_variety_price("Aubergine", "Black beauty", 6, year=2030)
    _assert_db_ok(db)


def test_set_variety_price_fills_series_without_price(db):
    s = Store(db)
    pid = _kg_series(s, 2025, 0)
    assert s.variety_price_plantings("Aubergine", "Black beauty")[-1]["price_kg"] is None
    s.set_variety_price("Aubergine", "Black beauty", 3, year=2025)
    assert rows(db, "SELECT average_price FROM planting WHERE planting_id=?", pid) == [(3.0,)]


@pytest.mark.parametrize("bad", [0, -1, "abc", None, float("inf")])
def test_set_variety_price_validation(db, bad):
    before = _prices(db, "Géantes de Tilques")
    with pytest.raises(DBGardenError):
        Store(db).set_variety_price("Carotte", "Géantes de Tilques", bad)
    assert _prices(db, "Géantes de Tilques") == before


def test_set_variety_price_errors(db):
    s = Store(db)
    with pytest.raises(DBGardenError, match="Aucune série"):
        s.set_variety_price("Chou pommé", "pommé vert", 3)                        # à la pièce : refusé
    with pytest.raises(DBGardenError, match="Base de prix"):
        s.set_variety_price("Carotte", "Géantes de Tilques", 3, basis="x")
    with pytest.raises(DBGardenError):
        Store(db, read_only=True).set_variety_price("Carotte", "Géantes de Tilques", 3)
    assert _prices(db, "pommé vert") == [(2.0,)]


# ---------------------------------------------------------------- valeurs de vente préremplies
def _sale_series(s, year, price, yld, variety_id=34, crop_id=29, unit_id=1):
    return s.save_planting(_plan_values(planting_type=3, dtt=0, unit_id=unit_id, average_price=price,
                                        yield_per_bed_meter=yld, planting_date=f"{year}-06-01",
                                        variety_id=variety_id, crop_id=crop_id))


def test_last_sale_defaults_on_sample_data(db):
    s = Store(db)
    d = s.last_sale_defaults(34, 29)                                # Black beauty : une série de 2022
    assert (d["unit_id"], d["average_price"], d["yield_per_bed_meter"]) == (1, 2.0, 1.0)
    assert d["price_source"] == d["yield_source"] == {"variety": "Black beauty", "year": 2022,
                                                      "same_variety": True}


def test_last_sale_defaults_prefers_complete_then_recent(db):
    s = Store(db)
    _sale_series(s, 2023, 4, 5)
    _sale_series(s, 2024, 0, 0)                                     # ni prix ni rendement : ignorée
    _sale_series(s, 2025, 6, 0)                                     # incomplète : passe après les complètes
    d = s.last_sale_defaults(34, 29)
    assert (d["average_price"], d["yield_per_bed_meter"]) == (4.0, 5.0) and d["price_source"]["year"] == 2023
    _sale_series(s, 2026, 7, 6)                                     # complète et plus récente
    d = s.last_sale_defaults(34, 29)
    assert (d["average_price"], d["yield_per_bed_meter"]) == (7.0, 6.0) and d["price_source"]["year"] == 2026


def test_last_sale_defaults_never_mixes_units(db):
    d = Store(db).last_sale_defaults(86, 4)         # Géantes de Tilques : prix 3 €/g, pas de rendement
    assert d["unit_id"] == 4 and d["average_price"] == 3.0 and d["yield_per_bed_meter"] == 0.0
    assert d["yield_source"] is None                # les autres carottes sont en kg : pas de recopie
    assert d["price_source"]["variety"] == "Géantes de Tilques"


def test_last_sale_defaults_fall_back_to_the_crop(db):
    d = Store(db).last_sale_defaults(999999, 29)    # variété sans série : on prend l'espèce
    assert d["average_price"] == 2.0 and d["price_source"]["same_variety"] is False
    assert d["price_source"]["variety"] == "Black beauty"
    d = Store(db).last_sale_defaults(None, 29)
    assert d["average_price"] == 2.0


def test_last_sale_defaults_completes_a_missing_value_from_the_same_unit(db):
    s = Store(db)
    _sale_series(s, 2025, 8, 0, variety_id=34)       # kg, prix connu, rendement absent
    d = s.last_sale_defaults(34, 29)                 # la série de 2022 (complète, kg) reste la base
    assert (d["average_price"], d["yield_per_bed_meter"]) == (2.0, 1.0)
    run(db, "UPDATE planting SET yield_per_bed_meter = 0 WHERE variety_id = 34 AND planting_id = 1")
    d = s.last_sale_defaults(34, 29)                 # plus aucune série complète : base = 2025
    assert d["average_price"] == 8.0 and d["yield_per_bed_meter"] == 0.0 and d["yield_source"] is None


def test_last_sale_defaults_nothing_known(db):
    s = Store(db)
    assert s.last_sale_defaults(999999, 5) is None   # Céleri : aucune série
    assert s.last_sale_defaults(None, None) is None
    assert Store(db, read_only=True).last_sale_defaults(34, 29) is not None   # lecture seule : sans effet


# ---------------------------------------------------------------- calendrier et implantation préremplis
def _culture_series(s, year, *, ptype=2, dtt=40, dtm=70, window=50, spacing=60, rows_=1, gh=False,
                    variety_id=34, crop_id=29, length=4, seeds=1, loss=0, spacing_rows=0):
    return s.save_planting(_plan_values(
        planting_type=ptype, dtt=dtt if ptype == 2 else 0, dtm=dtm, harvest_window=window,
        spacing_plants=spacing, rows=rows_, in_greenhouse=gh, variety_id=variety_id, crop_id=crop_id,
        planting_date=f"{year}-06-01", length=length, seeds_per_hole=seeds, estimated_gh_loss=loss,
        spacing_rows=spacing_rows, unit_id=1, average_price=1))


def test_last_culture_defaults_on_sample_data(db):
    s = Store(db)
    d = s.last_culture_defaults(34, 29)                  # Black beauty : Mes plants de 2022
    assert (d["planting_type"], d["in_greenhouse"], d["dtt"], d["dtm"], d["harvest_window"]) == (2, False, 75, 78, 60)
    assert (d["rows"], d["spacing_plants"], d["spacing_rows"], d["seeds_per_hole"]) == (1, 80, 0, 3)
    assert d["source"] == {"variety": "Black beauty", "year": 2022, "same_variety": True} and d["completed"] == {}
    r = s.last_culture_defaults(58, 4)                   # Rothild : semis direct, 0 graine par trou en base
    assert (r["planting_type"], r["dtt"], r["dtm"], r["harvest_window"], r["rows"], r["spacing_plants"]) == (1, 0, 89, 31, 2, 5)
    assert r["seeds_per_hole"] == 1                      # le champ exige au moins 1 : 0 devient 1


def test_last_culture_defaults_prefers_complete_then_recent(db):
    s = Store(db)
    _culture_series(s, 2023, dtm=70, window=50, spacing=60)
    _culture_series(s, 2024, dtm=90, window=0, spacing=1, length=0)         # incomplète (pas de fenêtre)
    d = s.last_culture_defaults(34, 29)
    assert (d["dtm"], d["source"]["year"]) == (70, 2023)                    # la complète la plus récente
    _culture_series(s, 2025, dtm=65, window=45, spacing=55)
    assert s.last_culture_defaults(34, 29)["dtm"] == 65


def test_last_culture_defaults_filters_on_type_and_greenhouse(db):
    s = Store(db)
    _culture_series(s, 2023, ptype=1, dtm=100, window=20, spacing=30)
    assert s.last_culture_defaults(34, 29, planting_type=1)["dtm"] == 100
    assert s.last_culture_defaults(34, 29, planting_type=2)["dtm"] == 78      # la série de 2022
    assert s.last_culture_defaults(34, 29, planting_type=3) is None
    assert s.last_culture_defaults(34, 29, in_greenhouse=True) is None
    _culture_series(s, 2024, ptype=2, dtm=60, window=40, spacing=50, gh=True)
    d = s.last_culture_defaults(34, 29, planting_type=2, in_greenhouse=True)
    assert d["dtm"] == 60 and d["in_greenhouse"] is True
    assert s.last_culture_defaults(34, 29, planting_type=2, in_greenhouse=False)["dtm"] == 78


def test_last_culture_defaults_completes_only_from_the_same_type(db):
    s = Store(db)
    run(db, "UPDATE planting SET dtm = 0, harvest_window = 60, spacing_plants = 0 WHERE planting_id = 1")
    _culture_series(s, 2025, dtm=85, window=0, spacing=1, length=0)        # base (la plus récente, incomplète)
    run(db, "UPDATE planting SET spacing_plants = 0 WHERE variety_id = 34 AND planting_id != 1")
    _culture_series(s, 2026, ptype=1, dtm=0, window=99, spacing=1, length=0)   # autre type : jamais prêtée
    d = s.last_culture_defaults(34, 29, planting_type=2)
    assert d["dtm"] == 85 and d["source"]["year"] == 2025
    assert d["harvest_window"] == 60 and d["completed"] == {
        "harvest_window": {"variety": "Black beauty", "year": 2022, "same_variety": True}}
    assert d["spacing_plants"] == 0                                           # aucun donneur : reste vide
    assert s.last_culture_defaults(34, 29, planting_type=1)["harvest_window"] == 99


def test_last_culture_defaults_fall_back_to_the_crop_or_nothing(db):
    s = Store(db)
    d = s.last_culture_defaults(999999, 29)
    assert d["dtm"] == 78 and d["source"]["same_variety"] is False
    assert s.last_culture_defaults(999999, 5) is None and s.last_culture_defaults(None, None) is None
    assert Store(db, read_only=True).last_culture_defaults(34, 29) is not None


# ---------------------------------------------------------------- repiquage optionnel (tâche type 27)
def _repot_tasks(db, pid):
    return rows(db, """SELECT t.task_id, t.assigned_date, t.completed_date, t.link_days
                       FROM planting_task pt JOIN task t USING (task_id)
                       WHERE pt.planting_id=? AND t.task_type_id=27""", pid)


def test_repotting_is_optional_and_stored_as_a_task(db):
    s = Store(db)
    pid = s.save_planting(_plan_values())
    assert s.get_planting(pid)["repot_days"] == 0 and _repot_tasks(db, pid) == []
    assert s.list_plan(2022)[0]["repot_date"] is None

    s.save_planting(_plan_values(repot_days=15), planting_id=pid)       # ajout
    p = s.get_planting(pid)
    assert (p["sowing_date"], p["repot_days"], p["repot_date"]) == ("2022-04-22", 15, "2022-05-07")
    assert [(t[1], t[3]) for t in _repot_tasks(db, pid)] == [("2022-05-07", 15)]
    assert [r["repot_date"] for r in s.list_plan(2022) if r["planting_id"] == pid] == ["2022-05-07"]

    s.save_planting(_plan_values(repot_days=25), planting_id=pid)       # modification, sans doublon
    assert s.get_planting(pid)["repot_date"] == "2022-05-17"
    assert len(_repot_tasks(db, pid)) == 1

    s.save_planting(_plan_values(repot_days=0), planting_id=pid)        # retrait
    assert s.get_planting(pid)["repot_days"] == 0 and _repot_tasks(db, pid) == []
    _assert_db_ok(db)


def test_repotting_follows_series_shift_and_duplicate(db):
    s = Store(db)
    pid = s.save_planting(_plan_values(repot_days=15))
    s.shift_planting(pid, 7)
    p = s.get_planting(pid)
    assert (p["sowing_date"], p["repot_days"], p["repot_date"]) == ("2022-04-29", 15, "2022-05-14")

    s.save_planting(_plan_values(planting_date="2022-07-01", repot_days=15), planting_id=pid)
    assert s.get_planting(pid)["repot_date"] == "2022-06-06"            # semis 22/05 + 15 j

    new = s.duplicate_planting(pid, 365)
    d = s.get_planting(new)
    assert d["repot_days"] == 15 and d["repot_date"] == "2023-06-06"
    assert len(_repot_tasks(db, pid)) == 1 and len(_repot_tasks(db, new)) == 1
    _assert_db_ok(db)


def test_repotting_already_done_keeps_its_real_date(db):
    s = Store(db)
    pid = s.save_planting(_plan_values(repot_days=15))
    tid = _repot_tasks(db, pid)[0][0]
    run(db, "UPDATE task SET completed_date='2022-05-09' WHERE task_id=?", tid)
    s.save_planting(_plan_values(planting_date="2022-07-01", repot_days=15), planting_id=pid)
    assert rows(db, "SELECT assigned_date, completed_date FROM task WHERE task_id=?", tid) == [
        ("2022-05-07", "2022-05-09")]
    assert s.get_planting(pid)["repot_date"] == "2022-05-09"            # la date réelle est affichée


def test_repotting_only_for_transplanted_series(db):
    s = Store(db)
    pid = s.save_planting(_plan_values(repot_days=15))
    s.save_planting(_plan_values(planting_type=3, dtt=0, repot_days=15), planting_id=pid)
    assert s.get_planting(pid)["repot_days"] == 0 and _repot_tasks(db, pid) == []
    direct = s.save_planting(_plan_values(planting_type=1, dtt=0, repot_days=10))
    assert _repot_tasks(db, direct) == []
    s.save_planting(_plan_values(repot_days=10), planting_id=direct)    # redevient Mes plants
    assert s.get_planting(direct)["repot_days"] == 10
    s.save_planting(_plan_values(planting_type=1, dtt=0), planting_id=direct)
    assert _repot_tasks(db, direct) == []
    _assert_db_ok(db)


def test_repotting_must_precede_planting(db):
    s = Store(db)
    pid = s.save_planting(_plan_values())
    with pytest.raises(DBGardenError, match="repiquage"):
        s.save_planting(_plan_values(repot_days=41), planting_id=pid)
    assert _repot_tasks(db, pid) == []


def test_deleting_a_series_removes_its_repotting_task(db):
    s = Store(db)
    pid = s.save_planting(_plan_values(repot_days=15))
    tid = _repot_tasks(db, pid)[0][0]
    s.delete_planting(pid)
    assert rows(db, "SELECT COUNT(*) FROM task WHERE task_id=?", tid)[0][0] == 0
    _assert_db_ok(db)


# ---------------------------------------------------------------- type de tâche « Plantation » -> « Planter »
def _type_names(db):
    return dict(rows(db, "SELECT task_type_id, type FROM task_type"))


def _legacy_task_types(db):
    """Ancien état : type n°3 « Plantation » et doublon « Planter » (n°22) saisi à la main."""
    run(db, "UPDATE task_type SET type='Plantation' WHERE task_type_id=3")
    if 22 not in _type_names(db):
        run(db, "INSERT INTO task_type (task_type_id, type) VALUES (22, 'Planter')")


def test_plantation_task_type_becomes_planter_and_duplicate_is_merged(db):
    _legacy_task_types(db)
    assert _type_names(db)[3] == "Plantation" and _type_names(db)[22] == "Planter"
    before = rows(db, "SELECT COUNT(*) FROM task WHERE task_type_id=3")[0][0]
    manual = run(db, "INSERT INTO task (assigned_date, task_type_id) VALUES ('2022-05-05', 22)")
    s = Store(db)
    messages = s.apply_data_fixes()
    assert messages and "Planter" in messages[-1]
    names = _type_names(db)
    assert names[3] == "Planter" and 22 not in names
    assert "Plantation" not in names.values() and list(names.values()).count("Planter") == 1
    assert rows(db, "SELECT task_type_id FROM task WHERE task_id=?", manual) == [(3,)]
    assert rows(db, "SELECT COUNT(*) FROM task WHERE task_type_id=3")[0][0] == before + 1
    assert s.apply_data_fixes() == []                       # idempotent
    _assert_db_ok(db)


def test_plantation_task_type_is_renamed_without_duplicate(db):
    _legacy_task_types(db)
    run(db, "DELETE FROM task_type WHERE task_type_id=22")
    assert Store(db).apply_data_fixes() == ["type de tâche « Plantation » renommé « Planter »"]
    assert _type_names(db)[3] == "Planter"
    _assert_db_ok(db)


def test_plantation_fix_refuses_to_merge_planter_tasks_linked_to_series(db):
    _legacy_task_types(db)
    pid = Store(db).save_planting(_plan_values())
    tid = run(db, "INSERT INTO task (assigned_date, task_type_id) VALUES ('2022-05-05', 22)")
    run(db, "INSERT INTO planting_task (planting_id, task_id) VALUES (?,?)", pid, tid)
    messages = Store(db).apply_data_fixes()
    assert len(messages) == 1 and "non renommé" in messages[0]
    assert _type_names(db)[3] == "Plantation" and _type_names(db)[22] == "Planter"
    assert rows(db, "SELECT task_type_id FROM task WHERE task_id=?", tid) == [(22,)]


def test_plantation_fix_is_skipped_when_read_only(db):
    _legacy_task_types(db)
    assert Store(db, read_only=True).apply_data_fixes() == []
    assert _type_names(db)[3] == "Plantation"


def test_current_databases_already_use_planter(db):
    names = list(_type_names(db).values())
    assert "Plantation" not in names and names.count("Planter") == 1
    assert Store(db).apply_data_fixes() == []



def test_used_refs_and_series_of_a_crop(db):
    from monbeaujardin.core.store import Store
    store = Store(db)
    used = store.used_refs()
    crops, families, varieties = (store.ref_options(n) for n in ("crop", "family", "variety"))
    assert used["crop"] < set(crops) and used["variety"] < set(varieties) and used["family"] <= set(families)
    assert "Brocoli" not in {crops[i] for i in used["crop"]} and "Tomate" in {crops[i] for i in used["crop"]}
    tomate = next(i for i, name in crops.items() if name == "Tomate")
    series = store.list_crop_series(tomate)
    assert len(series) == 3 and all(s["sowing_date"] and s["planting_date"] for s in series)
    assert [s["planting_date"] for s in series] == sorted(s["planting_date"] for s in series)
    brocoli = next(i for i, name in crops.items() if name == "Brocoli")
    assert store.list_crop_series(brocoli) == []


def test_bed_capacity_alert_uses_the_application_date_format(db):
    """4 m voulus sur une planche de 4 m dont 1 m est déjà pris : 3 m libres, 5 m prévus (4 + 1 déjà là)."""
    from monbeaujardin.core.store import Store
    store = Store(db)
    store.location_tree = lambda *a, **k: [
        {"location_id": 1, "parent_id": None, "name": "T2", "bed_length": None},
        {"location_id": 2, "parent_id": 1, "name": "T2R3", "bed_length": 4}]
    store.location_occupations = lambda *a, **k: [
        {"planting_id": 10, "location_id": 2, "start": "2026-03-15", "end": "2026-09-30", "length": 1},   # encore là
        {"planting_id": 11, "location_id": 2, "start": "2026-03-01", "end": "2026-06-30", "length": 2}]   # déjà finie
    values = {"location_ids": [2], "planting_date": "2026-09-02", "end_harvest_date": "2026-12-01",
              "length": 4, "family_id": None}
    assert store.alerts_for_planting(values) == ["« T2R3 : 5 m prévus pour 4 m de planche autour du 02-09-2026. »"]
    assert store.alerts_for_planting({**values, "length": 3}) == []                 # 3 m tiennent dans les 3 m libres
    assert store.alerts_for_planting({**values, "planting_date": "2026-10-15"}) == []   # plantée après la fin de l'autre
    assert store.alerts_for_planting(values, planting_id=10) == []                 # en modifiant la série 10, elle ne se compte pas
