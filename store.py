"""Accès à la base Qrop : lecture, écriture sécurisée, référentiels et récoltes.

Règles d'or :
  * le schéma n'est jamais modifié (Qrop doit continuer à ouvrir le fichier) ;
  * chaque écriture = une transaction courte, connexion fermée aussitôt après ;
  * une sauvegarde cohérente est faite avant la première écriture de la session ;
  * on refuse d'écrire si la version du schéma n'est pas celle qu'on connaît.
"""
from __future__ import annotations

import os
import re
import shutil
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

EXPECTED_SCHEMA = 19
BACKUP_DIR = Path(os.environ.get("QROP_BACKUP_DIR", Path(__file__).with_name("backups")))
KEEP_BACKUPS = 15


class QropError(Exception):
    """Erreur affichable telle quelle à l'utilisateur."""


# ---------------------------------------------------------------- utilitaires purs
def parse_qty(text) -> float:
    """« 1,5 » / « 1.5 » -> 1.5 ; lève QropError si vide, invalide ou ≤ 0."""
    try:
        v = float(str(text).strip().replace(",", ".").replace("\u00a0", ""))
    except ValueError:
        raise QropError("Quantité invalide.") from None
    if v <= 0:
        raise QropError("La quantité doit être supérieure à 0.")
    return round(v, 3)


def norm_time(text) -> str:
    """« 5 », « 0:5 », « 00:05 », « 1h30 » -> « HH:MM » ; vide -> « 00:00 »."""
    t = str(text or "").strip().lower().replace("h", ":")
    if not t:
        return "00:00"
    m = re.fullmatch(r"(\d{1,2})(?::(\d{1,2}))?", t)
    if not m:
        raise QropError("Temps de travail invalide (format HH:MM).")
    h, mi = int(m.group(1)), int(m.group(2) or 0)
    if ":" not in t:                      # « 5 » = 5 minutes
        h, mi = 0, h
    if mi > 59:
        raise QropError("Les minutes doivent être entre 00 et 59.")
    return f"{h:02d}:{mi:02d}"


def time_to_min(t: str) -> int:
    h, m = (t or "00:00").split(":")
    return int(h) * 60 + int(m)


def min_to_time(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def parse_date(text) -> str:
    try:
        return datetime.strptime(str(text).strip(), "%Y-%m-%d").date().isoformat()
    except ValueError:
        raise QropError("Date invalide.") from None


def split_equally(quantity: float, minutes: int, n: int) -> list[tuple[float, int]]:
    """Répartit quantité et temps équitablement ; la somme reste exacte."""
    base_q = round(quantity / n, 3)
    parts = [base_q] * n
    parts[-1] = round(quantity - base_q * (n - 1), 3)
    base_m, rest = divmod(minutes, n)
    return [(parts[i], base_m + (1 if i < rest else 0)) for i in range(n)]


# ---------------------------------------------------------------- référentiels
@dataclass(frozen=True)
class Field:
    key: str
    label: str
    kind: str = "text"          # text | int | float | color | bool | select
    options: str = ""           # pour select : table référencée
    required: bool = True


@dataclass(frozen=True)
class Usage:
    label: str                  # « séries », « tâches »…
    sql: str                    # SELECT COUNT(*) ... WHERE ... = ?
    blocking: bool = False      # True : la suppression est interdite si count > 0


@dataclass(frozen=True)
class Ref:
    table: str
    pk: str
    title: str
    fields: tuple[Field, ...]
    parent: str = ""            # colonne de rattachement au parent
    order: str = ""
    default_scope: str | None = None   # None : pas de « par défaut » ; "" : global ; sinon colonne
    usages: tuple[Usage, ...] = ()


_PLANT = "SELECT COUNT(*) FROM planting p JOIN variety v USING(variety_id) "
REFS: dict[str, Ref] = {r.table: r for r in (
    Ref("family", "family_id", "Familles",
        (Field("family", "Famille"), Field("interval", "Rotation (années)", "int"),
         Field("color", "Couleur", "color")),
        order="family COLLATE NOCASE",
        usages=(Usage("séries", _PLANT + "JOIN crop c USING(crop_id) WHERE c.family_id=?", True),
                Usage("espèces (supprimées avec la famille)",
                      "SELECT COUNT(*) FROM crop WHERE family_id=?"))),
    Ref("crop", "crop_id", "Espèces",
        (Field("crop", "Espèce"), Field("color", "Couleur", "color")),
        parent="family_id", order="crop COLLATE NOCASE",
        usages=(Usage("séries", _PLANT + "WHERE v.crop_id=?", True),
                Usage("variétés (supprimées avec l'espèce)",
                      "SELECT COUNT(*) FROM variety WHERE crop_id=?"))),
    Ref("variety", "variety_id", "Variétés",
        (Field("variety", "Variété"),
         Field("seed_company_id", "Fournisseur", "select", "seed_company", required=False),
         Field("is_default", "Par défaut", "bool", required=False)),
        parent="crop_id", order="variety COLLATE NOCASE", default_scope="crop_id",
        usages=(Usage("séries", "SELECT COUNT(*) FROM planting WHERE variety_id=?", True),)),
    Ref("seed_company", "seed_company_id", "Fournisseurs",
        (Field("seed_company", "Fournisseur"), Field("is_default", "Par défaut", "bool", required=False)),
        order="seed_company COLLATE NOCASE", default_scope="",
        usages=(Usage("variétés (perdront leur fournisseur)",
                      "SELECT COUNT(*) FROM variety WHERE seed_company_id=?"),)),
    Ref("unit", "unit_id", "Unités",
        (Field("fullname", "Nom"), Field("abbreviation", "Abréviation"),
         Field("conversion_rate", "Conversion en kg", "float", required=False)),
        order="fullname COLLATE NOCASE",
        usages=(Usage("séries (perdront leur unité)",
                      "SELECT COUNT(*) FROM planting WHERE unit_id=?"),)),
    Ref("keyword", "keyword_id", "Mots-clés",
        (Field("keyword", "Mot-clé"), Field("color", "Couleur", "color", required=False)),
        order="keyword COLLATE NOCASE",
        usages=(Usage("séries (perdront ce mot-clé)",
                      "SELECT COUNT(*) FROM planting_keyword WHERE keyword_id=?"),)),
    Ref("task_type", "task_type_id", "Types de tâches",
        (Field("type", "Type de tâche"), Field("color", "Couleur", "color")),
        order="type COLLATE NOCASE",
        usages=(Usage("tâches", "SELECT COUNT(*) FROM task WHERE task_type_id=?", True),
                Usage("tâches d'itinéraires",
                      "SELECT COUNT(*) FROM template_task WHERE task_type_id=?", True),
                Usage("méthodes (supprimées avec le type)",
                      "SELECT COUNT(*) FROM task_method WHERE task_type_id=?"))),
    Ref("task_method", "task_method_id", "Méthodes",
        (Field("method", "Méthode"),), parent="task_type_id", order="method COLLATE NOCASE",
        usages=(Usage("tâches (perdront leur méthode)",
                      "SELECT COUNT(*) FROM task WHERE task_method_id=?"),
                Usage("outils (supprimés avec la méthode)",
                      "SELECT COUNT(*) FROM task_implement WHERE task_method_id=?"))),
    Ref("task_implement", "task_implement_id", "Outils",
        (Field("implement", "Outil"),), parent="task_method_id", order="implement COLLATE NOCASE",
        usages=(Usage("tâches (perdront leur outil)",
                      "SELECT COUNT(*) FROM task WHERE task_implement_id=?"),)),
)}


# ---------------------------------------------------------------- le magasin
class Store:
    def __init__(self, path: str | Path = "", read_only: bool = False):
        self.path = Path(path).expanduser() if path else None
        self.read_only = read_only
        self._backed_up = False

    # -- état ---------------------------------------------------------------
    @property
    def available(self) -> bool:
        return bool(self.path) and self.path.is_file()

    @property
    def schema_version(self) -> int:
        if not self.available:
            return -1
        try:
            with self.read() as con:
                return con.execute("PRAGMA user_version").fetchone()[0]
        except sqlite3.Error:
            return -1

    @property
    def writable(self) -> bool:
        return self.available and not self.read_only and self.schema_version == EXPECTED_SCHEMA

    @property
    def status(self) -> str:
        if not self.available:
            return "Aucune base sélectionnée."
        if self.schema_version != EXPECTED_SCHEMA:
            return (f"Version du schéma {self.schema_version} (attendue : {EXPECTED_SCHEMA}) : "
                    "lecture seule par sécurité.")
        return "Lecture seule (verrou activé)." if self.read_only else ""

    def set_path(self, path: str | Path) -> None:
        self.path = Path(path).expanduser()
        self._backed_up = False

    @staticmethod
    def check_file(path: str | Path) -> str:
        """Retourne « » si le fichier ressemble à une base Qrop, sinon le motif du refus."""
        p = Path(path).expanduser()
        if not p.is_file():
            return "Fichier introuvable."
        try:
            with closing(sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True)) as con:
                names = {r[0] for r in con.execute("SELECT name FROM sqlite_master")}
        except sqlite3.Error:
            return "Ce fichier n'est pas une base SQLite lisible."
        missing = {"planting", "harvest", "crop", "family"} - names
        return f"Ce n'est pas une base Qrop (tables manquantes : {', '.join(sorted(missing))})." \
            if missing else ""

    # -- connexions ---------------------------------------------------------
    @contextmanager
    def read(self):
        if not self.available:
            raise QropError("Aucune base Qrop sélectionnée.")
        con = sqlite3.connect(f"file:{self.path.as_posix()}?mode=ro", uri=True, timeout=10)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA query_only = ON")
        try:
            yield con
        finally:
            con.close()

    @contextmanager
    def write(self):
        if not self.available:
            raise QropError("Aucune base Qrop sélectionnée.")
        if not self.writable:
            raise QropError(self.status or "Écriture impossible.")
        if not self._backed_up:
            self.backup("avant-ecriture")
            self._backed_up = True
        con = sqlite3.connect(self.path.as_posix(), timeout=10, isolation_level=None)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys = ON")
        con.execute("PRAGMA busy_timeout = 10000")
        try:
            con.execute("BEGIN IMMEDIATE")
            yield con
            con.execute("COMMIT")
        except sqlite3.IntegrityError as e:
            con.execute("ROLLBACK")
            msg = str(e)
            raise QropError("Ce nom existe déjà." if "UNIQUE" in msg
                            else "Opération refusée : des données en dépendent.") from e
        except sqlite3.OperationalError as e:
            try:
                con.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise QropError("La base est occupée par une autre application, "
                            "réessaie dans un instant." if "locked" in str(e) else str(e)) from e
        except BaseException:
            try:
                con.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        finally:
            con.close()

    # -- sauvegardes --------------------------------------------------------
    def backup(self, tag: str = "manuelle") -> Path:
        """Copie cohérente (API de sauvegarde SQLite, sûre même en mode WAL)."""
        if not self.available:
            raise QropError("Aucune base Qrop sélectionnée.")
        BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        dest = BACKUP_DIR / f"{self.path.stem}-{datetime.now():%Y%m%d-%H%M%S}-{tag}.db"
        with closing(sqlite3.connect(f"file:{self.path.as_posix()}?mode=ro", uri=True)) as src, \
                closing(sqlite3.connect(dest)) as dst:
            src.backup(dst)
        for old in sorted(BACKUP_DIR.glob(f"{self.path.stem}-*.db"))[:-KEEP_BACKUPS]:
            old.unlink(missing_ok=True)
        return dest

    def list_backups(self) -> list[dict]:
        if not self.path or not BACKUP_DIR.exists():
            return []
        files = sorted(BACKUP_DIR.glob(f"{self.path.stem}-*.db"), reverse=True)
        return [{"nom": f.name, "taille": f"{f.stat().st_size / 1024:.0f} Ko",
                 "date": datetime.fromtimestamp(f.stat().st_mtime).strftime("%d/%m/%Y %H:%M")}
                for f in files]

    # -- référentiels -------------------------------------------------------
    def ref_list(self, name: str, parent_id: int | None = None) -> list[dict]:
        ref = REFS[name]
        sql, args = f"SELECT * FROM {ref.table}", ()
        if ref.parent:
            if parent_id is None:
                return []
            sql += f" WHERE {ref.parent}=?"
            args = (parent_id,)
        with self.read() as con:
            return [dict(r) for r in con.execute(f"{sql} ORDER BY {ref.order}", args)]

    def ref_options(self, table: str) -> dict[int, str]:
        ref = REFS[table]
        label = ref.fields[0].key
        with self.read() as con:
            return {r[0]: r[1] for r in con.execute(
                f"SELECT {ref.pk}, {label} FROM {table} ORDER BY {ref.order}")}

    @staticmethod
    def _clean(ref: Ref, values: dict) -> dict:
        out = {}
        for f in ref.fields:
            v = values.get(f.key)
            if f.kind == "text":
                v = (v or "").strip()
                if not v and f.required:
                    raise QropError(f"« {f.label} » est obligatoire.")
            elif f.kind == "color":
                v = v or "#000000"
                if not re.fullmatch(r"#[0-9a-fA-F]{6}", v):
                    raise QropError("Couleur invalide.")
            elif f.kind == "bool":
                v = 1 if v else 0
            elif f.kind in ("int", "float"):
                if v in (None, ""):
                    if f.required:
                        raise QropError(f"« {f.label} » est obligatoire.")
                    v = None
                else:
                    v = int(v) if f.kind == "int" else float(v)
                    if v < 0:
                        raise QropError(f"« {f.label} » ne peut pas être négatif.")
            elif f.kind == "select":
                v = int(v) if v not in (None, "") else None
            out[f.key] = v
        return out

    def ref_save(self, name: str, values: dict, item_id: int | None = None,
                 parent_id: int | None = None) -> int:
        ref = REFS[name]
        data = self._clean(ref, values)
        with self.write() as con:
            if item_id is None:
                cols = list(data) + ([ref.parent] if ref.parent else [])
                args = list(data.values()) + ([parent_id] if ref.parent else [])
                if ref.parent and parent_id is None:
                    raise QropError("Choisis d'abord l'élément parent.")
                cur = con.execute(
                    f"INSERT INTO {ref.table} ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", args)
                item_id = cur.lastrowid
            else:
                sets = ",".join(f"{k}=?" for k in data)
                con.execute(f"UPDATE {ref.table} SET {sets} WHERE {ref.pk}=?",
                            [*data.values(), item_id])
            if ref.default_scope is not None and data.get("is_default"):
                if ref.default_scope:
                    scope = con.execute(f"SELECT {ref.default_scope} FROM {ref.table} WHERE {ref.pk}=?",
                                        (item_id,)).fetchone()[0]
                    con.execute(f"UPDATE {ref.table} SET is_default=0 WHERE {ref.default_scope}=? "
                                f"AND {ref.pk}<>?", (scope, item_id))
                else:
                    con.execute(f"UPDATE {ref.table} SET is_default=0 WHERE {ref.pk}<>?", (item_id,))
        return item_id

    def ref_usage(self, name: str, item_id: int) -> list[tuple[str, int, bool]]:
        out = []
        with self.read() as con:
            for u in REFS[name].usages:
                n = con.execute(u.sql, (item_id,)).fetchone()[0]
                if n:
                    out.append((u.label, n, u.blocking))
        return out

    def ref_delete(self, name: str, item_id: int) -> None:
        blocking = [(lab, n) for lab, n, b in self.ref_usage(name, item_id) if b]
        if blocking:
            raise QropError("Suppression impossible : " + ", ".join(
                f"{n} {lab}" for lab, n in blocking) + " en dépendent.")
        ref = REFS[name]
        with self.write() as con:
            con.execute(f"DELETE FROM {ref.table} WHERE {ref.pk}=?", (item_id,))

    # -- séries (lecture) ---------------------------------------------------
    def list_series(self, on_date: str | None = None, only_active: bool = False,
                    crop_id: int | None = None, include_ids: tuple[int, ...] = ()) -> list[dict]:
        """Séries du plan de culture (dates déduites des tâches, comme dans Qrop)."""
        sql = """
        SELECT pv.planting_id, pv.crop_id, pv.crop, pv.variety, pv.seed_company, pv.unit,
               pv.finished, pv.beg_harvest_date, pv.end_harvest_date,
               (SELECT group_concat(l.name, ', ') FROM planting_location pl
                  JOIN location l USING (location_id)
                 WHERE pl.planting_id = pv.planting_id) AS emplacements
        FROM planting_view pv WHERE 1=1"""
        args: list = []
        if crop_id is not None:
            sql += " AND pv.crop_id = ?"
            args.append(crop_id)
        if only_active:
            marks = ",".join("?" * len(include_ids))
            sql += (" AND ((COALESCE(pv.finished,0)=0 AND ? BETWEEN pv.beg_harvest_date "
                    "AND pv.end_harvest_date)" + (f" OR pv.planting_id IN ({marks})" if include_ids else "") + ")")
            args.append(on_date or datetime.now().date().isoformat())
            args.extend(include_ids)
        sql += " ORDER BY pv.crop COLLATE NOCASE, pv.beg_harvest_date, pv.planting_id"
        with self.read() as con:
            return [dict(r) for r in con.execute(sql, args)]

    def get_series(self, planting_id: int) -> dict | None:
        """Une série même si elle n'a pas de tâche de plantation (absente de planting_view)."""
        with self.read() as con:
            r = con.execute("""
                SELECT p.planting_id, cr.crop_id, cr.crop, v.variety, sc.seed_company,
                       u.abbreviation AS unit, p.finished,
                       NULL AS beg_harvest_date, NULL AS end_harvest_date, NULL AS emplacements
                FROM planting p JOIN variety v USING (variety_id) JOIN crop cr USING (crop_id)
                LEFT JOIN seed_company sc USING (seed_company_id)
                LEFT JOIN unit u ON u.unit_id = p.unit_id WHERE p.planting_id=?""",
                             (planting_id,)).fetchone()
        return dict(r) if r else None

    # -- récoltes -----------------------------------------------------------
    def harvest_years(self) -> list[int]:
        with self.read() as con:
            return [int(r[0]) for r in con.execute(
                "SELECT DISTINCT strftime('%Y', date) FROM harvest ORDER BY 1")]

    def list_harvests(self, year: int | None = None) -> list[dict]:
        sql = """
        SELECT h.harvest_id, h.date, h.time, h.quantity, h.planting_id,
               cr.crop, v.variety, u.abbreviation AS unit,
               (SELECT group_concat(l.name, ', ') FROM planting_location pl
                  JOIN location l USING (location_id)
                 WHERE pl.planting_id = h.planting_id) AS emplacements
        FROM harvest h JOIN planting p USING (planting_id) JOIN variety v USING (variety_id)
        JOIN crop cr USING (crop_id) LEFT JOIN unit u ON u.unit_id = p.unit_id"""
        args: tuple = ()
        if year:
            sql += " WHERE strftime('%Y', h.date) = ?"
            args = (str(year),)
        with self.read() as con:
            return [dict(r) for r in con.execute(
                sql + " ORDER BY h.date DESC, h.harvest_id DESC", args)]

    def add_harvests(self, date: str, quantity: float, time: str, planting_ids: list[int]) -> int:
        """Une récolte par série ; quantité et temps sont répartis équitablement."""
        if not planting_ids:
            raise QropError("Sélectionne au moins une série.")
        date, time = parse_date(date), norm_time(time)
        if quantity <= 0:
            raise QropError("La quantité doit être supérieure à 0.")
        parts = split_equally(quantity, time_to_min(time), len(planting_ids))
        with self.write() as con:
            for pid, (q, m) in zip(planting_ids, parts):
                con.execute("INSERT INTO harvest (date, time, quantity, planting_id) VALUES (?,?,?,?)",
                            (date, min_to_time(m), q, pid))
        return len(planting_ids)

    def update_harvest(self, harvest_id: int, date: str, quantity: float, time: str,
                       planting_id: int) -> None:
        date, time = parse_date(date), norm_time(time)
        if quantity <= 0:
            raise QropError("La quantité doit être supérieure à 0.")
        with self.write() as con:
            cur = con.execute("UPDATE harvest SET date=?, time=?, quantity=?, planting_id=? "
                              "WHERE harvest_id=?", (date, time, quantity, planting_id, harvest_id))
            if cur.rowcount == 0:
                raise QropError("Cette récolte n'existe plus (supprimée dans Qrop ?).")

    def delete_harvest(self, harvest_id: int) -> None:
        with self.write() as con:
            con.execute("DELETE FROM harvest WHERE harvest_id=?", (harvest_id,))
