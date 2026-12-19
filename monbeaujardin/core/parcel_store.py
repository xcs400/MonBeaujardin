"""Plan parcellaire par année, enregistré dans la base principale.

`location` porte l'identité d'un emplacement (nom, hiérarchie, historique) ;
`location_year` sa géométrie pour une année, `aisle` les allées.
Une année sans plan propre reprend la précédente (sinon la première connue).
"""
from __future__ import annotations

from datetime import date

GEOMETRY = "location_id, bed_length, bed_width, x, y, orientation, gx, gy"
AISLE = "parent_id, aisle_id, name, x, y, w, h"


def needs_migration(con) -> bool:
    columns = {r[1] for r in con.execute("PRAGMA table_info(location)")}
    return "bed_length" in columns


def migrate(con, year: int, layout: dict | None = None) -> None:
    """Ancien format → plan de l'année `year` (avec l'ancien plan_parcelles.json s'il est fourni)."""
    for sql in (
        "CREATE TABLE plan_year (year INTEGER PRIMARY KEY)",
        """CREATE TABLE location_year (
            year INTEGER NOT NULL REFERENCES plan_year ON DELETE CASCADE,
            location_id INTEGER NOT NULL REFERENCES location ON DELETE CASCADE,
            bed_length REAL, bed_width REAL, x REAL, y REAL, orientation TEXT,
            gx REAL, gy REAL, PRIMARY KEY (year, location_id))""",
        """CREATE TABLE aisle (
            year INTEGER NOT NULL REFERENCES plan_year ON DELETE CASCADE,
            parent_id INTEGER NOT NULL REFERENCES location ON DELETE CASCADE,
            aisle_id TEXT NOT NULL, name TEXT, x REAL, y REAL, w REAL, h REAL,
            PRIMARY KEY (year, aisle_id))""",
    ):
        con.execute(sql)
    con.execute("INSERT INTO plan_year VALUES (?)", (year,))
    con.execute("INSERT INTO location_year (year, location_id, bed_length, bed_width) "
                "SELECT ?, location_id, bed_length, bed_width FROM location", (year,))
    for plot_id, plot in (layout or {}).get("parcelles", {}).items():
        if con.execute("SELECT 1 FROM location WHERE location_id=?", (plot_id,)).fetchone():
            save_elements(con, year, int(plot_id), plot.get("elements", []))
            if plot.get("global"):
                save_global(con, year, [{"id": plot_id, **plot["global"]}])
    con.execute("ALTER TABLE location DROP COLUMN bed_length")
    con.execute("ALTER TABLE location DROP COLUMN bed_width")


def effective_year(con, year: int | None) -> int:
    """Année dont le plan s'applique à `year` (None : le plan le plus récent)."""
    if year is None:
        return con.execute("SELECT MAX(year) FROM plan_year").fetchone()[0] or date.today().year
    found = con.execute("SELECT MAX(year) FROM plan_year WHERE year<=?", (year,)).fetchone()[0]
    if found is None:
        found = con.execute("SELECT MIN(year) FROM plan_year").fetchone()[0]
    return int(found or year)


def _copy(con, source: int, target: int) -> None:
    con.execute("INSERT INTO plan_year VALUES (?)", (target,))
    for table, columns in (("location_year", GEOMETRY), ("aisle", AISLE)):
        con.execute(f"INSERT INTO {table} (year, {columns}) "
                    f"SELECT ?, {columns} FROM {table} WHERE year=?", (target, source))


def ensure_year(con, year: int | None) -> int:
    """Donne à `year` son propre plan avant modification, en figeant d'abord le passé."""
    source = effective_year(con, year)
    year = source if year is None else int(year)
    if not con.execute("SELECT 1 FROM plan_year WHERE year=?", (year,)).fetchone():
        if con.execute("SELECT 1 FROM plan_year WHERE year=?", (source,)).fetchone():
            _copy(con, source, year)
        else:
            con.execute("INSERT INTO plan_year VALUES (?)", (year,))
    # Sans cela, les années passées (qui reprennent le premier plan) changeraient avec lui.
    first = con.execute("SELECT MIN(year) FROM plan_year").fetchone()[0]
    if first == year and con.execute(
            "SELECT 1 FROM planting_view WHERE CAST(substr(planting_date,1,4) AS INTEGER)<?",
            (year,)).fetchone():
        _copy(con, year, year - 1)
    return year


def save_elements(con, year: int, plot_id: int, elements: list[dict]) -> None:
    con.execute("DELETE FROM aisle WHERE year=? AND parent_id=?", (year, plot_id))
    for e in elements:
        if e.get("type") == "aisle":
            con.execute(f"INSERT OR REPLACE INTO aisle (year, {AISLE}) VALUES (?,?,?,?,?,?,?,?)",
                        (year, plot_id, str(e["id"]), e.get("name", "Allée"),
                         e["x"], e["y"], e["w"], e["h"]))
        else:
            con.execute("UPDATE location_year SET x=?, y=?, orientation=? "
                        "WHERE year=? AND location_id=?",
                        (e.get("x"), e.get("y"), e.get("orientation"), year, e["id"]))


def save_global(con, year: int, elements: list[dict]) -> None:
    for e in elements:
        con.execute("UPDATE location_year SET gx=?, gy=? WHERE year=? AND location_id=?",
                    (e["x"], e["y"], year, e["id"]))


def load_layout(con, year: int) -> dict:
    """Disposition d'une année : {"parcelles": {id: {"elements": [...], "global": {...}}}}."""
    year = effective_year(con, year)
    plots: dict[str, dict] = {}

    def plot(plot_id):
        return plots.setdefault(str(plot_id), {"elements": []})

    for r in con.execute(
            "SELECT ly.*, l.parent_id FROM location_year ly JOIN location l USING (location_id) "
            "WHERE year=?", (year,)):
        if r["parent_id"] is None:
            if r["gx"] is not None:
                plot(r["location_id"])["global"] = {"x": r["gx"], "y": r["gy"]}
        elif r["x"] is not None:
            plot(r["parent_id"])["elements"].append(
                {"id": str(r["location_id"]), "type": "bed", "x": r["x"], "y": r["y"],
                 "orientation": r["orientation"]})
    for r in con.execute("SELECT * FROM aisle WHERE year=?", (year,)):
        plot(r["parent_id"])["elements"].append(
            {"id": r["aisle_id"], "type": "aisle", **{k: r[k] for k in ("name", "x", "y", "w", "h")}})
    return {"parcelles": plots}


def remove(con, year: int, ids: set[int]) -> None:
    """Retire des emplacements du plan d'une année ; l'historique reste intact."""
    marks = ",".join("?" for _ in ids)
    args = tuple(ids)
    con.execute(f"DELETE FROM location_year WHERE year=? AND location_id IN ({marks})", (year, *args))
    con.execute(f"DELETE FROM aisle WHERE year=? AND parent_id IN ({marks})", (year, *args))
    # Les séries d'une année dont le plan n'a plus la planche redeviennent « à placer ».
    for r in con.execute(
            f"SELECT pl.planting_id, pl.location_id, substr(pv.planting_date,1,4) AS y "
            f"FROM planting_location pl JOIN planting_view pv USING (planting_id) "
            f"WHERE pl.location_id IN ({marks})", args).fetchall():
        plan = effective_year(con, int(r["y"]) if r["y"] else year)
        if not con.execute("SELECT 1 FROM location_year WHERE year=? AND location_id=?",
                           (plan, r["location_id"])).fetchone():
            con.execute("DELETE FROM planting_location WHERE planting_id=? AND location_id=?",
                        (r["planting_id"], r["location_id"]))
    # Un emplacement sans plan ni historique est supprimé pour de bon.
    used = " AND ".join(
        f"location_id NOT IN (SELECT location_id FROM {t})" for t in
        ("location_year", "planting_location", "location_task", "location_note", "location_expense"))
    con.execute(f"DELETE FROM location WHERE location_id IN ({marks}) AND {used}", args)
