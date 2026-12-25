"""Accès à la base DBGarden : lecture, écriture sécurisée, référentiels et récoltes.

Règles d'or :
  * le schéma n'est jamais modifié (DBGarden doit continuer à ouvrir le fichier) ;
  * chaque écriture = une transaction courte, connexion fermée aussitôt après ;
  * une sauvegarde cohérente est faite avant la première écriture de la session ;
  * on refuse d'écrire si la version du schéma n'est pas celle qu'on connaît.
"""
from __future__ import annotations

import os
import re
import shutil
import sqlite3
import unicodedata
from datetime import date
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from monbeaujardin.paths import PROJECT_ROOT

EXPECTED_SCHEMA = 20
BACKUP_DIR = Path(os.environ.get("DBGARDEN_BACKUP_DIR", PROJECT_ROOT / "backups"))
DATABASE_IMPORT_DIR = Path(os.environ.get(
    "DBGARDEN_IMPORT_DIR", PROJECT_ROOT / "imports"))
KEEP_BACKUPS = 15


from monbeaujardin.core import parcel_store

def name_key(name: str | None) -> str:
    """Clé de comparaison d'un nom : sans majuscules, accents, espaces ni ponctuation."""
    text = unicodedata.normalize("NFKD", (name or "").casefold())
    return "".join(c for c in text if c.isalnum())


class DBGardenError(Exception):
    """Erreur affichable telle quelle à l'utilisateur."""


# ---------------------------------------------------------------- utilitaires purs

PRICE_BASES = ("base", "planting")      # prix « par kg » ou « par unité de la plantation »
MASS_UNITS = ("kg", "g")                # unités ramenées en kg (voir dbgarden_db.UNIT_TO_BASE)


def price_multiplier(unit_raw: str | None, basis: str = "base") -> float:
    """Facteur prix en base -> €/kg. Avec la base « par unité de la plantation », un prix saisi
    pour un gramme vaut 1000 fois plus au kg ; dans tous les autres cas le prix est déjà au kg."""
    return 1000.0 if (unit_raw == "g" and basis == "planting") else 1.0


def parse_qty(text) -> float:
    """« 1,5 » / « 1.5 » -> 1.5 ; lève DBGardenError si vide, invalide ou ≤ 0."""
    try:
        v = float(str(text).strip().replace(",", ".").replace("\u00a0", ""))
    except ValueError:
        raise DBGardenError("Quantité invalide.") from None
    if v <= 0:
        raise DBGardenError("La quantité doit être supérieure à 0.")
    return round(v, 3)


def norm_time(text) -> str:
    """« 5 », « 0:5 », « 00:05 », « 1h30 » -> « HH:MM » ; vide -> « 00:00 »."""
    t = str(text or "").strip().lower().replace("h", ":")
    if not t:
        return "00:00"
    m = re.fullmatch(r"(\d{1,2})(?::(\d{1,2}))?", t)
    if not m:
        raise DBGardenError("Temps de travail invalide (format HH:MM).")
    h, mi = int(m.group(1)), int(m.group(2) or 0)
    if ":" not in t:                      # « 5 » = 5 minutes
        h, mi = 0, h
    if mi > 59:
        raise DBGardenError("Les minutes doivent être entre 00 et 59.")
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
        raise DBGardenError("Date invalide.") from None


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

def fix_plantation_task_type(con: sqlite3.Connection) -> list[str]:
    """Le type de tâche « Plantation » devient « Planter » (un verbe, comme les autres types).

    Le type n°3 reste celui des tâches qui portent la date de plantation des séries : on le
    renomme. Un éventuel doublon « Planter » (type n°22, saisi à la main) est fusionné dedans.
    Idempotent : sans effet une fois la base corrigée. À appeler dans une transaction d'écriture
    (clés étrangères activées). Retourne les messages décrivant ce qui a été fait ou refusé.
    """
    row = con.execute("SELECT task_type_id FROM task_type WHERE type = 'Plantation' "
                      "COLLATE NOCASE").fetchone()
    if row is None:
        return []
    keep = row[0]
    dup = con.execute("SELECT task_type_id FROM task_type WHERE type = 'Planter' COLLATE NOCASE "
                      "AND task_type_id <> ?", (keep,)).fetchone()
    done = []
    if dup is not None:
        old = dup[0]
        linked = con.execute("SELECT COUNT(*) FROM task t JOIN planting_task pt USING (task_id) "
                             "WHERE t.task_type_id = ?", (old,)).fetchone()[0]
        if linked:
            # Fusionner fausserait les dates des séries : on ne touche à rien.
            return [f"« Plantation » non renommé : {linked} tâche(s) « Planter » sont liées à des "
                    "séries (fusion à faire à la main)."]
        con.execute("UPDATE task SET task_type_id = ? WHERE task_type_id = ?", (keep, old))
        con.execute("UPDATE OR IGNORE task_method SET task_type_id = ? WHERE task_type_id = ?",
                    (keep, old))
        con.execute("DELETE FROM task_type WHERE task_type_id = ?", (old,))   # méthodes en double : cascade
        done.append("type « Planter » en double fusionné")
    con.execute("UPDATE task_type SET type = 'Planter' WHERE task_type_id = ?", (keep,))
    done.append("type de tâche « Plantation » renommé « Planter »")
    return done


class Store:
    def __init__(self, path: str | Path = "", read_only: bool = False):
        self.path = Path(path).expanduser() if path else None
        self.read_only = read_only
        self._backed_up = False
        self._migrate_if_needed()

    def _migrate_if_needed(self) -> None:
        """Migre une base d'une version antérieure dès qu'elle devient active (sauvegarde d'abord).

        Version inconnue ou migration impossible (fichier protégé, base ouverte ailleurs) : sans
        effet, la base reste en lecture seule par sécurité.
        """
        if self.read_only or not self.available:
            return
        from monbeaujardin.core import schema
        step = schema.MIGRATIONS.get(self.schema_version)
        if step is None:
            return
        try:
            if not self._backed_up:
                self.backup("avant-migration")
                self._backed_up = True
            con = sqlite3.connect(self.path.as_posix(), timeout=10, isolation_level=None)
            try:
                con.execute("PRAGMA foreign_keys = OFF")
                con.execute("BEGIN IMMEDIATE")
                step(con)
                con.execute("COMMIT")
            except sqlite3.Error:
                con.execute("ROLLBACK")
                raise
            finally:
                con.close()
        except (sqlite3.Error, OSError):
            return    # lecture seule par sécurité : le statut explique la version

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
        self._migrate_if_needed()

    @staticmethod
    def check_file(path: str | Path) -> str:
        """Retourne « » si le fichier ressemble à une base DBGarden, sinon le motif du refus."""
        p = Path(path).expanduser()
        if not p.is_file():
            return "Fichier introuvable."
        try:
            with closing(sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True)) as con:
                names = {r[0] for r in con.execute("SELECT name FROM sqlite_master")}
        except sqlite3.Error:
            return "Ce fichier n'est pas une base SQLite lisible."
        missing = {"planting", "harvest", "crop", "family"} - names
        return f"Ce n'est pas une base DBGarden (tables manquantes : {', '.join(sorted(missing))})." \
            if missing else ""

    # -- connexions ---------------------------------------------------------
    @contextmanager
    def read(self):
        if not self.available:
            raise DBGardenError("Aucune base DBGarden sélectionnée.")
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
            raise DBGardenError("Aucune base DBGarden sélectionnée.")
        if not self.writable:
            raise DBGardenError(self.status or "Écriture impossible.")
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
            raise DBGardenError("Ce nom existe déjà." if "UNIQUE" in msg
                            else "Opération refusée : des données en dépendent.") from e
        except sqlite3.OperationalError as e:
            try:
                con.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise DBGardenError("La base est occupée par une autre application, "
                            "réessaie dans un instant." if "locked" in str(e) else str(e)) from e
        except BaseException:
            try:
                con.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        finally:
            con.close()

    # -- corrections de données ---------------------------------------------
    def apply_data_fixes(self) -> list[str]:
        """Corrections de données idempotentes, appliquées au démarrage sur la base ouverte.

        Ne fait rien (ni sauvegarde, ni écriture) quand la base est déjà à jour, en lecture seule
        ou d'un autre schéma. Retourne les messages des corrections effectuées."""
        if not self.writable:
            return []
        self._parcels()
        with self.read() as con:
            todo = con.execute("SELECT 1 FROM task_type WHERE type = 'Plantation' "
                               "COLLATE NOCASE").fetchone()
        if todo is None:
            return []
        with self.write() as con:
            return fix_plantation_task_type(con)

    # -- sauvegardes --------------------------------------------------------
    def backup(self, tag: str = "manuelle") -> Path:
        """Copie cohérente (API de sauvegarde SQLite, sûre même en mode WAL)."""
        if not self.available:
            raise DBGardenError("Aucune base DBGarden sélectionnée.")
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
                 "date": datetime.fromtimestamp(f.stat().st_mtime).strftime("%d-%m-%Y %H:%M")}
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

    def list_purchase_source(self) -> list[dict]:
        """Séries avec ce qu'il faut pour la liste d'achat (type, dates, plants, graines, fournisseur)."""
        sql = """
        SELECT planting_id, crop, variety, seed_company, planting_type, sowing_date, planting_date,
               plants_needed, plants_to_start, seeds_number
        FROM planting_view"""
        with self.read() as con:
            return [dict(r) for r in con.execute(sql)]

    def used_refs(self) -> dict[str, set[int]]:
        """Familles, espèces et variétés utilisées par au moins une série (clés : family, crop, variety)."""
        with self.read() as con:
            rows = con.execute(
                "SELECT DISTINCT v.variety_id, v.crop_id, c.family_id FROM planting p "
                "JOIN variety v USING (variety_id) JOIN crop c USING (crop_id)").fetchall()
        return {"variety": {r[0] for r in rows}, "crop": {r[1] for r in rows},
                "family": {r[2] for r in rows if r[2] is not None}}

    def list_crop_series(self, crop_id: int) -> list[dict]:
        """Séries existantes d'une espèce, avec leurs dates (semis, repiquage, plantation, récolte)."""
        sql = """
        SELECT pv.planting_id, pv.variety, pv.planting_type, pv.sowing_date, pv.planting_date,
               pv.beg_harvest_date, pv.end_harvest_date, pv.finished,
               (SELECT COALESCE(t.completed_date, t.assigned_date) FROM planting_task ptr
                  JOIN task t USING (task_id)
                  WHERE ptr.planting_id = pv.planting_id AND t.task_type_id = 27
                  ORDER BY t.task_id LIMIT 1) AS repot_date
        FROM planting_view pv WHERE pv.crop_id = ?
        ORDER BY pv.planting_date, pv.planting_id"""
        with self.read() as con:
            return [dict(r) for r in con.execute(sql, (crop_id,))]

    @staticmethod
    def _clean(ref: Ref, values: dict) -> dict:
        out = {}
        for f in ref.fields:
            v = values.get(f.key)
            if f.kind == "text":
                v = (v or "").strip()
                if not v and f.required:
                    raise DBGardenError(f"« {f.label} » est obligatoire.")
            elif f.kind == "color":
                v = v or "#000000"
                if not re.fullmatch(r"#[0-9a-fA-F]{6}", v):
                    raise DBGardenError("Couleur invalide.")
            elif f.kind == "bool":
                v = 1 if v else 0
            elif f.kind in ("int", "float"):
                if v in (None, ""):
                    if f.required:
                        raise DBGardenError(f"« {f.label} » est obligatoire.")
                    v = None
                else:
                    v = int(v) if f.kind == "int" else float(v)
                    if v < 0:
                        raise DBGardenError(f"« {f.label} » ne peut pas être négatif.")
            elif f.kind == "select":
                v = int(v) if v not in (None, "") else None
            out[f.key] = v
        return out

    def ref_save(self, name: str, values: dict, item_id: int | None = None,
                 parent_id: int | None = None) -> int:
        ref = REFS[name]
        data = self._clean(ref, values)
        with self.write() as con:
            if name == "variety":
                self._check_variety_name(con, data["variety"], item_id, parent_id)
            if item_id is None:
                cols = list(data) + ([ref.parent] if ref.parent else [])
                args = list(data.values()) + ([parent_id] if ref.parent else [])
                if ref.parent and parent_id is None:
                    raise DBGardenError("Choisis d'abord l'élément parent.")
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

    @staticmethod
    def _check_variety_name(con, variety: str, item_id: int | None, crop_id: int | None) -> None:
        """Refuse un nom déjà pris dans l'espèce (un doublon ancien reste modifiable)."""
        if item_id is not None:
            old = con.execute("SELECT variety, crop_id FROM variety WHERE variety_id=?",
                              (item_id,)).fetchone()
            if old is None or name_key(old[0]) == name_key(variety):
                return
            crop_id = old[1]
        for vid, other in con.execute(
                "SELECT variety_id, variety FROM variety WHERE crop_id=?", (crop_id,)):
            if vid != item_id and name_key(other) == name_key(variety):
                raise DBGardenError(f"La variété « {other} » existe déjà pour cette espèce.")

    def find_variety(self, crop_id: int, variety: str) -> int | None:
        """Variété de l'espèce portant ce nom (le nom exact est prioritaire)."""
        key = name_key(variety)
        matches = [r for r in self.ref_list("variety", crop_id) if name_key(r["variety"]) == key]
        matches.sort(key=lambda r: (r["variety"] != variety.strip(), r["variety_id"]))
        return matches[0]["variety_id"] if matches else None

    def merge_varieties(self, source_id: int, target_id: int) -> int:
        """Rattache les séries de ``source`` à ``target`` puis supprime ``source``."""
        if source_id == target_id:
            raise DBGardenError("Choisis deux variétés différentes.")
        with self.write() as con:
            sql = "SELECT crop_id, seed_company_id, is_default FROM variety WHERE variety_id=?"
            source = con.execute(sql, (source_id,)).fetchone()
            target = con.execute(sql, (target_id,)).fetchone()
            if source is None or target is None or source[0] != target[0]:
                raise DBGardenError("Les deux variétés doivent exister pour la même espèce.")
            moved = con.execute("UPDATE planting SET variety_id=? WHERE variety_id=?",
                                (target_id, source_id)).rowcount
            con.execute("UPDATE variety SET seed_company_id=COALESCE(seed_company_id, ?), "
                        "is_default=MAX(is_default, ?) WHERE variety_id=?",
                        (source[1], source[2], target_id))
            con.execute("DELETE FROM variety WHERE variety_id=?", (source_id,))
        return moved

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
            raise DBGardenError("Suppression impossible : " + ", ".join(
                f"{n} {lab}" for lab, n in blocking) + " en dépendent.")
        ref = REFS[name]
        with self.write() as con:
            con.execute(f"DELETE FROM {ref.table} WHERE {ref.pk}=?", (item_id,))

    # -- séries (lecture) ---------------------------------------------------
    def list_series(self, on_date: str | None = None, only_active: bool = False,
                    crop_id: int | None = None, include_ids: tuple[int, ...] = ()) -> list[dict]:
        """Séries du plan de culture (dates déduites des tâches, comme dans DBGarden)."""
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

    # -- plan de culture (lecture) -------------------------------------------
    def plan_years(self) -> list[int]:
        """Années recouvertes par au moins une série, du semis à la fin des récoltes."""
        self._parcels()
        with self.read() as con:
            rows = con.execute(
                "SELECT sowing_date, COALESCE(perennial_end, end_harvest_date) AS end_harvest_date "
                "FROM planting_view WHERE sowing_date IS NOT NULL AND end_harvest_date IS NOT NULL"
            ).fetchall()
        years: set[int] = set()
        for row in rows:
            try:
                first = datetime.strptime(row["sowing_date"][:10], "%Y-%m-%d").year
                last = datetime.strptime(row["end_harvest_date"][:10], "%Y-%m-%d").year
            except (ValueError, TypeError):
                continue
            years.update(range(first, last + 1))
        return sorted(years)

    def default_plan_year(self) -> int:
        """Année couvrant le plus de séries ; en cas d'égalité, la plus récente."""
        counts: dict[int, int] = {}
        for year in self.plan_years():
            counts[year] = len(self.list_plan(year))
        if not counts:
            return datetime.now().year
        maximum = max(counts.values())
        return max(year for year, count in counts.items() if count == maximum)

    def list_plan(self, year: int) -> list[dict]:
        self._parcels()
        sql = """
        SELECT pv.planting_id, pv.crop_id, pv.crop, pv.crop_color, pv.variety, pv.planting_type,
               pv.in_greenhouse, pv.sowing_date, pv.planting_date, pv.beg_harvest_date,
               pv.end_harvest_date, pv.perennial_end, pv.length, pv.rows, pv.finished, pv.family, pv.family_id,
               pv.seed_company, pv.keywords, pv.code, pv.dtt, pv.dtm, pv.harvest_window, pv.surface,
               pv.spacing_rows, pv.spacing_plants, pv.plants_needed, pv.plants_to_start,
               pv.yield_per_bed_meter, pv.unit, pv.average_price, pv.bed_revenue,
               (SELECT group_concat(l.name, ', ') FROM planting_location pl
                  JOIN location l USING (location_id) WHERE pl.planting_id = pv.planting_id) AS emplacements,
               (SELECT COUNT(*) FROM planting_note pn WHERE pn.planting_id = pv.planting_id) AS note_count,
               (SELECT group_concat(n.content, ' | ') FROM planting_note pn
                  JOIN note n USING (note_id) WHERE pn.planting_id = pv.planting_id) AS note_texts,
               (SELECT COALESCE(t.completed_date, t.assigned_date) FROM planting_task ptr
                  JOIN task t USING (task_id)
                  WHERE ptr.planting_id = pv.planting_id AND t.task_type_id = 27
                  ORDER BY t.task_id LIMIT 1) AS repot_date
        FROM planting_view pv
        WHERE COALESCE(pv.perennial_end, pv.end_harvest_date) >= :debut AND pv.sowing_date <= :fin
        ORDER BY pv.crop COLLATE NOCASE, pv.planting_date
        """
        with self.read() as con:
            return [dict(r) for r in con.execute(
                sql, {"debut": f"{int(year)}-01-01", "fin": f"{int(year)}-12-31"})]

    def get_planting(self, planting_id: int) -> dict | None:
        self._parcels()
        with self.read() as con:
            row = con.execute("""
                SELECT p.*, pv.sowing_date, pv.planting_date, pv.beg_harvest_date,
                       pv.end_harvest_date, pv.crop_id, pv.crop, pv.crop_color, pv.variety,
                       pv.family, pv.family_id, pv.seed_company
                FROM planting p
                LEFT JOIN planting_view pv USING (planting_id)
                LEFT JOIN variety v ON v.variety_id=p.variety_id
                LEFT JOIN crop c ON c.crop_id=v.crop_id
                WHERE p.planting_id=?""", (planting_id,)).fetchone()
            if row is None:
                return None
            out = dict(row)
            out["occupation_end"] = out.get("perennial_end") or out.get("end_harvest_date")

            sowing = con.execute("""
                SELECT t.task_id FROM planting_task pt JOIN task t USING (task_id)
                WHERE pt.planting_id=? AND t.task_type_id=2""", (planting_id,)).fetchone()
            planting = con.execute("""
                SELECT t.task_id, t.completed_date FROM planting_task pt JOIN task t USING (task_id)
                WHERE pt.planting_id=? AND t.task_type_id=? 
                ORDER BY t.task_id LIMIT 1""",
                (planting_id, 1 if out["planting_type"] == 1 else 3)).fetchone()
            out["sowing_task_id"] = sowing["task_id"] if sowing else None
            out["planting_task_id"] = planting["task_id"] if planting else None
            # Alias explicites pratiques pour l'interface.
            out["semis_task_id"] = out["sowing_task_id"]
            out["plantation_task_id"] = out["planting_task_id"]

            # Repiquage optionnel : tâche « Repiquer » (type 27) rattachée à la série.
            # Le délai n'est pas stocké : c'est l'écart entre le semis et cette tâche.
            repot = con.execute("""
                SELECT t.task_id, COALESCE(t.completed_date, t.assigned_date) AS d
                FROM planting_task pt JOIN task t USING (task_id)
                WHERE pt.planting_id=? AND t.task_type_id=27
                ORDER BY t.task_id LIMIT 1""", (planting_id,)).fetchone()
            out["repot_task_id"] = repot["task_id"] if repot else None
            out["repot_date"] = repot["d"] if repot else None
            out["repot_days"] = 0
            if repot and out.get("sowing_date") and out["planting_type"] == 2:
                try:
                    out["repot_days"] = max(0, (
                        datetime.strptime(str(repot["d"])[:10], "%Y-%m-%d")
                        - datetime.strptime(str(out["sowing_date"])[:10], "%Y-%m-%d")).days)
                except ValueError:
                    pass

            out["emplacements"] = [dict(r) for r in con.execute("""
                SELECT pl.location_id, l.name, pl.length
                FROM planting_location pl JOIN location l USING (location_id)
                WHERE pl.planting_id=? ORDER BY l.name""", (planting_id,))
            ]
            out["location_ids"] = [r["location_id"] for r in out["emplacements"]]
            out["keyword_ids"] = [r[0] for r in con.execute(
                "SELECT keyword_id FROM planting_keyword WHERE planting_id=? ORDER BY keyword_id",
                (planting_id,))
            ]
            out["notes"] = [dict(r) for r in con.execute("""
                SELECT n.note_id, n.content, n.date
                FROM planting_note pn JOIN note n USING (note_id)
                WHERE pn.planting_id=?
                ORDER BY n.date, n.note_id""", (planting_id,))
            ]
        return out

    def list_locations(self) -> list[dict]:
        with self.read() as con:
            rows = con.execute("""
                WITH RECURSIVE tree(location_id, name, parent_id, depth, path, root_id) AS (
                    SELECT location_id, name, parent_id, 0, name, location_id
                    FROM location WHERE parent_id IS NULL
                    UNION ALL
                    SELECT l.location_id, l.name, l.parent_id, t.depth+1,
                           t.path || ' › ' || l.name, t.root_id
                    FROM location l JOIN tree t ON l.parent_id=t.location_id
                )
                SELECT t.location_id, t.name, p.name AS parent_name, t.path, t.depth,
                       NOT EXISTS (SELECT 1 FROM location k WHERE k.parent_id=t.location_id) AS is_leaf
                FROM tree t LEFT JOIN location p ON p.location_id=t.parent_id
                ORDER BY t.root_id, t.path
            """).fetchall()
        return [dict(r) for r in rows]

    def planting_places(self) -> dict[int, list[tuple[str, str]]]:
        """planting_id → [(nom de la parcelle principale, nom de la planche)]."""
        with self.read() as con:
            rows = con.execute("""
                WITH RECURSIVE tree(location_id, name, root_name) AS (
                    SELECT location_id, name, name FROM location WHERE parent_id IS NULL
                    UNION ALL
                    SELECT l.location_id, l.name, t.root_name
                    FROM location l JOIN tree t ON l.parent_id=t.location_id
                )
                SELECT pl.planting_id, t.root_name, t.name
                FROM planting_location pl JOIN tree t USING (location_id)
            """).fetchall()
        places: dict[int, list[tuple[str, str]]] = {}
        for planting_id, parcel, bed in rows:
            places.setdefault(planting_id, []).append((parcel, bed))
        return places

    def _parcels(self) -> None:
        """Convertit à la première utilisation une base de l'ancien format."""
        with self.read() as con:
            old = parcel_store.needs_migration(con)
            columns = {r[1] for r in con.execute("PRAGMA table_info(planting)")}
        if old:
            with self.write() as con:
                if parcel_store.needs_migration(con):
                    parcel_store.migrate(con, date.today().year)
        if columns and "perennial_end" not in columns:
            with self.write() as con:       # date de fin des plantes pérennes (NULL : annuelle)
                con.execute("ALTER TABLE planting ADD COLUMN perennial_end TEXT")

    def location_rows(self, year: int | None = None) -> list[dict]:
        """Emplacements du plan d'une année (None : le plus récent)."""
        self._parcels()
        with self.read() as con:
            rows = con.execute("""
                WITH RECURSIVE plan AS (
                    SELECT l.location_id, l.name, l.parent_id, l.path_width, l.surface,
                           l.greenhouse, ly.bed_length, ly.bed_width
                    FROM location l JOIN location_year ly USING (location_id)
                    WHERE ly.year=?
                ), tree(location_id, name, parent_id, depth, path, root_id) AS (
                    SELECT location_id, name, parent_id, 0, name, location_id
                    FROM plan WHERE parent_id IS NULL
                    UNION ALL
                    SELECT l.location_id, l.name, l.parent_id, t.depth+1,
                           t.path || ' › ' || l.name, t.root_id
                    FROM plan l JOIN tree t ON l.parent_id=t.location_id
                )
                SELECT t.*, l.bed_length, l.bed_width, l.path_width, l.surface, l.greenhouse,
                       NOT EXISTS (SELECT 1 FROM plan k WHERE k.parent_id=t.location_id) AS is_leaf
                FROM tree t JOIN plan l USING (location_id)
                ORDER BY t.root_id, t.path
            """, (parcel_store.effective_year(con, year),)).fetchall()
        return [dict(row) for row in rows]

    def layout(self, year: int) -> dict:
        self._parcels()
        with self.read() as con:
            return parcel_store.load_layout(con, year)

    def plan_source_year(self, year: int) -> int:
        self._parcels()
        with self.read() as con:
            return parcel_store.effective_year(con, year)

    def preview_duplicate_plot(self, plot_id: int, source_year: int, target_year: int) -> dict:
        """Ce que ferait ``duplicate_plot`` (remplacements, retraits), sans rien modifier."""
        self._parcels()
        with self.read() as con:
            try:
                return parcel_store.duplicate_preview(con, plot_id, source_year, target_year)
            except ValueError as exc:
                raise DBGardenError(str(exc)) from None

    def duplicate_plot(self, plot_id: int, source_year: int, target_year: int) -> dict:
        """Copie une parcelle, ses sous-parcelles et leurs allées d'une année vers une autre (remplace l'existant)."""
        self._parcels()
        with self.write() as con:
            try:
                return parcel_store.duplicate_plot(con, plot_id, source_year, target_year)
            except ValueError as exc:
                raise DBGardenError(str(exc)) from None

    def save_layout(self, year: int, plot_id: int | None, elements: list[dict]) -> None:
        """Positions d'une parcelle, ou de la vue d'ensemble si `plot_id` est None."""
        self._parcels()
        with self.write() as con:
            year = parcel_store.ensure_year(con, year)
            if plot_id is None:
                parcel_store.save_global(con, year, elements)
            else:
                parcel_store.save_elements(con, year, plot_id, elements)

    def location_tree(self, year: int | None = None) -> list[dict]:
        from monbeaujardin.logic import parcel_logic
        return parcel_logic.build_tree(self.location_rows(year))

    def get_location(self, location_id: int, year: int | None = None) -> dict | None:
        rows = self.location_tree(year)
        location = next((dict(row) for row in rows
                         if int(row["location_id"]) == int(location_id)), None)
        if location is None:
            return None
        from monbeaujardin.logic import parcel_logic
        ids = {int(location_id), *parcel_logic.descendants(rows, location_id)}
        with self.read() as con:
            marks = ",".join("?" for _ in ids)
            usage = {
                "plantings": con.execute(
                    f"SELECT COUNT(DISTINCT planting_id) FROM planting_location "
                    f"WHERE location_id IN ({marks})", tuple(ids)).fetchone()[0],
                "tasks": con.execute(
                    f"SELECT COUNT(DISTINCT task_id) FROM location_task "
                    f"WHERE location_id IN ({marks})", tuple(ids)).fetchone()[0],
                "notes": con.execute(
                    f"SELECT COUNT(DISTINCT note_id) FROM location_note "
                    f"WHERE location_id IN ({marks})", tuple(ids)).fetchone()[0],
            }
            usage["series"] = usage["plantings"]
        location["usage"] = usage
        return location

    def location_occupations(self, year: int | None = None,
                             season: int | None = None) -> list[dict]:
        from monbeaujardin.logic import parcel_logic
        self._parcels()
        sql = """
            SELECT pl.planting_id, pl.location_id,
                   COALESCE(pl.length, pv.length) AS length,
                   pv.planting_date AS start, COALESCE(pv.perennial_end, pv.end_harvest_date) AS end,
                   pv.crop, pv.crop_color, pv.variety, pv.family_id, pv.family,
                   pv.family_color, pv.family_interval AS interval, pv.finished
            FROM planting_location pl
            JOIN planting_view pv USING (planting_id)
            ORDER BY pl.location_id, pv.planting_date, pl.planting_id
        """
        with self.read() as con:
            result = [dict(row) for row in con.execute(sql)]
        if year is None and season is None:
            return result
        if season is not None and year is None:
            raise DBGardenError("Une année est nécessaire pour filtrer par saison.")
        if season is not None:
            period = parcel_logic.season_range(int(year), int(season))
        else:
            period = (f"{int(year)}-01-01", f"{int(year)}-12-31")
        return [row for row in result if row["start"] and row["end"]
                and parcel_logic.overlaps((str(row["start"])[:10], str(row["end"])[:10]), period)]

    def plantings_to_place(self, year: int, season: int | None = None,
                           search: str = "", include_placed: bool = False) -> list[dict]:
        from monbeaujardin.logic import parcel_logic
        self._parcels()
        if season is not None:
            period = parcel_logic.season_range(year, season)
        else:
            period = (f"{int(year)}-01-01", f"{int(year)}-12-31")
        with self.read() as con:
            rows = [dict(row) for row in con.execute("""
                SELECT pv.planting_id, pv.crop, pv.crop_color, pv.variety, pv.family,
                       pv.family_id, pv.family_interval, pv.planting_date AS start,
                       COALESCE(pv.perennial_end, pv.end_harvest_date) AS end, pv.length, pv.finished,
                       COALESCE((SELECT SUM(pl.length) FROM planting_location pl
                                 WHERE pl.planting_id=pv.planting_id), 0) AS placed_length,
                       (SELECT group_concat(l.name, ', ') FROM planting_location pl
                        JOIN location l USING (location_id)
                        WHERE pl.planting_id=pv.planting_id) AS assigned_names
                FROM planting_view pv
                ORDER BY pv.crop COLLATE NOCASE, pv.planting_date, pv.planting_id
            """)]
            assignments = {}
            for row in con.execute("""
                    SELECT planting_id, location_id, length FROM planting_location
                    ORDER BY location_id"""):
                assignments.setdefault(int(row["planting_id"]), []).append(dict(row))
        normalized = unicodedata.normalize("NFKD", search.strip().casefold())
        normalized = "".join(c for c in normalized if not unicodedata.combining(c))
        result = []
        for row in rows:
            if row["start"] and row["end"]:
                if not parcel_logic.overlaps((str(row["start"])[:10], str(row["end"])[:10]), period):
                    continue
            row["start"] = str(row["start"])[:10] if row["start"] else None
            row["end"] = str(row["end"])[:10] if row["end"] else None
            row["assigned"] = assignments.get(int(row["planting_id"]), [])
            row["to_place"] = max(0.0, float(row.get("length") or 0) -
                                  float(row.get("placed_length") or 0))
            # Sans longueur ni planche, la série reste à placer (longueur à définir).
            row["no_length"] = not float(row.get("length") or 0) and not row["assigned"]
            if not include_placed and row["to_place"] <= 0 and not row["no_length"]:
                continue
            haystack = " ".join(str(row.get(key) or "") for key in ("crop", "variety", "family"))
            haystack = unicodedata.normalize("NFKD", haystack.casefold())
            haystack = "".join(c for c in haystack if not unicodedata.combining(c))
            if normalized and normalized not in haystack:
                continue
            result.append(row)
        return result

    def location_history(self, location_id: int) -> list[dict]:
        from monbeaujardin.logic import parcel_logic
        rows = self.location_tree()
        if int(location_id) not in {int(row["location_id"]) for row in rows}:
            return []
        ids = {int(location_id), *parcel_logic.descendants(rows, location_id)}
        marks = ",".join("?" for _ in ids)
        with self.read() as con:
            return [dict(row) for row in con.execute(f"""
                SELECT pl.planting_id, pv.crop, pv.variety, pv.family, pv.planting_date,
                       pv.end_harvest_date, l.name AS location_name
                FROM planting_location pl JOIN location l USING (location_id)
                JOIN planting_view pv USING (planting_id)
                WHERE pl.location_id IN ({marks})
                ORDER BY pv.planting_date DESC, pl.planting_id DESC
            """, tuple(ids))]

    @staticmethod
    def _location_value(value, label: str, kind: str):
        if value in (None, ""):
            return None
        try:
            parsed = int(value) if kind == "int" else float(value)
        except (TypeError, ValueError):
            raise DBGardenError(f"{label} invalide.") from None
        if kind == "int" and float(value) != parsed:
            raise DBGardenError(f"{label} invalide.")
        if parsed < 0:
            raise DBGardenError(f"{label} ne peut pas être négatif.")
        return parsed

    def create_locations(self, parent_ids: list[int | None], base_name: str, count: int,
                         bed_length: int | None, bed_width: float | None,
                         year: int | None = None) -> list[int]:
        from monbeaujardin.logic import parcel_logic
        names = parcel_logic.generate_names(base_name, count)
        length = self._location_value(bed_length, "Longueur", "float")
        width = self._location_value(bed_width, "Largeur", "float")
        parent_ids = list(dict.fromkeys(parent_ids))
        if not parent_ids:
            raise DBGardenError("Choisis au moins un emplacement parent.")
        ids: list[int] = []
        self._parcels()
        with self.write() as con:
            year = parcel_store.ensure_year(con, year)
            present = "SELECT 1 FROM location_year WHERE year=? AND location_id=?"
            for parent_id in parent_ids:
                if parent_id is not None and con.execute(present, (year, parent_id)).fetchone() is None:
                    raise DBGardenError("L'emplacement parent n'existe plus.")
                greenhouse = (con.execute("SELECT greenhouse FROM location WHERE location_id=?",
                                          (parent_id,)).fetchone()[0] if parent_id is not None else 0)
                for name in names:
                    known = [r[0] for r in con.execute(
                        "SELECT location_id FROM location WHERE name=? AND parent_id IS ?",
                        (name, parent_id))]
                    if any(con.execute(present, (year, i)).fetchone() for i in known):
                        raise DBGardenError(f"Ce nom existe déjà ici : « {name} ».")
                    # Un emplacement d'une autre année portant ce nom est repris (même historique).
                    new_id = known[0] if known else con.execute(
                        "INSERT INTO location (name, parent_id, greenhouse) VALUES (?,?,?)",
                        (name, parent_id, greenhouse)).lastrowid
                    con.execute("INSERT INTO location_year (year, location_id, bed_length, bed_width) "
                                "VALUES (?,?,?,?)", (year, new_id, length, width))
                    ids.append(new_id)
        return ids

    def save_location(self, values: dict, location_id: int, year: int | None = None) -> int:
        allowed = {"name", "bed_length", "bed_width", "path_width", "surface", "greenhouse"}
        data = {}
        for key in allowed.intersection(values):
            value = values[key]
            if key == "name":
                value = str(value or "").strip()
                if not value:
                    raise DBGardenError("« Nom » est obligatoire.")
            elif key == "greenhouse":
                value = 1 if value else 0
            else:
                value = self._location_value(value, {
                    "bed_length": "Longueur", "bed_width": "Largeur",
                    "path_width": "Largeur d'allée", "surface": "Surface",
                }[key], "int" if key == "path_width" else "float")
            data[key] = value
        if not data:
            return int(location_id)
        self._parcels()
        with self.write() as con:
            row = con.execute("SELECT parent_id FROM location WHERE location_id=?",
                              (location_id,)).fetchone()
            if row is None:
                raise DBGardenError("Cet emplacement n'existe plus.")
            if "name" in data and con.execute(
                    "SELECT 1 FROM location WHERE name=? AND parent_id IS ? AND location_id<>?",
                    (data["name"], row["parent_id"], location_id)).fetchone():
                raise DBGardenError(f"Ce nom existe déjà ici : « {data['name']} ».")
            size = {k: data.pop(k) for k in ("bed_length", "bed_width") if k in data}
            for table, values, extra, args in (
                    ("location", data, "", ()),
                    ("location_year", size, " AND year=?",
                     (parcel_store.ensure_year(con, year),) if size else ())):
                if values:
                    con.execute(f"UPDATE {table} SET {','.join(f'{k}=?' for k in values)} "
                                f"WHERE location_id=?{extra}", (*values.values(), location_id, *args))
        return int(location_id)

    def duplicate_location(self, location_id: int, year: int | None = None) -> int:
        self._parcels()
        with self.write() as con:
            year = parcel_store.ensure_year(con, year)
            sql = ("SELECT l.*, ly.bed_length, ly.bed_width FROM location l "
                   "JOIN location_year ly USING (location_id) WHERE ly.year=? AND ")
            source = con.execute(sql + "l.location_id=?", (year, location_id)).fetchone()
            if source is None:
                raise DBGardenError("Cet emplacement n'existe plus.")
            existing = {r[0] for r in con.execute(
                "SELECT name FROM location WHERE parent_id IS ?", (source["parent_id"],))}
            base, name, number = f"{source['name']} (copie)", f"{source['name']} (copie)", 2
            while name in existing:
                name = f"{base[:-1]} {number})"
                number += 1

            def copy(row, name, parent_id) -> int:
                new_id = con.execute(
                    "INSERT INTO location(name,path_width,surface,parent_id,greenhouse) "
                    "VALUES(?,?,?,?,?)", (name, row["path_width"], row["surface"], parent_id,
                                          row["greenhouse"])).lastrowid
                con.execute("INSERT INTO location_year (year, location_id, bed_length, bed_width) "
                            "VALUES (?,?,?,?)", (year, new_id, row["bed_length"], row["bed_width"]))
                for child in con.execute(sql + "l.parent_id=? ORDER BY l.location_id",
                                         (year, row["location_id"])).fetchall():
                    copy(child, child["name"], new_id)
                return new_id

            return copy(source, name, source["parent_id"])

    def move_location(self, location_id: int, new_parent_id: int | None) -> None:
        from monbeaujardin.logic import parcel_logic
        rows = self.location_tree()
        if int(location_id) not in {int(row["location_id"]) for row in rows}:
            raise DBGardenError("Cet emplacement n'existe plus.")
        if new_parent_id is not None and int(new_parent_id) in {
                int(location_id), *parcel_logic.descendants(rows, location_id)}:
            raise DBGardenError("Un emplacement ne peut pas être déplacé sous lui-même.")
        with self.write() as con:
            row = con.execute("SELECT name FROM location WHERE location_id=?",
                              (location_id,)).fetchone()
            if new_parent_id is not None and con.execute(
                    "SELECT 1 FROM location WHERE location_id=?", (new_parent_id,)).fetchone() is None:
                raise DBGardenError("Le nouvel emplacement parent n'existe plus.")
            if con.execute("SELECT 1 FROM location WHERE name=? AND parent_id IS ? AND location_id<>?",
                           (row["name"], new_parent_id, location_id)).fetchone():
                raise DBGardenError(f"Ce nom existe déjà ici : « {row['name']} ».")
            con.execute("UPDATE location SET parent_id=? WHERE location_id=?",
                        (new_parent_id, location_id))

    def location_delete_impact(self, location_id: int, year: int | None = None) -> dict:
        from monbeaujardin.logic import parcel_logic
        rows = self.location_tree(year)
        if int(location_id) not in {int(row["location_id"]) for row in rows}:
            raise DBGardenError("Cet emplacement n'existe plus.")
        ids = {int(location_id), *parcel_logic.descendants(rows, location_id)}
        marks = ",".join("?" for _ in ids)
        with self.read() as con:
            return {
                "locations": len(ids),
                "plantings": con.execute(
                    f"SELECT COUNT(DISTINCT planting_id) FROM planting_location WHERE location_id IN ({marks})",
                    tuple(ids)).fetchone()[0],
                "tasks": con.execute(
                    f"SELECT COUNT(DISTINCT task_id) FROM location_task WHERE location_id IN ({marks})",
                    tuple(ids)).fetchone()[0],
                "notes": con.execute(
                    f"SELECT COUNT(DISTINCT note_id) FROM location_note WHERE location_id IN ({marks})",
                    tuple(ids)).fetchone()[0],
            }

    def delete_location(self, location_id: int, year: int | None = None) -> None:
        from monbeaujardin.logic import parcel_logic
        rows = self.location_tree(year)
        if int(location_id) not in {int(row["location_id"]) for row in rows}:
            raise DBGardenError("Cet emplacement n'existe plus.")
        ids = {int(location_id), *parcel_logic.descendants(rows, location_id)}
        if year is not None:
            marks = ",".join("?" for _ in ids)
            with self.read() as con:
                keeps = con.execute(
                    f"SELECT pv.crop, pv.perennial_end FROM planting_view pv "
                    f"JOIN planting_location pl USING (planting_id) "
                    f"WHERE pl.location_id IN ({marks}) AND pv.perennial_end >= ? "
                    f"AND pv.planting_date <= ?", (*ids, f"{int(year)}-01-01",
                                                   f"{int(year)}-12-31")).fetchone()
            if keeps:
                raise DBGardenError(
                    f"Cet emplacement porte une plante pérenne ({keeps['crop']}, jusqu'au "
                    f"{str(keeps['perennial_end'])[:10]}) : change d'abord sa date de fin.")
        with self.write() as con:
            parcel_store.remove(con, parcel_store.ensure_year(con, year), ids)
            con.execute("""
                DELETE FROM task WHERE NOT EXISTS (
                    SELECT 1 FROM location_task WHERE location_task.task_id=task.task_id
                ) AND NOT EXISTS (
                    SELECT 1 FROM planting_task WHERE planting_task.task_id=task.task_id
                )
            """)

    def assign_planting(self, planting_id: int, location_id: int,
                        following: bool = False) -> list[dict]:
        from monbeaujardin.logic import parcel_logic
        planting = self.get_planting(planting_id)
        if planting is None:
            raise DBGardenError("Cette série n'existe plus.")
        start, end = planting.get("planting_date"), planting.get("occupation_end")
        if not start or not end:
            raise DBGardenError("Cette série n'a pas de dates : impossible de la placer.")
        existing = [{"location_id": row["location_id"], "length": row["length"]}
                    for row in planting["emplacements"]]
        rows = self.location_tree(int(str(start)[:4]))
        occupations = self.location_occupations()
        placements = parcel_logic.distribute(
            rows, occupations,
            {"planting_id": planting_id, "length": planting["length"],
             "start": str(start)[:10], "end": str(end)[:10], "existing": existing},
            location_id, following)
        with self.write() as con:
            for item in placements:
                con.execute("""
                    INSERT INTO planting_location(planting_id,location_id,length)
                    VALUES(?,?,?)
                    ON CONFLICT(planting_id,location_id) DO UPDATE SET length=excluded.length
                """, (planting_id, item["location_id"], item["length"]))
        return placements

    def unassign_planting(self, planting_id: int, location_id: int | None = None) -> None:
        with self.write() as con:
            if location_id is None:
                con.execute("DELETE FROM planting_location WHERE planting_id=?", (planting_id,))
                return
            from monbeaujardin.logic import parcel_logic
            rows = self.location_tree()
            ids = {int(location_id), *parcel_logic.descendants(rows, location_id)}
            marks = ",".join("?" for _ in ids)
            con.execute(f"DELETE FROM planting_location WHERE planting_id=? AND location_id IN ({marks})",
                        (planting_id, *ids))

    def location_alerts(self, year: int, season: int | None = None) -> dict:
        from monbeaujardin.logic import parcel_logic
        rows = self.location_tree()
        all_occupations = self.location_occupations()
        visible = self.location_occupations(year, season)
        current_ids = {int(row["planting_id"]) for row in visible}
        capacity = parcel_logic.capacity_conflicts(rows, visible)
        rotation = [alert for alert in parcel_logic.rotation_conflicts(rows, all_occupations)
                    if int(alert["planting_id"]) in current_ids]
        return {"capacity": capacity, "rotation": rotation}

    def alerts_for_planting(self, values: dict, planting_id: int | None = None) -> list[str]:
        from monbeaujardin.logic import dates, parcel_logic
        from monbeaujardin.views.ui_kit import fr_num
        rows = self.location_tree()
        occupations = self.location_occupations()
        start, end = values.get("planting_date"), values.get("perennial_end") or values.get("end_harvest_date")
        if not start or not end:
            return []
        family_id = values.get("family_id")
        if family_id not in (None, ""):
            family_id = int(family_id)
        family, interval = "", 0
        if family_id not in (None, ""):
            with self.read() as con:
                row = con.execute("SELECT family, interval FROM family WHERE family_id=?",
                                  (family_id,)).fetchone()
            if row:
                family, interval = row["family"], int(row["interval"] or 0)
        for key in ("location_ids", "locations"):
            if key in values:
                selected = values[key]
                break
        else:
            selected = []
        location_ids = [int(x["location_id"] if isinstance(x, dict) else x) for x in selected]
        length = float(values.get("length") or 0)
        messages = []
        for location_id in location_ids:
            for previous in occupations:
                if (int(previous["planting_id"]) == planting_id or
                        previous.get("family_id") != family_id or not previous.get("start") or
                        not previous.get("end") or not parcel_logic.linked(
                            rows, location_id, int(previous["location_id"]))):
                    continue
                if (str(previous["start"]) < str(start) and interval > 0 and
                        0 <= int(str(start)[:4]) - int(str(previous["start"])[:4]) < interval):
                    location = next((r["name"] for r in rows
                                     if int(r["location_id"]) == int(previous["location_id"])), "")
                    messages.append(f"« {family} : déjà cultivée sur {location} en "
                                    f"{str(previous['start'])[:4]} (rotation de {interval} ans). »")
            row = next((r for r in rows if int(r["location_id"]) == location_id), None)
            if row and row.get("bed_length") is not None:
                available = parcel_logic.free_length(rows, occupations, location_id,
                                                     str(start), str(end), planting_id)
                if length > float(available):
                    total = length + (float(row["bed_length"]) - available)
                    messages.append(f"« {row['name']} : {fr_num(total, 1)} m prévus pour "
                                    f"{fr_num(row['bed_length'], 1)} m de planche autour du "
                                    f"{dates.to_display(start)}. »")
        return list(dict.fromkeys(messages))

    # -- valeurs de vente proposées pour une nouvelle série ----------------------
    def last_sale_defaults(self, variety_id: int | None, crop_id: int | None) -> dict | None:
        """Unité, prix et rendement de la dernière série connue, pour préremplir une nouvelle série.

        - on part de la série de la même variété qui a prix ET rendement (sinon prix OU rendement),
          la plus récente d'abord (date de plantation) ; à défaut, de la même espèce (autre variété) ;
        - l'unité est celle de cette série (prix et rendement s'expriment dans l'unité de la série) ;
        - une valeur manquante est complétée par une autre série **de la même unité** seulement :
          un rendement en kg/m ne se recopie jamais sur une série en g.
        Retourne None si aucune série n'a de prix ni de rendement."""
        def positive(x) -> bool:
            return isinstance(x, (int, float)) and 0 < x < float("inf")

        select = """
            SELECT p.unit_id, p.average_price, p.yield_per_bed_meter, v.variety, v.variety_id,
                   (SELECT pv.planting_date FROM planting_view pv
                     WHERE pv.planting_id = p.planting_id) AS pdate
            FROM planting p JOIN variety v ON v.variety_id = p.variety_id
            WHERE {where}
              AND (COALESCE(p.average_price, 0) > 0 OR COALESCE(p.yield_per_bed_meter, 0) > 0)
            ORDER BY (COALESCE(p.average_price, 0) > 0 AND COALESCE(p.yield_per_bed_meter, 0) > 0) DESC,
                     pdate IS NULL, pdate DESC, p.planting_id DESC"""
        with self.read() as con:
            mine = ([dict(r) for r in con.execute(select.format(where="v.variety_id = ?"),
                                                   (variety_id,))] if variety_id is not None else [])
            crop = ([dict(r) for r in con.execute(select.format(where="v.crop_id = ? AND v.variety_id != ?"),
                                                   (crop_id, variety_id if variety_id is not None else -1))]
                    if crop_id is not None else [])
        pool = mine + crop
        if not pool:
            return None
        base = pool[0]

        def source(row: dict) -> dict:
            year = int(row["pdate"][:4]) if row["pdate"] else None
            return {"variety": row["variety"], "year": year, "same_variety": row["variety_id"] == variety_id}

        out = {"unit_id": base["unit_id"], "average_price": 0.0, "yield_per_bed_meter": 0.0,
               "price_source": None, "yield_source": None}
        for column, key, src in (("average_price", "average_price", "price_source"),
                                 ("yield_per_bed_meter", "yield_per_bed_meter", "yield_source")):
            donor = next((r for r in pool if r["unit_id"] == base["unit_id"] and positive(r[column])), None)
            if donor:
                out[key], out[src] = float(donor[column]), source(donor)
        return out

    def last_culture_defaults(self, variety_id: int | None, crop_id: int | None,
                              planting_type: int | None = None,
                              in_greenhouse: bool | None = None) -> dict | None:
        """Calendrier et implantation de la dernière série connue, pour préremplir une nouvelle série.

        Même règle que `last_sale_defaults` (variété avant espèce ; série complète d'abord, puis la
        plus récente) : « complète » = jours jusqu'à récolte, fenêtre de récolte et espacement renseignés.
        `planting_type` / `in_greenhouse` : ne regarder que les séries de ce type ou de ce mode (quand
        l'utilisateur les a choisis). Les durées et espacements manquants ne sont complétés que par une
        série de **même type et de même mode** : un semis direct ne prête pas ses jours à un plant."""
        def positive(x) -> bool:
            return isinstance(x, (int, float)) and 0 < x < float("inf")

        flt, args = "", []
        if planting_type is not None:
            flt += " AND p.planting_type = ?"
            args.append(int(planting_type))
        if in_greenhouse is not None:
            flt += " AND COALESCE(p.in_greenhouse, 0) = ?"
            args.append(1 if in_greenhouse else 0)
        select = """
            SELECT p.planting_type, COALESCE(p.in_greenhouse, 0) AS in_greenhouse, p.dtt, p.dtm,
                   p.harvest_window, p.rows, p.spacing_plants, p.spacing_rows,
                   p.estimated_gh_loss, p.seeds_per_hole, v.variety, v.variety_id,
                   (SELECT pv.planting_date FROM planting_view pv
                     WHERE pv.planting_id = p.planting_id) AS pdate
            FROM planting p JOIN variety v ON v.variety_id = p.variety_id
            WHERE {where}""" + flt + """
              AND (COALESCE(p.dtm, 0) > 0 OR COALESCE(p.harvest_window, 0) > 0
                   OR COALESCE(p.spacing_plants, 0) > 0)
            ORDER BY (COALESCE(p.dtm, 0) > 0 AND COALESCE(p.harvest_window, 0) > 0
                      AND COALESCE(p.spacing_plants, 0) > 0) DESC,
                     pdate IS NULL, pdate DESC, p.planting_id DESC"""
        with self.read() as con:
            mine = ([dict(r) for r in con.execute(select.format(where="v.variety_id = ?"),
                                                   (variety_id, *args))] if variety_id is not None else [])
            crop = ([dict(r) for r in con.execute(select.format(where="v.crop_id = ? AND v.variety_id != ?"),
                                                   (crop_id, variety_id if variety_id is not None else -1, *args))]
                    if crop_id is not None else [])
        pool = mine + crop
        if not pool:
            return None
        base = pool[0]

        def source(row: dict) -> dict:
            year = int(row["pdate"][:4]) if row["pdate"] else None
            return {"variety": row["variety"], "year": year, "same_variety": row["variety_id"] == variety_id}

        def whole(x) -> int:
            return int(x) if positive(x) else 0

        out = {"planting_type": int(base["planting_type"]), "in_greenhouse": bool(base["in_greenhouse"]),
               "dtt": whole(base["dtt"]), "dtm": whole(base["dtm"]),
               "harvest_window": whole(base["harvest_window"]),
               "rows": max(1, whole(base["rows"])), "spacing_plants": whole(base["spacing_plants"]),
               "spacing_rows": whole(base["spacing_rows"]), "estimated_gh_loss": whole(base["estimated_gh_loss"]),
               "seeds_per_hole": max(1, whole(base["seeds_per_hole"])),
               "source": source(base), "completed": {}}
        for field in ("dtm", "harvest_window", "spacing_plants"):
            if out[field]:
                continue
            donor = next((r for r in pool if r["planting_type"] == base["planting_type"]
                          and r["in_greenhouse"] == base["in_greenhouse"] and positive(r[field])), None)
            if donor:
                out[field] = whole(donor[field])
                out["completed"][field] = source(donor)
        return out

    # -- prix de vente d'une variété (page Analyses) -------------------------
    def _price_plantings(self, con, crop: str, variety: str, basis: str,
                         year: int | None = None) -> list[dict]:
        """Séries d'une variété vendues à la masse (kg ou g) : seules celles-ci ont un prix en €/kg.
        `year` : année de la date de plantation (les séries sans date n'y figurent pas)."""
        if basis not in PRICE_BASES:
            raise DBGardenError("Base de prix inconnue.")
        marks = ",".join("?" * len(MASS_UNITS))
        out = []
        for r in con.execute(f"""
            SELECT p.planting_id, p.average_price, u.abbreviation AS unit,
                   (SELECT substr(pv.planting_date, 1, 4) FROM planting_view pv
                     WHERE pv.planting_id = p.planting_id) AS year
            FROM planting p
            JOIN variety v ON v.variety_id = p.variety_id
            JOIN crop cr   ON cr.crop_id   = v.crop_id
            JOIN unit u    ON u.unit_id    = p.unit_id
            WHERE cr.crop = ? AND v.variety = ? AND u.abbreviation IN ({marks})
            ORDER BY year, p.planting_id""", (crop, variety, *MASS_UNITS)):
            y = int(r["year"]) if r["year"] else None
            if year is not None and y != year:
                continue
            price = r["average_price"]
            out.append({"planting_id": r["planting_id"], "year": y, "unit": r["unit"],
                        "price_db": price,
                        "price_kg": round(price * price_multiplier(r["unit"], basis), 4)
                        if price else None})
        return out

    def variety_price_plantings(self, crop: str, variety: str, basis: str = "base") -> list[dict]:
        """Séries concernées par un changement de prix (lecture), avec leur prix actuel en €/kg."""
        with self.read() as con:
            return self._price_plantings(con, crop, variety, basis)

    def set_variety_price(self, crop: str, variety: str, price_kg: float, basis: str = "base",
                          year: int | None = None) -> int:
        """Fixe le prix (en €/kg) des séries d'une variété, toutes ou d'une seule année.
        Retourne le nombre de séries modifiées. Le prix est reconverti dans l'unité de chaque série
        (avec la base « par unité de la plantation », un prix en g vaut le prix au kg ÷ 1000)."""
        try:
            price = float(price_kg)
        except (TypeError, ValueError):
            raise DBGardenError("Prix invalide.") from None
        if not price > 0 or price == float("inf"):
            raise DBGardenError("Le prix doit être supérieur à 0.")
        with self.write() as con:
            rows = self._price_plantings(con, crop, variety, basis, year)
            if not rows:
                raise DBGardenError("Aucune série vendue au kg ou au g pour cette variété"
                                + (f" en {year}." if year is not None else "."))
            for r in rows:
                con.execute("UPDATE planting SET average_price = ? WHERE planting_id = ?",
                            (round(price / price_multiplier(r["unit"], basis), 6), r["planting_id"]))
        return len(rows)

    # -- plan de culture (écriture) -----------------------------------------
    def save_planting(self, values: dict, planting_id: int | None = None) -> int:
        from monbeaujardin.logic import plan_logic
        self._parcels()

        data = dict(values)
        if "planting_date" not in data:
            data["planting_date"] = data.get("date")
        data["dtt"] = int(data.get("dtt", 0) or 0)
        data["dtm"] = int(data.get("dtm", 0) or 0)
        data["harvest_window"] = int(data.get("harvest_window", 0) or 0)
        data["length"] = float(data.get("length", 0) or 0)
        data["rows"] = int(data.get("rows", 1) or 1)
        data["spacing_plants"] = int(data.get("spacing_plants", 0) or 0)
        data["spacing_rows"] = int(data.get("spacing_rows", 0) or 0)
        data["estimated_gh_loss"] = int(data.get("estimated_gh_loss", 0) or 0)
        data["seeds_per_hole"] = int(data.get("seeds_per_hole", 0) or 0)
        data["planting_type"] = int(data["planting_type"])
        data["in_greenhouse"] = 1 if data.get("in_greenhouse") else 0
        data["repot_days"] = int(float(data.get("repot_days") or 0)) if data["planting_type"] == 2 else 0
        plan_logic.validate_planting(data)
        quantities = plan_logic.compute_quantities(
            data["length"], data["rows"], data["spacing_plants"],
            data["estimated_gh_loss"], data["seeds_per_hole"], data["planting_type"])

        planting_columns = {
            "variety_id": int(data["variety_id"]),
            "unit_id": int(data["unit_id"]) if data.get("unit_id") not in (None, "") else None,
            "yield_per_bed_meter": float(data["yield_per_bed_meter"]) if data.get("yield_per_bed_meter") not in (None, "") else None,
            "average_price": float(data["average_price"]) if data.get("average_price") not in (None, "") else None,
        }
        planting_columns.update({
            "planting_type": data["planting_type"],
            "in_greenhouse": data["in_greenhouse"],
            "dtt": data["dtt"] if data["planting_type"] == 2 else 0,
            "dtm": data["dtm"],
            "harvest_window": data["harvest_window"],
            "length": data["length"],
            "rows": data["rows"],
            "spacing_plants": data["spacing_plants"],
            "spacing_rows": data["spacing_rows"],
            "plants_needed": quantities["plants_needed"],
            "plants_to_start": quantities["plants_to_start"],
            "estimated_gh_loss": data["estimated_gh_loss"],
            "seeds_per_hole": data["seeds_per_hole"],
            "seeds_number": quantities["seeds_number"],
        })
        if planting_id is not None and "finished" in data:
            planting_columns["finished"] = data["finished"]
        planting_columns["perennial_end"] = (
            str(data["perennial_end"])[:10] if data.get("perennial_end") else None)

        def add_tasks(con, pid: int, planting_type: int) -> None:
            planting_date = data["planting_date"]
            if planting_type == 1:
                cur = con.execute(
                    "INSERT INTO task (assigned_date, task_type_id, labor_time) VALUES (?,?,?)",
                    (planting_date, 1, "00:00"))
                con.execute("INSERT INTO planting_task (planting_id, task_id) VALUES (?,?)",
                            (pid, cur.lastrowid))
            elif planting_type == 2:
                sowing_date = plan_logic.compute_dates(
                    2, planting_date, data["dtt"], data["dtm"], data["harvest_window"])["sowing"]
                sowing = con.execute(
                    "INSERT INTO task (assigned_date, task_type_id, labor_time) VALUES (?,?,?)",
                    (sowing_date, 2, "00:00"))
                sowing_id = sowing.lastrowid
                con.execute("INSERT INTO planting_task (planting_id, task_id) VALUES (?,?)",
                            (pid, sowing_id))
                planting_task = con.execute(
                    "INSERT INTO task (assigned_date, task_type_id, link_task_id, link_days, labor_time) "
                    "VALUES (?,?,?,?,?)",
                    (planting_date, 3, sowing_id, data["dtt"], "00:00"))
                con.execute("INSERT INTO planting_task (planting_id, task_id) VALUES (?,?)",
                            (pid, planting_task.lastrowid))
            else:
                cur = con.execute(
                    "INSERT INTO task (assigned_date, task_type_id, labor_time) VALUES (?,?,?)",
                    (planting_date, 3, "00:00"))
                con.execute("INSERT INTO planting_task (planting_id, task_id) VALUES (?,?)",
                            (pid, cur.lastrowid))

        def sync_repotting(con, pid: int) -> None:
            """Crée / décale / supprime la tâche optionnelle « Repiquer » (type 27)."""
            existing = con.execute("""
                SELECT t.task_id, t.completed_date FROM planting_task pt JOIN task t USING (task_id)
                WHERE pt.planting_id=? AND t.task_type_id=27 ORDER BY t.task_id""",
                                   (pid,)).fetchall()
            days = data["repot_days"] if data["planting_type"] == 2 else 0
            if days <= 0:
                for row in existing:
                    shared = con.execute(
                        "SELECT 1 FROM planting_task WHERE task_id=? AND planting_id<>? LIMIT 1",
                        (row["task_id"], pid)).fetchone()
                    if shared is None:
                        con.execute("DELETE FROM task WHERE task_id=?", (row["task_id"],))
                return
            sowing = con.execute("""
                SELECT t.task_id, t.assigned_date FROM planting_task pt JOIN task t USING (task_id)
                WHERE pt.planting_id=? AND t.task_type_id=2 ORDER BY t.task_id LIMIT 1""",
                                 (pid,)).fetchone()
            if sowing is None:
                return
            repot_date = plan_logic.add_days(sowing["assigned_date"], days)
            if existing:
                # Un repiquage déjà réalisé garde sa date réelle.
                if existing[0]["completed_date"] is None:
                    con.execute("UPDATE task SET assigned_date=?, link_task_id=?, link_days=? "
                                "WHERE task_id=?",
                                (repot_date, sowing["task_id"], days, existing[0]["task_id"]))
                for extra in existing[1:]:
                    con.execute("DELETE FROM task WHERE task_id=?", (extra["task_id"],))
            else:
                cur = con.execute(
                    "INSERT INTO task (assigned_date, task_type_id, link_task_id, link_days, "
                    "labor_time) VALUES (?,?,?,?,?)",
                    (repot_date, 27, sowing["task_id"], days, "00:00"))
                con.execute("INSERT INTO planting_task (planting_id, task_id) VALUES (?,?)",
                            (pid, cur.lastrowid))

        with self.write() as con:
            if planting_id is None:
                cols = list(planting_columns)
                cur = con.execute(
                    f"INSERT INTO planting ({','.join(cols)}) VALUES ({','.join('?' for _ in cols)})",
                    [planting_columns[c] for c in cols])
                pid = cur.lastrowid
                add_tasks(con, pid, data["planting_type"])
            else:
                pid = planting_id
                exists = con.execute("SELECT planting_id FROM planting WHERE planting_id=?", (pid,)).fetchone()
                if exists is None:
                    raise DBGardenError("Cette série n'existe plus.")
                old_type = con.execute(
                    "SELECT planting_type FROM planting WHERE planting_id=?", (pid,)).fetchone()[0]
                cols = [c for c in planting_columns if c != "finished"] or []
                con.execute(
                    f"UPDATE planting SET {','.join(f'{c}=?' for c in cols)} WHERE planting_id=?",
                    [planting_columns[c] for c in cols] + [pid])
                if "finished" in planting_columns:
                    con.execute("UPDATE planting SET finished=? WHERE planting_id=?",
                                (planting_columns["finished"], pid))

                if old_type != data["planting_type"]:
                    anchors = con.execute("""
                        SELECT t.task_id, t.completed_date FROM planting_task pt
                        JOIN task t USING (task_id)
                        WHERE pt.planting_id=? AND t.task_type_id IN (1,2,3)
                    """, (pid,)).fetchall()
                    if any(r["completed_date"] is not None for r in anchors):
                        raise DBGardenError("Cette série a déjà une tâche réalisée : change de type impossible.")
                    for anchor in anchors:
                        tid = anchor["task_id"]
                        other = con.execute(
                            "SELECT 1 FROM planting_task WHERE task_id=? AND planting_id<>? LIMIT 1",
                            (tid, pid)).fetchone()
                        if other is None:
                            con.execute("DELETE FROM task WHERE task_id=?", (tid,))
                    add_tasks(con, pid, data["planting_type"])
                else:
                    if data["planting_type"] == 1:
                        con.execute("""
                            UPDATE task SET assigned_date=?,
                                completed_date=CASE WHEN completed_date IS NULL THEN NULL ELSE ? END
                            WHERE task_id=(
                                SELECT pt.task_id FROM planting_task pt JOIN task t USING(task_id)
                                WHERE pt.planting_id=? AND t.task_type_id=1 LIMIT 1)
                        """, (data["planting_date"], data["planting_date"], pid))
                    elif data["planting_type"] == 3:
                        con.execute("""
                            UPDATE task SET assigned_date=?,
                                completed_date=CASE WHEN completed_date IS NULL THEN NULL ELSE ? END
                            WHERE task_id=(
                                SELECT pt.task_id FROM planting_task pt JOIN task t USING(task_id)
                                WHERE pt.planting_id=? AND t.task_type_id=3 LIMIT 1)
                        """, (data["planting_date"], data["planting_date"], pid))
                    else:
                        sowing_date = plan_logic.compute_dates(
                            2, data["planting_date"], data["dtt"],
                            data["dtm"], data["harvest_window"])["sowing"]
                        con.execute("""
                            UPDATE task SET assigned_date=? WHERE task_id=(
                                SELECT pt.task_id FROM planting_task pt JOIN task t USING(task_id)
                                WHERE pt.planting_id=? AND t.task_type_id=2 LIMIT 1)
                        """, (sowing_date, pid))
                        con.execute("""
                            UPDATE task SET assigned_date=?,
                                completed_date=CASE WHEN completed_date IS NULL THEN NULL ELSE ? END,
                                link_days=? WHERE task_id=(
                                SELECT pt.task_id FROM planting_task pt JOIN task t USING(task_id)
                                WHERE pt.planting_id=? AND t.task_type_id=3 LIMIT 1)
                        """, (data["planting_date"], data["planting_date"],
                              data["dtt"], pid))

            sync_repotting(con, pid)

            locations = data.get("locations")
            if locations is None:
                locations = data.get("location_ids", [])
            normalized_locations = []
            for item in locations:
                if isinstance(item, dict):
                    normalized_locations.append(item)
                elif item not in (None, ""):
                    normalized_locations.append({"location_id": int(item),
                                                 "length": float(data["length"] or 0)})
            current_location_ids = {int(x["location_id"]) for x in normalized_locations}
            con.execute("DELETE FROM planting_location WHERE planting_id=? "
                        "AND location_id NOT IN (" +
                        ",".join("?" for _ in current_location_ids) + ")",
                        (pid, *current_location_ids)) if current_location_ids else \
                con.execute("DELETE FROM planting_location WHERE planting_id=?", (pid,))
            for item in normalized_locations:
                con.execute(
                    "INSERT OR REPLACE INTO planting_location (planting_id, location_id, length) "
                    "VALUES (?,?,?)",
                    (pid, int(item["location_id"]), float(item.get("length", data["length"] or 0))))

            keyword_ids = data.get("keyword_ids", data.get("keywords", []))
            if isinstance(keyword_ids, int):
                keyword_ids = [keyword_ids]
            keyword_ids = [int(x) for x in keyword_ids if x not in (None, "")]
            current_keywords = set(keyword_ids)
            con.execute("DELETE FROM planting_keyword WHERE planting_id=? "
                        "AND keyword_id NOT IN (" +
                        ",".join("?" for _ in current_keywords) + ")",
                        (pid, *current_keywords)) if current_keywords else \
                con.execute("DELETE FROM planting_keyword WHERE planting_id=?", (pid,))
            for keyword_id in current_keywords:
                con.execute("INSERT OR IGNORE INTO planting_keyword (planting_id, keyword_id) "
                            "VALUES (?,?)", (pid, keyword_id))
        return pid

    def set_planting_length(self, planting_id: int, length: float) -> None:
        """Change la longueur et les quantités qui en découlent, sans toucher aux dates ni aux tâches."""
        from monbeaujardin.logic import plan_logic
        with self.write() as con:
            row = con.execute("SELECT rows, spacing_plants, estimated_gh_loss, seeds_per_hole, "
                              "planting_type FROM planting WHERE planting_id=?",
                              (planting_id,)).fetchone()
            if row is None:
                raise DBGardenError("Cette série n'existe plus.")
            q = plan_logic.compute_quantities(
                length, row["rows"] or 1, row["spacing_plants"] or 0, row["estimated_gh_loss"] or 0,
                row["seeds_per_hole"] or 0, row["planting_type"])
            con.execute("UPDATE planting SET length=?, plants_needed=?, plants_to_start=?, "
                        "seeds_number=? WHERE planting_id=?",
                        (length, q["plants_needed"], q["plants_to_start"], q["seeds_number"],
                         planting_id))

    def delete_planting(self, planting_id: int) -> None:
        self.delete_plantings([planting_id])

    def harvest_count(self, planting_ids: list[int]) -> int:
        marks = ",".join("?" for _ in planting_ids)
        with self.read() as con:
            return con.execute(f"SELECT COUNT(*) FROM harvest WHERE planting_id IN ({marks})",
                               tuple(planting_ids)).fetchone()[0]

    def delete_plantings(self, planting_ids: list[int]) -> None:
        """Supprime des séries en une seule transaction (tout ou rien)."""
        with self.write() as con:
            for planting_id in planting_ids:
                self._delete_planting(con, planting_id)

    def _delete_planting(self, con, planting_id: int) -> None:
            task_ids = con.execute("""
                SELECT pt.task_id FROM planting_task pt
                WHERE pt.planting_id=? AND NOT EXISTS (
                    SELECT 1 FROM planting_task pt2
                    WHERE pt2.task_id=pt.task_id AND pt2.planting_id<>?)
            """, (planting_id, planting_id)).fetchall()
            for row in task_ids:
                con.execute("DELETE FROM task WHERE task_id=?", (row["task_id"],))
            con.execute("DELETE FROM planting WHERE planting_id=?", (planting_id,))

    def move_assignment(self, planting_id: int, source_id: int, target_id: int,
                        year: int) -> int:
        """Déplace ce qu'une série occupe sur `source_id` vers `target_id` (dates inchangées).

        Sur une parcelle, la première planche assez libre est choisie. Renvoie la planche.
        """
        from monbeaujardin.logic import parcel_logic
        planting = self.get_planting(planting_id)
        if planting is None:
            raise DBGardenError("Cette série n'existe plus.")
        held = {int(r["location_id"]): r["length"] for r in planting["emplacements"]}
        if int(source_id) not in held:
            raise DBGardenError("Cette série n'est plus sur cet emplacement.")
        length = float(held[int(source_id)] or planting["length"] or 0)
        rows = self.location_tree(year)
        leaves = parcel_logic.leaves_under(rows, target_id)
        if int(target_id) not in leaves:
            occupations = self.location_occupations()
            leaves = [i for i in leaves if parcel_logic.free_length(
                rows, occupations, i, str(planting["planting_date"])[:10],
                str(planting["occupation_end"])[:10], planting_id) >= length]
            if not leaves:
                raise DBGardenError("Aucune planche assez libre ici : dépose sur une planche précise.")
        target = int(leaves[0])
        if target != int(source_id):
            total = length + float(held.get(target) or 0)
            with self.write() as con:
                con.execute("DELETE FROM planting_location WHERE planting_id=? AND location_id=?",
                            (planting_id, source_id))
                con.execute("INSERT INTO planting_location(planting_id,location_id,length) "
                            "VALUES(?,?,?) ON CONFLICT(planting_id,location_id) "
                            "DO UPDATE SET length=excluded.length", (planting_id, target, total))
        return target

    def shift_planting(self, planting_id: int, days: int, keep_sowing: bool = False) -> str:
        """Décale toute la série de `days` jours (plantation, semis, récolte et tâches liées).

        Retourne la nouvelle date de plantation (ISO).
        """
        from monbeaujardin.logic import plan_logic

        source = self.get_planting(planting_id)
        if source is None:
            raise DBGardenError("Cette série n'existe plus.")
        days = int(days or 0)
        if days == 0:
            return source["planting_date"]
        values = dict(source)
        values["planting_date"] = plan_logic.add_days(source["planting_date"], days)
        # Plant élevé en pépinière : le semis reste, la durée en pépinière absorbe le décalage.
        if keep_sowing and int(source["planting_type"]) == 2:
            values["dtt"] = int(source["dtt"] or 0) + days
            if values["dtt"] < 1:
                raise DBGardenError("La plantation ne peut pas précéder le semis.")
        values["locations"] = [
            {"location_id": x["location_id"], "length": x["length"]}
            for x in source["emplacements"]
        ]
        values["variety_id"] = source["variety_id"]
        values["unit_id"] = source["unit_id"]
        values["yield_per_bed_meter"] = source["yield_per_bed_meter"]
        values["average_price"] = source["average_price"]
        if source.get("finished") is not None:
            values["finished"] = source["finished"]
        self.save_planting(values, planting_id=planting_id)
        return values["planting_date"]

    def duplicate_planting(self, planting_id: int, shift_days: int = 0) -> int:
        from monbeaujardin.logic import plan_logic
        source = self.get_planting(planting_id)
        if source is None:
            raise DBGardenError("Cette série n'existe plus.")
        values = dict(source)
        values["planting_date"] = plan_logic.add_days(source["planting_date"], shift_days)
        values["locations"] = [
            {"location_id": x["location_id"], "length": x["length"]}
            for x in source["emplacements"]
        ]
        values["finished"] = None
        if source.get("perennial_end"):
            values["perennial_end"] = plan_logic.add_days(source["perennial_end"], shift_days)
        values["variety_id"] = source["variety_id"]
        values["unit_id"] = source["unit_id"]
        values["yield_per_bed_meter"] = source["yield_per_bed_meter"]
        values["average_price"] = source["average_price"]
        return self.save_planting(values)

    def add_planting_note(self, planting_id: int, content: str,
                          day: str | None = None) -> int:
        content = (content or "").strip()
        if not content:
            raise DBGardenError("La note ne peut pas être vide.")
        day = day or datetime.now().strftime("%Y-%m-%d")
        parse_date(day)
        with self.write() as con:
            cur = con.execute("INSERT INTO note (content, date) VALUES (?,?)", (content, day))
            note_id = cur.lastrowid
            con.execute("INSERT INTO planting_note (planting_id, note_id) VALUES (?,?)",
                        (planting_id, note_id))
        return note_id

    def update_planting_note(self, planting_id: int, note_id: int, content: str) -> None:
        content = (content or "").strip()
        if not content:
            raise DBGardenError("La note ne peut pas être vide.")
        with self.write() as con:
            linked = con.execute("SELECT 1 FROM planting_note WHERE planting_id=? AND note_id=?",
                                 (planting_id, note_id)).fetchone()
            if linked is None:
                raise DBGardenError("Note introuvable.")
            con.execute("UPDATE note SET content=? WHERE note_id=?", (content, note_id))

    def delete_planting_note(self, planting_id: int, note_id: int) -> None:
        """Détache la note de la série ; elle est supprimée si plus rien d'autre ne l'utilise."""
        with self.write() as con:
            cur = con.execute("DELETE FROM planting_note WHERE planting_id=? AND note_id=?",
                              (planting_id, note_id))
            if cur.rowcount == 0:
                raise DBGardenError("Note introuvable.")
            self._drop_note_if_unused(con, note_id)

    # -- notes des tâches (table task_note de DBGarden) -------------------------
    def list_task_notes(self, task_id: int) -> list[dict]:
        with self.read() as con:
            return [dict(r) for r in con.execute("""
                SELECT n.note_id, n.content, n.date
                FROM task_note tn JOIN note n USING (note_id)
                WHERE tn.task_id=? ORDER BY n.date, n.note_id""", (task_id,))]

    def add_task_note(self, task_id: int, content: str, day: str | None = None) -> int:
        content = (content or "").strip()
        if not content:
            raise DBGardenError("La note ne peut pas être vide.")
        day = day or datetime.now().strftime("%Y-%m-%d")
        parse_date(day)
        with self.write() as con:
            if con.execute("SELECT 1 FROM task WHERE task_id=?", (task_id,)).fetchone() is None:
                raise DBGardenError("Cette tâche n'existe plus (supprimée dans DBGarden ?).")
            cur = con.execute("INSERT INTO note (content, date) VALUES (?,?)", (content, day))
            con.execute("INSERT INTO task_note (task_id, note_id) VALUES (?,?)",
                        (task_id, cur.lastrowid))
            return cur.lastrowid

    def update_task_note(self, task_id: int, note_id: int, content: str) -> None:
        content = (content or "").strip()
        if not content:
            raise DBGardenError("La note ne peut pas être vide.")
        with self.write() as con:
            linked = con.execute("SELECT 1 FROM task_note WHERE task_id=? AND note_id=?",
                                 (task_id, note_id)).fetchone()
            if linked is None:
                raise DBGardenError("Note introuvable.")
            con.execute("UPDATE note SET content=? WHERE note_id=?", (content, note_id))

    @staticmethod
    def _drop_note_if_unused(con, note_id: int) -> None:
        still_used = con.execute(
            "SELECT 1 FROM planting_note WHERE note_id=? UNION ALL "
            "SELECT 1 FROM location_note WHERE note_id=? UNION ALL "
            "SELECT 1 FROM task_note WHERE note_id=?", (note_id, note_id, note_id)).fetchone()
        if still_used is None:
            con.execute("DELETE FROM note WHERE note_id=?", (note_id,))

    def delete_task_note(self, task_id: int, note_id: int) -> None:
        """Détache la note de la tâche ; elle est supprimée si plus rien ne l'utilise."""
        with self.write() as con:
            cur = con.execute("DELETE FROM task_note WHERE task_id=? AND note_id=?",
                              (task_id, note_id))
            if cur.rowcount == 0:
                raise DBGardenError("Note introuvable.")
            self._drop_note_if_unused(con, note_id)

    # -- récoltes -----------------------------------------------------------
    # -- tâches (calendrier des tâches) -------------------------------------
    _TASK_SQL = """
        SELECT t.task_id, t.assigned_date, t.completed_date, t.duration, t.labor_time,
               t.description, t.task_type_id, t.task_method_id, t.task_implement_id,
               tt.type, tt.color, tm.method, ti.implement
        FROM task t JOIN task_type tt USING (task_type_id)
        LEFT JOIN task_method tm USING (task_method_id)
        LEFT JOIN task_implement ti USING (task_implement_id)"""

    def _task_rows(self, con, where: str, args: tuple) -> list[dict]:
        rows = [dict(r) for r in con.execute(f"{self._TASK_SQL} {where}", args)]
        for t in rows:
            plantings = con.execute("""
                SELECT p.planting_id, cr.crop || ' — ' || v.variety AS label, cr.crop AS crop, v.variety AS variety
                FROM planting_task pt JOIN planting p USING (planting_id)
                JOIN variety v USING (variety_id) JOIN crop cr USING (crop_id)
                WHERE pt.task_id=? ORDER BY cr.crop COLLATE NOCASE, p.planting_id""",
                                    (t["task_id"],)).fetchall()
            locations = con.execute("""
                SELECT l.location_id, l.name AS label FROM location_task lt
                JOIN location l USING (location_id) WHERE lt.task_id=?
                ORDER BY l.name COLLATE NOCASE""", (t["task_id"],)).fetchall()
            t["kind"] = "location" if locations and not plantings else "planting"
            items = locations if t["kind"] == "location" else plantings
            t["planting_ids"] = [r["planting_id"] for r in plantings]
            t["location_ids"] = [r["location_id"] for r in locations]
            t["series"] = [{"planting_id": r["planting_id"], "crop": r["crop"], "variety": r["variety"]}
                           for r in plantings]
            t["target_labels"] = [r["label"] for r in items]
            t["targets"] = ", ".join(t["target_labels"])
        return rows

    def list_tasks(self, start: str, end: str, include_late: bool = False) -> list[dict]:
        """Tâches d'une période : faites (date de réalisation) ou à faire (date prévue) ;
        avec include_late, ajoute les tâches non faites prévues avant `start`."""
        where = ("WHERE (t.completed_date BETWEEN ? AND ?) "
                 "OR (t.completed_date IS NULL AND t.assigned_date BETWEEN ? AND ?)")
        args: tuple = (start, end, start, end)
        if include_late:
            where += " OR (t.completed_date IS NULL AND t.assigned_date < ?)"
            args += (start,)
        with self.read() as con:
            return self._task_rows(con, where + " ORDER BY t.assigned_date, t.task_id", args)

    def get_task(self, task_id: int) -> dict | None:
        with self.read() as con:
            rows = self._task_rows(con, "WHERE t.task_id=?", (task_id,))
        return rows[0] if rows else None

    @staticmethod
    def _task_columns(values: dict) -> dict:
        if not values.get("task_type_id"):
            raise DBGardenError("Choisis un type de tâche.")
        assigned = parse_date(values.get("assigned_date"))
        done = values.get("completed_date")
        duration = values.get("duration")
        try:
            duration = int(duration) if duration not in (None, "") else None
        except (TypeError, ValueError):
            raise DBGardenError("La durée doit être un nombre de jours.") from None
        if duration is not None and duration < 0:
            raise DBGardenError("La durée ne peut pas être négative.")
        return {
            "assigned_date": assigned,
            "completed_date": parse_date(done) if done else None,
            "duration": duration,
            "labor_time": norm_time(values.get("labor_time")),
            "description": (values.get("description") or "").strip() or None,
            "task_type_id": int(values["task_type_id"]),
            "task_method_id": int(values["task_method_id"]) if values.get("task_method_id") else None,
            "task_implement_id": int(values["task_implement_id"]) if values.get("task_implement_id") else None,
        }

    def save_task(self, values: dict, task_id: int | None = None) -> int:
        """Crée ou modifie une tâche affectée à des séries (planting_ids) ou à des emplacements
        (location_ids). On ne peut pas passer de l'un à l'autre en modification (comme dans DBGarden)."""
        cols = self._task_columns(values)
        pids = sorted({int(x) for x in values.get("planting_ids") or []})
        lids = sorted({int(x) for x in values.get("location_ids") or []})
        if bool(pids) == bool(lids):
            raise DBGardenError("Affecte la tâche à au moins une série, ou à au moins un emplacement "
                            "(pas les deux).")
        with self.write() as con:
            if task_id is None:
                cur = con.execute(
                    f"INSERT INTO task ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                    tuple(cols.values()))
                task_id = cur.lastrowid
            else:
                was_loc = con.execute("SELECT 1 FROM location_task WHERE task_id=? LIMIT 1",
                                      (task_id,)).fetchone()
                was_pl = con.execute("SELECT 1 FROM planting_task WHERE task_id=? LIMIT 1",
                                     (task_id,)).fetchone()
                if not (was_loc or was_pl):
                    raise DBGardenError("Cette tâche n'existe plus (supprimée dans DBGarden ?).")
                if (was_loc and pids) or (was_pl and lids):
                    raise DBGardenError("Impossible de passer une tâche des séries aux emplacements "
                                    "(ou inversement) : crée une nouvelle tâche.")
                con.execute(f"UPDATE task SET {', '.join(f'{c}=?' for c in cols)} WHERE task_id=?",
                            (*cols.values(), task_id))
            table, key, ids = (("planting_task", "planting_id", pids) if pids
                               else ("location_task", "location_id", lids))
            # on ajoute avant de retirer : le déclencheur de location_task supprime la tâche
            # quand son dernier emplacement disparaît.
            for i in ids:
                con.execute(f"INSERT OR IGNORE INTO {table} ({key}, task_id) VALUES (?,?)", (i, task_id))
            marks = ",".join("?" * len(ids))
            con.execute(f"DELETE FROM {table} WHERE task_id=? AND {key} NOT IN ({marks})",
                        (task_id, *ids))
        return task_id

    def set_task_done(self, task_id: int, done_date: str | None) -> None:
        """Marque faite (à la date donnée) ou non faite (None)."""
        done_date = parse_date(done_date) if done_date else None
        with self.write() as con:
            cur = con.execute("UPDATE task SET completed_date=? WHERE task_id=?", (done_date, task_id))
            if cur.rowcount == 0:
                raise DBGardenError("Cette tâche n'existe plus (supprimée dans DBGarden ?).")

    def shift_task(self, task_id: int, days: int) -> str:
        """Décale la date prévue (les tâches liées suivent grâce aux déclencheurs de DBGarden)."""
        from monbeaujardin.logic import task_logic
        with self.write() as con:
            row = con.execute("SELECT assigned_date, completed_date FROM task WHERE task_id=?",
                              (task_id,)).fetchone()
            if row is None:
                raise DBGardenError("Cette tâche n'existe plus (supprimée dans DBGarden ?).")
            if row["completed_date"]:
                raise DBGardenError("Cette tâche est déjà faite : décoche-la avant de la reporter.")
            new = task_logic.shift_date(row["assigned_date"], days)
            con.execute("UPDATE task SET assigned_date=? WHERE task_id=?", (new, task_id))
        return new

    def set_task_date(self, task_id: int, new_date: str) -> str:
        """Déplace la date prévue d'une tâche non faite (glisser-déposer du calendrier)."""
        new_date = parse_date(new_date)
        with self.write() as con:
            row = con.execute("SELECT completed_date FROM task WHERE task_id=?", (task_id,)).fetchone()
            if row is None:
                raise DBGardenError("Cette tâche n'existe plus (supprimée dans DBGarden ?).")
            if row["completed_date"]:
                raise DBGardenError("Cette tâche est déjà faite : décoche-la avant de la déplacer.")
            con.execute("UPDATE task SET assigned_date=? WHERE task_id=?", (new_date, task_id))
        return new_date

    def delete_task(self, task_id: int) -> None:
        from monbeaujardin.logic import task_logic
        task = self.get_task(task_id)
        if task is None:
            raise DBGardenError("Cette tâche n'existe plus (supprimée dans DBGarden ?).")
        reason = task_logic.can_delete(task)
        if reason:
            raise DBGardenError(reason)
        with self.write() as con:
            note_ids = [r[0] for r in con.execute(
                "SELECT note_id FROM task_note WHERE task_id=?", (task_id,))]
            con.execute("DELETE FROM task WHERE task_id=?", (task_id,))
            for nid in note_ids:                          # notes devenues orphelines
                self._drop_note_if_unused(con, nid)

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

    def add_harvests(self, date: str, quantity: float, planting_ids: list[int]) -> int:
        """Une récolte par série ; la quantité est répartie équitablement.
        Le temps de travail n'est plus suivi : la colonne `time` (NOT NULL, format DBGarden) reçoit « 00:00 »."""
        if not planting_ids:
            raise DBGardenError("Sélectionne au moins une série.")
        date = parse_date(date)
        if quantity <= 0:
            raise DBGardenError("La quantité doit être supérieure à 0.")
        parts = split_equally(quantity, 0, len(planting_ids))
        with self.write() as con:
            for pid, (q, _m) in zip(planting_ids, parts):
                con.execute("INSERT INTO harvest (date, time, quantity, planting_id) VALUES (?,?,?,?)",
                            (date, "00:00", q, pid))
        return len(planting_ids)

    def update_harvest(self, harvest_id: int, date: str, quantity: float, planting_id: int) -> None:
        """Modifie une récolte ; la colonne `time` existante est conservée telle quelle."""
        date = parse_date(date)
        if quantity <= 0:
            raise DBGardenError("La quantité doit être supérieure à 0.")
        with self.write() as con:
            cur = con.execute("UPDATE harvest SET date=?, quantity=?, planting_id=? "
                              "WHERE harvest_id=?", (date, quantity, planting_id, harvest_id))
            if cur.rowcount == 0:
                raise DBGardenError("Cette récolte n'existe plus (supprimée dans DBGarden ?).")

    def delete_harvest(self, harvest_id: int) -> None:
        with self.write() as con:
            con.execute("DELETE FROM harvest WHERE harvest_id=?", (harvest_id,))
