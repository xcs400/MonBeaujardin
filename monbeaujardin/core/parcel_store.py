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


# ---------------------------------------------------------------------------------------------
# Dupliquer une parcelle pour une autre année
# ---------------------------------------------------------------------------------------------
def _marks(ids) -> str:
    return ",".join("?" for _ in ids)


def subtree_ids(con, root_id: int) -> set[int]:
    """Un emplacement et tous ses descendants (sous-parcelles, planches…), quelle que soit l'année."""
    rows = con.execute(
        "WITH RECURSIVE sub(id) AS (SELECT ? UNION ALL SELECT l.location_id FROM location l "
        "JOIN sub ON l.parent_id = sub.id) SELECT id FROM sub", (int(root_id),)).fetchall()
    return {int(r[0]) for r in rows}


def duplicate_preview(con, plot_id: int, source_year: int, target_year: int) -> dict:
    """Ce que ferait ``duplicate_plot`` (sans rien écrire) ; ``ValueError`` si la copie est impossible."""
    source_year, target_year = int(source_year), int(target_year)
    if source_year == target_year:
        raise ValueError("L'année de destination doit être différente de l'année affichée.")
    if not 1900 <= target_year <= 2200:
        raise ValueError("Année de destination invalide.")
    row = con.execute("SELECT name, parent_id FROM location WHERE location_id=?", (int(plot_id),)).fetchone()
    if row is None:
        raise ValueError("Cette parcelle n'existe plus.")
    if row["parent_id"] is not None:
        raise ValueError("Seule une parcelle (pas une sous-parcelle) peut être dupliquée.")
    ids = sorted(subtree_ids(con, plot_id))
    marks = _marks(ids)

    def present(year: int) -> set[int]:
        return {int(r[0]) for r in con.execute(
            f"SELECT location_id FROM location_year WHERE year=? AND location_id IN ({marks})", (year, *ids))}

    def aisles(year: int) -> int:
        return con.execute(f"SELECT COUNT(*) FROM aisle WHERE year=? AND parent_id IN ({marks})",
                           (year, *ids)).fetchone()[0]

    source = effective_year(con, source_year)
    target_plan = effective_year(con, target_year)
    in_source, in_target = present(source), present(target_plan)
    if int(plot_id) not in in_source:
        raise ValueError(f"Cette parcelle n'existe pas dans le plan {source_year}.")
    removed = sorted(in_target - in_source)           # présentes en destination, absentes de la source
    placed = 0
    if removed:                                       # séries que ce retrait renverrait « à placer »
        # Années gouvernées par le plan de destination : de lui jusqu'au plan suivant. Les années d'avant ne sont
        # jamais touchées : un plan plus ancien les gouverne, ou ``ensure_year`` les fige dans un plan précédent
        # quand on modifie le plus ancien plan.
        following = con.execute("SELECT MIN(year) FROM plan_year WHERE year>?", (target_year,)).fetchone()[0]
        years = "CAST(substr(pv.planting_date,1,4) AS INTEGER)"
        placed = con.execute(
            f"SELECT COUNT(DISTINCT pl.planting_id) FROM planting_location pl "
            f"JOIN planting_view pv USING (planting_id) WHERE pl.location_id IN ({_marks(removed)}) "
            f"AND {years} >= ?" + (f" AND {years} < ?" if following else ""),
            (*removed, target_year, *((following,) if following else ()))).fetchone()[0]
    names = {int(r[0]): r[1] for r in con.execute(
        f"SELECT location_id, name FROM location WHERE location_id IN ({_marks(removed or [0])})",
        (*removed,) if removed else (0,))}
    return {
        "plot": row["name"], "ids": ids, "source_year": source_year, "target_year": target_year,
        "source_plan": source, "target_plan": target_plan,
        "plan_created": con.execute("SELECT 1 FROM plan_year WHERE year=?", (target_year,)).fetchone() is None,
        "exists": int(plot_id) in in_target,          # la parcelle est déjà dans le plan de destination
        "locations": len(in_source), "aisles": aisles(source),
        "replaced": len(in_source & in_target), "added": len(in_source - in_target),
        "aisles_replaced": aisles(target_plan),
        "removed_ids": removed, "removed": [names.get(i, str(i)) for i in removed], "placed_on_removed": placed,
    }


def duplicate_plot(con, plot_id: int, source_year: int, target_year: int) -> dict:
    """Copie une parcelle, ses sous-parcelles et leurs allées du plan d'une année vers une autre.

    La copie remplace ce que l'année de destination a déjà pour cette parcelle : les emplacements du plan de
    destination absents de la source en sont retirés (leurs séries redeviennent « à placer »). Une année sans plan
    propre en reçoit un avant la copie, comme pour toute modification. L'identité des emplacements (nom,
    historique) est la même d'une année à l'autre : seules leurs positions et dimensions sont copiées.
    """
    info = duplicate_preview(con, plot_id, source_year, target_year)
    source = info["source_plan"]
    target = ensure_year(con, int(target_year))
    marks = _marks(info["ids"])
    if info["removed_ids"]:
        remove(con, target, set(info["removed_ids"]))
    con.execute(f"DELETE FROM aisle WHERE year=? AND parent_id IN ({marks})", (target, *info["ids"]))
    con.execute(f"INSERT OR REPLACE INTO location_year (year, {GEOMETRY}) "
                f"SELECT ?, {GEOMETRY} FROM location_year WHERE year=? AND location_id IN ({marks})",
                (target, source, *info["ids"]))
    con.execute(f"INSERT OR REPLACE INTO aisle (year, {AISLE}) "
                f"SELECT ?, {AISLE} FROM aisle WHERE year=? AND parent_id IN ({marks})",
                (target, source, *info["ids"]))
    return {**info, "target_plan": target}
