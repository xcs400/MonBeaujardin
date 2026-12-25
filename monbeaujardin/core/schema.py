"""Migrations du schéma de la base DBGarden : une base d'une version antérieure est mise à
jour automatiquement à l'ouverture (voir Store._migrate_if_needed). Chaque migration reçoit
une connexion en transaction et s'achève par l'écriture de la nouvelle version.
"""
from __future__ import annotations

import sqlite3

# ---------------------------------------------------------------- version 19 → 20
# Suppression des modules hérités jamais portés (dépenses, semoirs, utilisateurs,
# affectations, pièces jointes, modèles de tâches), des colonnes jamais lues et des vues
# sans lecteur ; planting_view est recréée sans surface_revenue (yield_per_hectare part).

_DROPPED_VIEWS = ("variety_view", "harvest_view", "seed_list_view", "transplant_list_view",
                  "note_view", "template_task_view", "seed_list_month_view",
                  "seed_list_quarter_view", "task_view", "crop_stat_view", "record_view",
                  "planting_view")

_DROPPED_TABLES = ("expense", "expense_category", "expense_file", "input", "planting_expense",
                   "location_expense", "seeder", "seeder_front_gear", "seeder_rear_gear",
                   "seeder_plate", "user", "role", "task_assignment", "note_file",
                   "file", "task_template", "template_task", "finished_reason")

_PLANTING_KEEP = ("planting_id, code, planting_type, in_greenhouse, dtt, dtm, harvest_window, "
                  "length, rows, surface, spacing_rows, spacing_plants, plants_needed, "
                  "estimated_gh_loss, plants_to_start, seeds_per_hole, seeds_number, "
                  "variety_id, unit_id, yield_per_bed_meter, average_price, finished, "
                  "perennial_end")

_TASK_KEEP = ("task_id, assigned_date, completed_date, duration, labor_time, description, "
              "task_type_id, task_method_id, task_implement_id, link_task_id, link_days")

_PLANTING_VIEW = """
CREATE VIEW planting_view AS
SELECT planting_id as planting_view_id,
       planting.*,
       planting.length*yield_per_bed_meter*average_price as bed_revenue,
       family, family_id, family.color as family_color,
       family.interval as family_interval,
       crop, crop_id, crop.color as crop_color, variety,
       unit.abbreviation as unit,
       group_concat(location_id) as locations,
       group_concat(DISTINCT keyword_id) as keyword_ids,
       group_concat(DISTINCT keyword) as keywords,
       task.assigned_date as planned_planting_date,
       date(task.assigned_date, '-' || dtt || ' days') as planned_sowing_date,
       date(task.assigned_date, dtm || ' days') as planned_beg_harvest_date,
       date(task.assigned_date, (dtm + harvest_window) || ' days') as planned_end_harvest_date,
       CASE WHEN task.completed_date IS NULL THEN task.assigned_date ELSE task.completed_date END planting_date,
       CASE WHEN task.completed_date IS NULL THEN date(task.assigned_date, '-' || dtt || ' days')
            ELSE date(task.completed_date, '-' || dtt || ' days') END sowing_date,
       CASE WHEN task.completed_date IS NULL THEN date(task.assigned_date, dtm || ' days')
            ELSE date(task.completed_date, dtm || ' days') END beg_harvest_date,
       CASE WHEN task.completed_date IS NULL THEN date(task.assigned_date, (dtm + harvest_window) || ' days')
            ELSE date(task.completed_date, (dtm + harvest_window) || ' days') END end_harvest_date,
       seed_company_id, seed_company,
       dense_rank() over (PARTITION BY crop_id, strftime('%Y', task.assigned_date)
                          ORDER BY task.assigned_date) planting_rank
FROM planting
LEFT JOIN planting_location using(planting_id)
LEFT JOIN variety USING (variety_id)
LEFT JOIN seed_company USING (seed_company_id)
LEFT JOIN crop USING (crop_id)
LEFT JOIN family USING (family_id)
LEFT JOIN unit USING (unit_id)
LEFT JOIN planting_task USING (planting_id)
LEFT JOIN task USING (task_id)
LEFT JOIN planting_keyword using(planting_id)
LEFT JOIN keyword using(keyword_id)
WHERE (planting_type == 1 and task_type_id == 1) OR (planting_type != 1 AND task_type_id == 3)
GROUP BY planting_id
"""

_TRIGGERS = [
    """CREATE TRIGGER location_task_delete AFTER DELETE ON location_task FOR EACH ROW
WHEN ((SELECT COUNT(*) FROM location_task WHERE task_id = OLD.task_id) = 0)
BEGIN DELETE FROM task WHERE task_id = OLD.task_id; END""",
    """CREATE TRIGGER task_update_linked_tasks AFTER UPDATE on task FOR EACH ROW
WHEN NEW.assigned_date != OLD.assigned_date
BEGIN UPDATE task SET assigned_date = date(NEW.assigned_date, link_days || ' days')
WHERE link_task_id = NEW.task_id AND completed_date IS NULL; END""",
    """CREATE TRIGGER task_completed_update_linked_tasks AFTER UPDATE on task FOR EACH ROW
WHEN (NEW.completed_date IS NOT NULL) AND (OLD.completed_date IS NULL)
BEGIN UPDATE task SET assigned_date = date(NEW.completed_date, link_days || ' days')
WHERE link_task_id = NEW.task_id AND completed_date IS NULL; END""",
    """CREATE TRIGGER task_uncompleted_update_linked_tasks AFTER UPDATE on task FOR EACH ROW
WHEN (NEW.completed_date IS NULL) AND (OLD.completed_date IS NOT NULL)
BEGIN UPDATE task SET assigned_date = date(NEW.assigned_date, link_days || ' days')
WHERE link_task_id = NEW.task_id AND completed_date IS NULL; END""",
]


def _rebuild(con: sqlite3.Connection, table: str, keep: str, ddl: str) -> None:
    """Reconstruit `table` sans les colonnes héritées : les commentaires du DDL d'origine
    rendent DROP COLUMN invalide, on recopie donc les colonnes conservées. Seules les colonnes
    réellement présentes sont recopiées (les bases v19 les plus anciennes peuvent manquer des
    colonnes récentes : elles prendront NULL)."""
    present = {c[1] for c in con.execute(f"PRAGMA table_info({table})")}
    cols = ", ".join(c.strip() for c in keep.split(",") if c.strip() in present)
    # legacy_alter_table : le RENAME ne doit PAS réécrire les clauses REFERENCES des tables
    # enfants (elles pointent toujours vers le nom d'origine, recréé juste après).
    con.execute("PRAGMA legacy_alter_table = ON")
    con.execute(f"ALTER TABLE {table} RENAME TO {table}_old")
    con.execute("PRAGMA legacy_alter_table = OFF")
    con.execute(ddl)
    con.execute(f"INSERT INTO {table} ({cols}) SELECT {cols} FROM {table}_old")
    con.execute(f"DROP TABLE {table}_old")


def _19_to_20(con: sqlite3.Connection) -> None:
    for view in _DROPPED_VIEWS:
        con.execute(f"DROP VIEW IF EXISTS {view}")
    con.execute("DROP TRIGGER IF EXISTS location_task_delete")       # référence task
    for table in _DROPPED_TABLES:
        con.execute(f"DROP TABLE IF EXISTS {table}")

    _rebuild(con, "planting", _PLANTING_KEEP, """CREATE TABLE planting (
    planting_id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT, planting_type INTEGER NOT NULL,
    in_greenhouse INTEGER NOT NULL CHECK (in_greenhouse IN (0, 1)), dtt INTEGER, dtm INTEGER,
    harvest_window INTEGER, length FLOAT, rows INTEGER, surface FLOAT, spacing_rows INTEGER,
    spacing_plants INTEGER, plants_needed INTEGER, estimated_gh_loss INTEGER,
    plants_to_start INTEGER, seeds_per_hole INTEGER, seeds_number INTEGER,
    variety_id INTEGER NOT NULL REFERENCES variety, unit_id INTEGER REFERENCES unit ON DELETE SET NULL,
    yield_per_bed_meter FLOAT, average_price FLOAT, finished BOOLEAN, perennial_end TEXT)""")

    _rebuild(con, "task", _TASK_KEEP, """CREATE TABLE task (
    task_id INTEGER PRIMARY KEY AUTOINCREMENT, assigned_date TEXT NOT NULL, completed_date TEXT,
    duration INTEGER, labor_time TEXT, description TEXT,
    task_type_id INTEGER NOT NULL REFERENCES task_type ON DELETE CASCADE,
    task_method_id INTEGER REFERENCES task_method ON DELETE SET NULL,
    task_implement_id INTEGER REFERENCES task_implement ON DELETE SET NULL,
    link_task_id INTEGER REFERENCES task ON DELETE SET NULL, link_days INTEGER)""")

    for trigger in _TRIGGERS:                                          # perdus avec DROP TABLE
        con.execute(trigger)
    con.execute(_PLANTING_VIEW)
    con.execute("PRAGMA user_version = 20")


MIGRATIONS = {19: _19_to_20}
