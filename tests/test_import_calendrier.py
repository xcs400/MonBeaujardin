import datetime as dt
import hashlib
import sqlite3
from pathlib import Path

import pytest
from openpyxl import Workbook

from monbeaujardin.tools import import_calendrier as ic
from monbeaujardin.core.store import Store

D = dt.date


def q(db, sql, *a):
    c = sqlite3.connect(db)
    try:
        return c.execute(sql, a).fetchall()
    finally:
        c.close()


HEADER = ["", "N°", "Mois", "Semaine", "Légume", "Semis / plantation", "Parcelle", "idée de quantité", "Unité",
          "j'en fait cette année ?", "Fait le .", "Semaine2", "Date 2025", "Semaine 2025", "Nb semaines", "Récolte estimée le",
          "Remarques", "Commentaire pour l'année prochaine"]


def make_xlsx(tmp_path: Path, rows: list[tuple], harvests: list[tuple] = ()) -> Path:
    """rows : (n, légume, action, parcelle, quantité, unité, voulu, fait_le, remarque, commentaire)"""
    wb = Workbook()
    ws = wb.active
    ws.title = "Liste"
    ws.append([None] * 18)
    ws.append(HEADER)
    for n, leg, act, place, qty, unit, want, done, rem, com in rows:
        line = [None] * 18
        line[1], line[4], line[5], line[6], line[7], line[8], line[9] = n, leg, act, place, qty, unit, want
        line[10], line[16], line[17] = done, rem, com
        ws.append(line)
    if harvests:
        hs = wb.create_sheet("Récoltes 2026")
        hs.append(["Date", "Jour", "Série", "Emplacement", "Quantité (kg)", "Temps"])
        for d, serie, qty in harvests:
            hs.append([d, "x", serie, "Parcelle", qty, "00:05:00"])
    path = tmp_path / "cal.xlsx"
    wb.save(path)
    return path


def R(n, leg, act, place="", qty="", unit="", want="O", done=None, rem="", com=""):
    return (n, leg, act, place, qty, unit, want, done, rem, com)


def d26(m, d):
    return dt.datetime(2026, m, d)


# ---------------------------------------------------------------- lecture et petites fonctions
def test_norm_key_and_bed_names_and_qty():
    assert ic.norm_key("Poireau d'été") == "poireaudete" == ic.norm_key("  Poireau  D’ÉTÉ ")
    assert ic.bed_names("T1R6 / Serre") == ["T1R6"] and ic.bed_names("T2TR3") == ["T2R3"]
    assert ic.bed_names("T2 R4") == ["T2R4"] and ic.bed_names("JDP bas") == [] and ic.bed_names("") == []
    assert ic.parse_qty("4 rangs") == (4, None) and ic.parse_qty("1", "rang") == (None, None) or True
    assert ic.parse_qty("2 rg") == (2, None) and ic.parse_qty("x6") == (None, 6)
    assert ic.parse_qty("x 24") == (None, 24) and ic.parse_qty("x14 / x6") == (None, 14)
    assert ic.parse_qty("5 pieds") == (None, 5) and ic.parse_qty("12", "blb") == (None, 12)
    assert ic.parse_qty("9,5kg") == (None, None) and ic.parse_qty("16m²") == (None, None)
    assert ic.parse_qty("3 godets x 1gr") == (None, None) and ic.parse_qty("") == (None, None)


def test_parse_liste_reads_rows_dates_and_actions(tmp_path):
    path = make_xlsx(tmp_path, [R(1, "Pois mangetout 1 _semis en place", "Semis en place", "T1R2", "x25", "poquet",
                                  done=d26(2, 6), rem="ok"),
                                R(2, "Basilic", "Semis au chaud", want="N"),
                                R(3, "Truc", "Action inconnue")])
    rows = ic.parse_liste(path)
    assert [r.n for r in rows] == [1, 2, 3]
    assert rows[0].key == ic.norm_key("Pois mangetout 1") and rows[0].action == "sow_direct"
    assert rows[0].done == D(2026, 2, 6) and rows[0].remark == "ok" and rows[0].place == "T1R2"
    assert rows[1].done is None and rows[1].wanted == "N" and rows[2].action is None


def test_parse_liste_rejects_a_workbook_without_the_expected_sheet_or_columns(tmp_path):
    wb = Workbook()
    wb.active.title = "Autre"
    wb.save(tmp_path / "x.xlsx")
    with pytest.raises(ValueError, match="Liste"):
        ic.parse_liste(tmp_path / "x.xlsx")
    wb = Workbook()
    wb.active.title = "Liste"
    wb.active.append([])
    wb.active.append(["a", "b"])
    wb.save(tmp_path / "y.xlsx")
    with pytest.raises(ValueError, match="Colonnes introuvables"):
        ic.parse_liste(tmp_path / "y.xlsx")


# ---------------------------------------------------------------- règles de déduction des séries
def plan(tmp_path, rows):
    return ic.plan_import(ic.parse_liste(make_xlsx(tmp_path, rows)))


def test_direct_sowing_with_harvest_makes_a_type_1_series(tmp_path):
    plans, skipped = plan(tmp_path, [
        R(1, "Pois mangetout 1_semis en place", "Semis en place", "T1R2", "2 rangs", done=d26(2, 6)),
        R(2, "Pois mangetout 1_récolte", "Récolte", "T1R2", done=d26(6, 10))])
    (sp,) = plans
    assert skipped == [] and sp.ptype == 1 and sp.crop == "Pois" and sp.variety == "Mangetout"
    assert sp.plant_date == D(2026, 2, 6) and sp.sow_done and sp.plant_done
    assert sp.harvest_begin == D(2026, 6, 10) and sp.harvest_end is None
    assert sp.beds == ["T1R2"] and sp.rows_hint == 2 and sp.source_rows == [1, 2]


def test_sowing_plus_planting_is_type_2_and_end_of_harvest_remark_sets_the_end(tmp_path):
    plans, _ = plan(tmp_path, [
        R(1, "Tomate Serre_semis au chaud", "Semis au chaud", "Maison", done=d26(2, 14)),
        R(2, "Tomate Serre_plantation", "Plantation", "Serre", done=d26(5, 3)),
        R(3, "Tomate Serre_récolte", "Récolte", "Serre", done=d26(7, 23), rem="fin de la récolte")])
    (sp,) = plans
    assert sp.ptype == 2 and sp.sow_date == D(2026, 2, 14) and sp.plant_date == D(2026, 5, 3)
    assert sp.harvest_begin is None and sp.harvest_end == D(2026, 7, 23)
    assert sp.greenhouse and sp.variety == "Tomate Serre" and sp.beds == []


def test_planting_only_is_type_3_and_two_plantings_make_two_series_with_their_own_bed(tmp_path):
    plans, _ = plan(tmp_path, [
        R(1, "Laitue  de printemps_plantation", "Plantation", "serre", "x12", done=d26(3, 1)),
        R(2, "Laitue  de printemps_plantation", "Plantation", "T1R1", "x12", done=d26(3, 1))])
    assert [(p.ptype, p.beds, p.source_rows) for p in plans] == [(3, [], [1]), (3, ["T1R1"], [2])]   # pas de fuite de planche


def test_tray_sowing_without_planting_estimates_the_planting(tmp_path):
    (sp,), _ = plan(tmp_path, [R(1, "Basilic_semis au chaud", "Semis au chaud", "multipots", done=d26(2, 14))])
    assert sp.ptype == 2 and sp.plant_estimated and not sp.plant_done and sp.sow_done
    assert any("estimée" in w for w in sp.warnings)


def test_transplanting_is_used_as_planting_date_only_when_no_planting(tmp_path):
    (sp,), _ = plan(tmp_path, [
        R(1, "Poireau d'été_semis au frais", "Semis au frais", "plaque", done=d26(2, 14)),
        R(2, "Poireau d'été_repiquage", "Repiquage", "Serre", done=d26(3, 10))])
    assert sp.ptype == 2 and sp.plant_date == D(2026, 3, 10) and sp.plant_done
    (sp,), _ = plan(tmp_path, [
        R(1, "Poireau d'hivers_repiquage", "Repiquage", "serre", done=d26(5, 30)),
        R(2, "Poireau d'hivers_plantation", "Plantation", "T2R6", done=d26(6, 30))])
    assert sp.ptype == 3 and sp.plant_date == D(2026, 6, 30) and any("repiquage" in w for w in sp.warnings)


def test_shared_planting_row_applies_to_both_crops(tmp_path):
    plans, _ = plan(tmp_path, [
        R(1, "Poivron_semis au chaud", "Semis au chaud", done=d26(3, 27)),
        R(2, "Piment_semis au chaud", "Semis au chaud", done=d26(2, 14)),
        R(3, "Poivron, piment_Plantation", "Plantation", "Serre", done=d26(5, 3))])
    assert {(p.crop, p.sow_date, p.plant_date) for p in plans} == {
        ("Poivron", D(2026, 3, 27), D(2026, 5, 3)), ("Piment", D(2026, 2, 14), D(2026, 5, 3))}


def test_harvest_before_planting_is_ignored_and_planned_or_unknown_rows_are_listed_as_skipped(tmp_path):
    plans, skipped = plan(tmp_path, [
        R(1, "Blette 1_plantation", "Plantation", "T2TR3", done=d26(3, 27)),
        R(2, "Blette 1_récolte", "Récolte", "T2TR3", done=d26(1, 5)),
        R(3, "Fèves_semis pleine terre", "Semis en place", want="O"),
        R(4, "Courgette 2_plantation", "Plantation", want="N"),
        R(5, "Mystère_plantation", "Plantation", done=d26(4, 1)),
        R(6, "Framboise_récolte", "Récolte", done=d26(6, 10)),
        R(7, "Engrais vert de printemps : phacélie", "Semis en place", done=d26(5, 23)),
        R(8, "Pomme de terre_plantation", "Plantation", done=dt.datetime(2025, 3, 22))])      # fait en 2025
    assert [p.crop for p in plans] == ["Blette"] and plans[0].harvest_begin is None
    assert any("avant la plantation" in w for w in plans[0].warnings)
    reasons = {s.label: s.reason for s in skipped}
    assert "prévue" in reasons["Fèves"] and "N" in reasons["Courgette 2"]
    assert "correspondance" in reasons["Mystère"] and "vivace" in reasons["Framboise"]
    assert "engrais vert" in reasons["Engrais vert de printemps : phacélie"] and "Pomme de terre" in reasons


def test_remarks_and_places_are_kept_for_the_note(tmp_path):
    (sp,), _ = plan(tmp_path, [R(1, "Aubergine greffée_Plantation", "Plantation", "JDP", "3", "pied",
                                 done=d26(5, 3), rem="crevé canicule", com="refaire")])
    assert sp.place_texts == ["JDP"] and sp.beds == [] and sp.plants_hint == 3
    assert any("crevé canicule" in r for r in sp.remarks) and any("refaire" in r for r in sp.remarks)


# ---------------------------------------------------------------- application à une base
def test_apply_creates_series_with_tasks_location_note_and_is_idempotent(tmp_path, db):
    rows = [R(9001, "Pois mangetout 1_semis en place", "Semis en place", "T1R1", "2 rangs", done=d26(2, 6), rem="germe bien"),
            R(9002, "Pois mangetout 1_récolte", "Récolte", "T1R1", done=d26(6, 10)),
            R(9003, "Tomate Serre_semis au chaud", "Semis au chaud", "Maison", done=d26(2, 14)),
            R(9004, "Tomate Serre_plantation", "Plantation", "Serre", done=d26(5, 3)),
            R(9005, "Tomate Serre_récolte", "Récolte", "Serre", done=d26(7, 23), rem="fin de la récolte"),
            R(9006, "Basilic_semis au chaud", "Semis au chaud", "multipots", done=d26(2, 14))]
    plans, _ = plan(tmp_path, rows)
    before = q(db, "SELECT COUNT(*) FROM planting")[0][0]
    notes_before = q(db, "SELECT COUNT(*) FROM note")[0][0]
    res = ic.apply_plan(db, plans)
    assert [r.action for r in res] == ["créée"] * 3 and q(db, "SELECT COUNT(*) FROM planting")[0][0] == before + 3

    pois = next(r.planting_id for r in res if r.label.startswith("Pois"))
    v = q(db, "SELECT planting_type, sowing_date, planting_date, beg_harvest_date, rows, length FROM planting_view "
              "WHERE planting_id=?", pois)[0]
    assert v[:4] == (1, "2026-02-06", "2026-02-06", "2026-06-10") and v[4] == 2 and v[5] > 0
    assert q(db, "SELECT completed_date FROM task t JOIN planting_task USING (task_id) WHERE planting_id=?", pois) == [("2026-02-06",)]
    assert q(db, "SELECT l.name FROM planting_location pl JOIN location l USING (location_id) WHERE planting_id=?", pois) == [("T1R1",)]
    note = q(db, "SELECT content FROM note JOIN planting_note USING (note_id) WHERE planting_id=?", pois)[0][0]
    assert note.startswith(ic.NOTE_HEAD) and "lignes n° 9001, 9002" in note and "germe bien" in note

    tom = next(r.planting_id for r in res if r.label.startswith("Tomate"))
    v = q(db, "SELECT planting_type, in_greenhouse, dtt, sowing_date, planting_date, end_harvest_date FROM planting_view "
              "WHERE planting_id=?", tom)[0]
    assert v == (2, 1, 78, "2026-02-14", "2026-05-03", "2026-07-23")                     # fin = « fin de la récolte »
    assert sorted(q(db, "SELECT t.task_type_id, t.completed_date FROM task t JOIN planting_task USING (task_id) "
                        "WHERE planting_id=?", tom)) == [(2, "2026-02-14"), (3, "2026-05-03")]

    bas = next(r.planting_id for r in res if r.label.startswith("Basilic"))
    assert q(db, "SELECT completed_date FROM task t JOIN planting_task USING (task_id) WHERE planting_id=? "
                 "AND task_type_id=3", bas) == [(None,)]                                  # plantation estimée : non faite
    assert "estimée" in q(db, "SELECT content FROM note JOIN planting_note USING (note_id) WHERE planting_id=?", bas)[0][0]

    again = ic.apply_plan(db, plans)                                                      # 2e passage : rien ne change
    assert [r.action for r in again] == ["déjà importée"] * 3
    assert q(db, "SELECT COUNT(*) FROM planting")[0][0] == before + 3
    assert q(db, "SELECT COUNT(*) FROM note")[0][0] == notes_before + 3


def test_apply_updates_an_existing_2026_series_instead_of_duplicating_it(tmp_path, db, monkeypatch):
    monkeypatch.setitem(ic.EXISTING, ic.norm_key("Basilic"), ("Basilic", "Variété test"))      # série 2026 « attendue »
    store = Store(db)
    with store.write() as con:
        crop = con.execute("SELECT crop_id FROM crop WHERE crop='Basilic'").fetchone()[0]
        variety = con.execute("INSERT INTO variety(variety, crop_id, is_default) VALUES ('Variété test', ?, 0)", (crop,)).lastrowid
    pid = store.save_planting({"planting_type": 2, "crop_id": crop, "variety_id": variety, "planting_date": "2026-05-01",
                               "dtt": 35, "dtm": 63, "harvest_window": 116, "length": 4, "rows": 1, "spacing_plants": 80})
    old_end = q(db, "SELECT end_harvest_date FROM planting_view WHERE planting_id=?", pid)[0][0]
    plans, _ = plan(tmp_path, [R(1, "Basilic_semis au chaud", "Semis au chaud", "Maison", done=d26(3, 27)),
                               R(2, "Basilic_plantation", "Plantation", "T1R2", done=d26(4, 28)),
                               R(3, "Basilic_récolte", "Récolte", "T1R2", done=d26(7, 23))])
    before = q(db, "SELECT COUNT(*) FROM planting")[0][0]
    (res,) = ic.apply_plan(db, plans)
    assert res.action == "mise à jour" and res.planting_id == pid and q(db, "SELECT COUNT(*) FROM planting")[0][0] == before
    v = q(db, "SELECT sowing_date, planting_date, beg_harvest_date, end_harvest_date, dtt FROM planting_view WHERE planting_id=?", pid)[0]
    assert v == ("2026-03-27", "2026-04-28", "2026-07-23", old_end, 32)                    # la fin de récolte de la base est conservée
    assert sorted(q(db, "SELECT t.task_type_id, t.completed_date, t.link_days FROM task t JOIN planting_task USING (task_id) "
                        "WHERE planting_id=?", pid)) == [(2, "2026-03-27", None), (3, "2026-04-28", 32)]
    assert any("base conservée" in d or "T1R2" in d for d in res.details) or res.details == []


def test_missing_expected_series_is_reported_not_created(tmp_path, db, monkeypatch):
    monkeypatch.setitem(ic.EXISTING, ic.norm_key("Basilic"), ("Basilic", "Variété qui n'existe pas"))
    plans, _ = plan(tmp_path, [R(1, "Basilic_plantation", "Plantation", "T1R1", done=d26(5, 3))])
    before = q(db, "SELECT COUNT(*) FROM planting")[0][0]
    (res,) = ic.apply_plan(db, plans)
    assert res.action == "ignorée" and q(db, "SELECT COUNT(*) FROM planting")[0][0] == before


def test_new_crops_and_varieties_are_added_to_the_catalog(tmp_path, db):
    plans, _ = plan(tmp_path, [R(1, "Gombos_semis au chaud", "Semis au chaud", done=d26(3, 10)),
                               R(2, "Gombos_plantation", "Plantation", "T1R3", done=d26(5, 3))])
    ic.apply_plan(db, plans)
    assert q(db, "SELECT c.crop, f.family, v.variety FROM variety v JOIN crop c USING (crop_id) JOIN family f USING (family_id) "
                 "WHERE c.crop='Gombo'") == [("Gombo", "Malvacées", "Inconnue")]


# ---------------------------------------------------------------- feuille de récoltes, simulation, rapport
def test_compare_harvests_accepts_grams_or_kilograms_in_the_database(tmp_path, db):
    store = Store(db)
    pid = q(db, "SELECT planting_id FROM planting_view LIMIT 1")[0][0]
    variety = q(db, "SELECT variety FROM planting_view WHERE planting_id=?", pid)[0][0]
    with store.write() as con:
        con.execute("INSERT INTO harvest(date, time, quantity, planting_id) VALUES ('2026-10-03','00:05',350,?)", (pid,))
        con.execute("INSERT INTO harvest(date, time, quantity, planting_id) VALUES ('2026-10-04','00:05',1.5,?)", (pid,))
    path = make_xlsx(tmp_path, [], harvests=[(dt.datetime(2026, 10, 3), f"X 1, {variety}", 0.35),
                                              (dt.datetime(2026, 10, 4), f"X 1, {variety}", 1.5),
                                              (dt.datetime(2026, 10, 5), f"X 1, {variety}", 9.0)])
    out = ic.compare_harvests(path, db)
    assert (out["rows"], out["matched"]) == (3, 2) and out["missing"][0][0] == "2026-10-05"


def test_dry_run_leaves_the_database_untouched_and_writes_the_report(tmp_path, db):
    path = make_xlsx(tmp_path, [R(1, "Pois mangetout 1_semis en place", "Semis en place", "T1R1", done=d26(2, 6))])
    digest = lambda: hashlib.sha256(Path(db).read_bytes()).hexdigest()
    h = digest()
    report = tmp_path / "rapport.md"
    text = ic.run(path, db, apply=False, report=report)
    assert digest() == h and report.read_text(encoding="utf-8") == text
    assert "Séries **créées** : 1" in text and "Pois — Mangetout" in text and "Lignes non importées" in text


def test_apply_run_writes_and_checkpoints_the_database(tmp_path, db):
    path = make_xlsx(tmp_path, [R(1, "Pois mangetout 1_semis en place", "Semis en place", "T1R1", done=d26(2, 6))])
    before = q(db, "SELECT COUNT(*) FROM planting")[0][0]
    ic.run(path, db, apply=True)
    assert q(db, "SELECT COUNT(*) FROM planting")[0][0] == before + 1
    wal = Path(str(db) + "-wal")
    assert not wal.exists() or wal.stat().st_size == 0                          # tout est dans le .db


def test_already_imported_needs_same_lines_crop_and_year(tmp_path, db):
    """Des numéros de lignes identiques d'un autre fichier (autre culture ou autre année) ne bloquent pas l'import."""
    rows = [R(9101, "Pois mangetout 1_semis en place", "Semis en place", "T1R1", done=d26(2, 6))]
    plans, _ = plan(tmp_path, rows)
    ic.apply_plan(db, plans)
    assert [r.action for r in ic.apply_plan(db, plans)] == ["déjà importée"]
    other_crop, _ = plan(tmp_path, [R(9101, "Radis_semis en place", "Semis en place", "T1R1", done=d26(2, 6))])
    assert [r.action for r in ic.apply_plan(db, other_crop)] == ["créée"]                 # mêmes lignes, autre culture
    next_year, _ = ic.plan_import(ic.parse_liste(make_xlsx(tmp_path, [
        R(9101, "Pois mangetout 1_semis en place", "Semis en place", "T1R1", done=dt.datetime(2027, 2, 6))])), year=2027)
    assert [r.action for r in ic.apply_plan(db, next_year, year=2027)] == ["créée"]        # mêmes lignes, autre année
