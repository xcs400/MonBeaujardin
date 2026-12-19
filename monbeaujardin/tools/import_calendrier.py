"""Import du journal « Calendrier des semis et plantations » (xlsx) dans la base DBGarden.

Le classeur est un journal d'ACTIONS (semis, plantation, repiquage, récolte) avec leur date « Fait le » ;
la base DBGarden est organisée en SÉRIES (une culture : dates de semis/plantation, durées, emplacement).
L'import regroupe donc les actions par culture et en déduit des séries :

  * semis en place seul                    -> série de type 1 (semis direct)
  * semis (au frais / au chaud) + plantation (ou repiquage) -> type 2 (Mes plants)
  * plantation seule                       -> type 3 (plant acheté)
  * semis au frais/chaud sans plantation   -> type 2, date de plantation ESTIMÉE (signalée)
  * la 1re « Récolte » faite donne le début de récolte (la fin si la remarque dit « fin de la récolte »)

Seules les actions FAITES en 2026 (colonne « Fait le ») sont importées : ce sont des faits. Les lignes
seulement prévues, les cultures inconnues et les non-cultures (engrais vert…) sont ignorées et listées.
Les 3 séries 2026 déjà en base sont MISES À JOUR (dates réelles, tâches faites), pas dupliquées.

Usage (depuis la racine du dépôt) :
    python -m monbeaujardin.tools.import_calendrier fichier.xlsx --db data/dbgarden.db                 # simulation (copie jetable)
    python -m monbeaujardin.tools.import_calendrier fichier.xlsx --db data/dbgarden.db --apply         # écrit dans la base (sauvegarde auto)
    python -m monbeaujardin.tools.import_calendrier fichier.xlsx --db data/dbgarden.db --report docs/IMPORT_CALENDRIER_2026.md
"""
from __future__ import annotations

import argparse
import datetime as dt
import math
import re
import shutil
import sqlite3
import sys
import tempfile
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from monbeaujardin.paths import DATA_DIR

YEAR = 2026
DEFAULTS = {"dtt": 35, "dtm": 70, "harvest_window": 30, "spacing_plants": 30, "spacing_rows": 30, "rows": 1}


def norm_key(text) -> str:
    """« Poireau d'été » -> « poireaudete » (minuscules, sans accents ni ponctuation)."""
    s = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "", s.lower())


K = norm_key

# ----------------------------------------------------------------------------- correspondances (à compléter)
# clé du journal -> (culture du catalogue, variété ; None = « Inconnue »)
CROPS: dict[str, tuple[str, str | None]] = {
    K("Poireau d'été"): ("Poireau", "d'été"),
    K("Poireau d'hivers"): ("Poireau", "d'hiver"),
    K("Pois mangetout 1"): ("Pois", "Mangetout"),
    K("Laitues  variées"): ("Laitue", "variées"),
    K("Laitue  de printemps"): ("Laitue", "de printemps"),
    K("Basilic"): ("Basilic", None),
    K("Blette 1"): ("Blette", None),
    K("Blette 2"): ("Blette", None),
    K("Aubergine mes semis"): ("Aubergine", "mes semis"),
    K("Aubergine greffée"): ("Aubergine", "greffée"),
    K("Fraisiers"): ("Fraisier", None),
    K("Radis  de printemps 1"): ("Radis rose", "de printemps"),
    K("Radis"): ("Radis rose", None),
    K("Tomate Serre"): ("Tomate", "Tomate Serre"),
    K("Tomate PC"): ("Tomate", "PC"),
    K("Oignons bulbilles 1"): ("Oignon", "Bulbilles"),
    K("Oignon rocambole"): ("Oignon", "Rocambole"),
    K("Patate douce"): ("Patate douce", None),
    K("Fenouil d'été"): ("Fenouil", "d'été"),
    K("Chou frisé (kale)"): ("Chou Kale", "Kale"),
    K("Piment"): ("Piment", None),
    K("Poivron"): ("Poivron", None),
    K("Chou pommé 1"): ("Chou pommé", None),
    K("Chou pommé 2"): ("Chou pommé", None),
    K("Pomme de terre"): ("Pomme de terre", None),
    K("Navet  d'été"): ("Navet", "d'été"),
    K("Navet d'automne"): ("Navet", "d'automne"),
    K("Gombos"): ("Gombo", None),
    K("Concombre 1"): ("Concombre", None),
    K("Courges"): ("Courge", None),
    K("Potimarron"): ("Courge", "Potimarron"),
    K("Haricot nain 1"): ("Haricot", "nain 1"),
    K("Chou Bruxelles1"): ("Chou de Bruxelles", None),
    K("Betterave d'automne"): ("Betterave", "d'automne"),
    K("Panais"): ("Panais", "Panais"),
    K("Céleri rave plant"): ("Céleri", "rave"),
    K("Epinard d'hivers"): ("Épinard", "d'hiver"),
}
# séries 2026 déjà saisies dans DBGarden : clé du journal -> (culture, variété) à retrouver en base
EXISTING: dict[str, tuple[str, str]] = {
    K("Tomate cerise"): ("Tomate", "Tomate cerise GH"),
    K("Courgette 1"): ("Courgette", "Verte non coureuse"),
    K("Carottes d'automne"): ("Carotte", "Géantes de Tilques"),
}
# lignes qui concernent plusieurs cultures (une même plantation pour deux semis)
MULTI: dict[str, list[str]] = {
    K("Courges, potimarron"): [K("Courges"), K("Potimarron")],
    K("Poivron, piment"): [K("Poivron"), K("Piment")],
}
SKIP: dict[str, str] = {
    K("Engrais vert de printemps : phacélie"): "engrais vert : ce n'est pas une culture récoltée (pas de série)",
    K("Framboise"): "vivace : seulement des récoltes, ni semis ni plantation en 2026",
    K("CBD Sativa"): "non fait en 2026 (colonne « j'en fais cette année » = N)",
}
# cultures absentes du catalogue : (famille, intervalle de rotation en années)
NEW_CROPS: dict[str, tuple[str, int]] = {
    "Fraisier": ("Rosacées", 3),
    "Patate douce": ("Convolvulacées", 3),
    "Gombo": ("Malvacées", 3),
}
ACTIONS = {"semis au frais": "sow_tray", "semis au chaud": "sow_tray", "semis en place": "sow_direct",
           "plantation": "plant", "repiquage": "transplant", "récolte": "harvest", "recolte": "harvest"}
ACTION_LABEL = {"sow_tray": "Semis en pépinière", "sow_direct": "Semis en place", "plant": "Plantation",
                "transplant": "Repiquage", "harvest": "Récolte"}


# ----------------------------------------------------------------------------- lecture du classeur
@dataclass
class Row:
    n: int
    legume: str
    key: str
    action: str | None
    place: str
    qty: str
    unit: str
    wanted: str
    done: dt.date | None
    remark: str
    comment: str


def _text(v) -> str:
    return "" if v is None else str(v).strip()


def parse_liste(path: str | Path) -> list[Row]:
    from openpyxl import load_workbook
    wb = load_workbook(path, data_only=True)
    if "Liste" not in wb.sheetnames:
        raise ValueError("Feuille « Liste » introuvable dans le classeur.")
    ws = wb["Liste"]
    header = {K(c.value): c.column - 1 for c in ws[2] if c.value}
    need = {"legume": K("Légume"), "action": K("Semis / plantation"), "place": K("Parcelle"),
            "qty": K("idée de quantité"), "unit": K("Unité"), "wanted": K("j'en fait cette année ?"),
            "done": K("Fait le ."), "remark": K("Remarques"), "comment": K("Commentaire pour l'année prochaine"),
            "n": K("N°")}
    missing = [k for k, v in need.items() if v not in header]
    if missing:
        raise ValueError(f"Colonnes introuvables dans « Liste » : {', '.join(missing)}")
    col = {k: header[v] for k, v in need.items()}
    rows: list[Row] = []
    for r in ws.iter_rows(min_row=3, values_only=True):
        legume = _text(r[col["legume"]])
        if not legume:
            continue
        done = r[col["done"]]
        done = done.date() if isinstance(done, dt.datetime) else (done if isinstance(done, dt.date) else None)
        action = ACTIONS.get(_text(r[col["action"]]).lower())
        try:
            n = int(float(_text(r[col["n"]])))
        except ValueError:
            n = 0
        rows.append(Row(n, legume, K(legume.split("_")[0]), action, _text(r[col["place"]]),
                        _text(r[col["qty"]]), _text(r[col["unit"]]), _text(r[col["wanted"]]).upper(), done,
                        _text(r[col["remark"]]), _text(r[col["comment"]])))
    return rows


# ----------------------------------------------------------------------------- règles de déduction
BED_RE = re.compile(r"T\s*([12])\s*T?\s*R\s*(\d)", re.I)


def bed_names(text: str) -> list[str]:
    """« T1R6 / Serre », « T2TR3 », « T2 R4 » -> ['T1R6'], ['T2R3'], ['T2R4']."""
    return [f"T{a}R{b}" for a, b in BED_RE.findall(text or "")]


def parse_qty(qty: str, unit: str = "") -> tuple[int | None, int | None]:
    """(rangs, plants) lus dans « 4 rangs », « x6 », « 5 pieds »… ; (None, None) si non exploitable."""
    t = f"{qty} {unit}".strip().lower()
    m = re.search(r"(\d+)\s*(?:rangs?|rg)\b", t)
    if m:
        return int(m.group(1)), None
    m = re.fullmatch(r"x?\s*(\d+)(?:\s*(?:pieds?|plants?|blb|pc)\b.*|\s*/.*)?", t)
    return (None, int(m.group(1))) if m else (None, None)


@dataclass
class SeriesPlan:
    key: str
    label: str
    crop: str
    variety: str | None
    existing: tuple[str, str] | None = None        # (culture, variété) d'une série déjà en base
    ptype: int = 1
    sow_date: dt.date | None = None
    sow_done: bool = False
    plant_date: dt.date | None = None
    plant_done: bool = False
    plant_estimated: bool = False
    harvest_begin: dt.date | None = None
    harvest_end: dt.date | None = None
    place_texts: list[str] = field(default_factory=list)
    beds: list[str] = field(default_factory=list)       # emplacements déduits (noms de planches)
    rows_hint: int | None = None
    plants_hint: int | None = None
    greenhouse: bool = False
    remarks: list[str] = field(default_factory=list)
    source_rows: list[int] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass
class Skipped:
    label: str
    reason: str
    rows: list[int] = field(default_factory=list)


def _group(rows: list[Row]) -> dict[str, list[Row]]:
    groups: dict[str, list[Row]] = {}
    for r in rows:
        for key in MULTI.get(r.key, [r.key]):
            groups.setdefault(key, []).append(r)
    return groups


def plan_import(rows: list[Row], year: int = YEAR) -> tuple[list[SeriesPlan], list[Skipped]]:
    plans: list[SeriesPlan] = []
    skipped: list[Skipped] = []
    for key, items in _group(rows).items():
        label = next((r.legume.split("_")[0].strip() for r in items if r.key == key), items[0].legume.split("_")[0].strip())
        nums = [r.n for r in items]
        if key in SKIP:
            skipped.append(Skipped(label, SKIP[key], nums))
            continue
        done = [r for r in items if r.done and r.done.year == year and r.action]
        if not done:
            planned = any(r.wanted == "O" for r in items)
            skipped.append(Skipped(label, "pas encore fait en 2026 (action seulement prévue)" if planned
                                   else "non retenu pour 2026 (« j'en fais cette année » = N ou vide)", nums))
            continue
        if key not in CROPS and key not in EXISTING:
            skipped.append(Skipped(label, "culture absente de la table de correspondance (CROPS)", nums))
            continue
        crop, variety = CROPS.get(key, (None, None))
        existing = EXISTING.get(key)
        sows = sorted((r for r in done if r.action in ("sow_tray", "sow_direct")), key=lambda r: r.done)
        plants = sorted((r for r in done if r.action == "plant"), key=lambda r: r.done)
        trans = sorted((r for r in done if r.action == "transplant"), key=lambda r: r.done)
        harvests = sorted((r for r in done if r.action == "harvest"), key=lambda r: r.done)
        plant_rows = plants or trans
        built: list[SeriesPlan] = []
        if plant_rows:
            for i, pr in enumerate(plant_rows):
                sp = SeriesPlan(key, label, crop or existing[0], variety if crop else existing[1], existing)
                sow = sows[i] if i < len(sows) else None
                sp.plant_date, sp.plant_done = pr.done, True
                if sow and sow.done <= pr.done:
                    sp.ptype, sp.sow_date, sp.sow_done = 2, sow.done, True
                else:
                    sp.ptype = 3
                    if sow:
                        sp.warnings.append("semis postérieur à la plantation : traité comme plant acheté")
                if pr.action == "transplant" and sp.ptype == 3:
                    sp.warnings.append("seul un repiquage est noté : utilisé comme date de plantation")
                sp.source_rows = [r.n for r in ([sow] if sow else []) + [pr]]
                sp.place_texts = [t for t in (pr.place,) if t]
                sp.greenhouse = "serre" in pr.place.lower()
                sp.rows_hint, sp.plants_hint = parse_qty(pr.qty, pr.unit)
                sp.beds = bed_names(pr.place)
                built.append(sp)
            extra_trans = [r for r in trans if plants and r.done != plant_rows[0].done]
            for r in extra_trans:
                built[0].warnings.append(f"repiquage du {r.done:%d/%m/%Y} noté (non utilisé comme date)")
        elif sows:
            for sw in sows:
                sp = SeriesPlan(key, label, crop or existing[0], variety if crop else existing[1], existing)
                sp.sow_date, sp.sow_done, sp.source_rows = sw.done, True, [sw.n]
                sp.place_texts = [t for t in (sw.place,) if t]
                if sw.action == "sow_direct":
                    sp.ptype, sp.plant_date, sp.plant_done = 1, sw.done, True
                    sp.greenhouse = "serre" in sw.place.lower()
                    sp.rows_hint, sp.plants_hint = parse_qty(sw.qty, sw.unit)
                    sp.beds = bed_names(sw.place)
                else:
                    sp.ptype, sp.plant_estimated = 2, True
                    sp.warnings.append("aucune plantation notée : date de plantation estimée")
                built.append(sp)
        else:
            skipped.append(Skipped(label, "seulement une récolte notée en 2026 : pas de semis ni de plantation", nums))
            continue
        # récolte : rattachée à la série (la 1re s'il y en a plusieurs)
        if harvests:
            target = built[0]
            target.source_rows += [r.n for r in harvests]
            for hv in harvests:
                if target.plant_date and hv.done < target.plant_date:
                    target.warnings.append(f"récolte du {hv.done:%d/%m/%Y} avant la plantation : ignorée")
                    continue
                if "fin de la r" in hv.remark.lower():
                    target.harvest_end = hv.done
                elif target.harvest_begin is None:
                    target.harvest_begin = hv.done
                else:
                    target.harvest_end = hv.done
                if not target.beds:
                    target.beds = bed_names(hv.place)
                if hv.place:
                    target.place_texts.append(hv.place)
        for sp in built:
            if not sp.beds:                                   # dernier recours : les lignes de CETTE série
                for r in (x for x in done if x.n in sp.source_rows):
                    sp.beds = bed_names(r.place) if r.action in ("plant", "transplant", "harvest", "sow_direct") else []
                    if sp.beds:
                        break
            seen = []
            for r in items:
                if r.n in sp.source_rows:
                    for txt in (r.remark, r.comment):
                        if txt and txt not in seen:
                            seen.append(txt)
                            sp.remarks.append(f"{ACTION_LABEL.get(r.action, 'Ligne')} : {txt}" if txt == r.remark
                                              else f"Pour l'an prochain : {txt}")
            plans.append(sp)
    return plans, skipped


# ----------------------------------------------------------------------------- application à la base
@dataclass
class Result:
    label: str
    action: str                      # « créée » / « mise à jour »
    planting_id: int
    summary: str
    details: list[str] = field(default_factory=list)


def _iso(d: dt.date | None) -> str | None:
    return d.isoformat() if d else None


def _fr(d) -> str:
    return dt.date.fromisoformat(str(d)[:10]).strftime("%d/%m/%Y") if d else "—"


class Catalog:
    """Accès au catalogue (cultures, variétés, emplacements, séries de référence) d'une base ouverte."""

    def __init__(self, con: sqlite3.Connection):
        self.con = con
        self.created: list[str] = []

    def find_crop(self, name: str):
        for r in self.con.execute("SELECT crop_id, crop FROM crop"):
            if norm_key(r["crop"]) == norm_key(name):
                return r["crop_id"]
        return None

    def ensure_crop(self, name: str) -> int:
        cid = self.find_crop(name)
        if cid:
            return cid
        if name not in NEW_CROPS:
            raise LookupError(f"Culture « {name} » absente du catalogue.")
        fam_name, interval = NEW_CROPS[name]
        fam = next((r for r in self.con.execute("SELECT family_id, family, color FROM family")
                    if norm_key(r["family"]) == norm_key(fam_name)), None)
        if fam is None:
            cur = self.con.execute("INSERT INTO family(family, interval, color) VALUES (?,?,?)",
                                   (fam_name, interval, "#8d6e63"))
            fam = {"family_id": cur.lastrowid, "color": "#8d6e63"}
            self.created.append(f"famille « {fam_name} »")
        cur = self.con.execute("INSERT INTO crop(crop, color, family_id) VALUES (?,?,?)",
                               (name, fam["color"], fam["family_id"]))
        self.created.append(f"culture « {name} »")
        return cur.lastrowid

    def ensure_variety(self, crop_id: int, name: str | None) -> int:
        name = name or "Inconnue"
        for r in self.con.execute("SELECT variety_id, variety FROM variety WHERE crop_id=?", (crop_id,)):
            if norm_key(r["variety"]) == norm_key(name):
                return r["variety_id"]
        cur = self.con.execute("INSERT INTO variety(variety, crop_id, is_default) VALUES (?,?,0)", (name, crop_id))
        crop = self.con.execute("SELECT crop FROM crop WHERE crop_id=?", (crop_id,)).fetchone()["crop"]
        self.created.append(f"variété « {name} » ({crop})")
        return cur.lastrowid

    def beds(self) -> dict[str, tuple[int, float]]:
        return {r["name"].upper(): (r["location_id"], float(r["bed_length"] or 0))
                for r in self.con.execute(          # la dernière année l'emporte
                    "SELECT l.location_id, l.name, ly.bed_length FROM location l "
                    "LEFT JOIN location_year ly USING (location_id) ORDER BY ly.year")}

    def reference(self, crop_id: int) -> dict:
        """Valeurs de la série la plus récente de la même culture (durées, espacements, rendement…)."""
        r = self.con.execute("""SELECT p.* FROM planting p JOIN variety v USING (variety_id)
                                WHERE v.crop_id=? ORDER BY p.planting_id DESC LIMIT 1""", (crop_id,)).fetchone()
        return dict(r) if r else {}

    def find_existing(self, crop: str, variety: str, year: int) -> int | None:
        r = self.con.execute("""SELECT planting_id FROM planting_view WHERE crop=? AND variety=?
                                AND strftime('%Y', planting_date)=? ORDER BY planting_id""",
                             (crop, variety, str(year))).fetchone()
        return r["planting_id"] if r else None


def _ref(ref: dict, key: str):
    v = ref.get(key)
    return v if v not in (None, 0, "") else DEFAULTS.get(key)


def apply_plan(db_path: str | Path, plans: list[SeriesPlan], year: int = YEAR) -> list[Result]:
    from monbeaujardin.core.store import Store
    store = Store(db_path)
    results: list[Result] = []
    for sp in plans:
        with store.read() as con:
            cat = Catalog(con)
            if already_imported(con, sp):
                results.append(Result(f"{sp.crop} — {sp.variety or 'Inconnue'}", "déjà importée", 0,
                                      "une note d'import existe déjà pour ces lignes : rien n'est modifié"))
                continue
            existing_id = cat.find_existing(*sp.existing, year) if sp.existing else None
        if sp.existing and existing_id is None:
            results.append(Result(sp.label, "ignorée", 0, "série 2026 attendue introuvable en base"))
            continue
        results.append(_update_existing(store, sp, existing_id, year) if existing_id
                       else _create_series(store, sp))
    return results


def _task_ids(con, planting_id: int) -> dict:
    out = {}
    for r in con.execute("""SELECT t.task_id, t.task_type_id FROM task t JOIN planting_task pt USING (task_id)
                            WHERE pt.planting_id=? ORDER BY t.task_id""", (planting_id,)):
        out["sow" if r["task_type_id"] == 2 else "plant"] = r["task_id"]
    return out


NOTE_HEAD = "Import du journal « Calendrier des semis et plantations »"


def _marker(sp: SeriesPlan) -> str:
    return f"{NOTE_HEAD} (lignes n° {', '.join(map(str, sorted(set(sp.source_rows))))})."


def already_imported(con, sp: SeriesPlan) -> bool:
    """Une note d'import portant les mêmes numéros de lignes existe déjà sur une série de la même culture
    et de la même année de plantation : on ne réimporte pas (relancer l'import ne duplique rien)."""
    year = str((sp.plant_date or sp.sow_date).year)
    crop = sp.existing[0] if sp.existing else sp.crop
    return con.execute("""SELECT 1 FROM note n JOIN planting_note pn USING (note_id)
                          JOIN planting_view pv ON pv.planting_id = pn.planting_id
                          WHERE n.content LIKE ? ESCAPE '\\' AND pv.crop = ?
                            AND strftime('%Y', pv.planting_date) = ? LIMIT 1""",
                       (_marker(sp).replace("%", "\\%") + "%", crop, year)).fetchone() is not None


def _note(con, planting_id: int, sp: SeriesPlan, extra: list[str]) -> None:
    lines = [_marker(sp)]
    if sp.place_texts:
        lines.append("Lieu noté : " + " ; ".join(dict.fromkeys(sp.place_texts)) + ".")
    lines += sp.remarks + extra
    cur = con.execute("INSERT INTO note(content, date) VALUES (?,?)", ("\n".join(lines), dt.date.today().isoformat()))
    con.execute("INSERT INTO planting_note(planting_id, note_id) VALUES (?,?)", (planting_id, cur.lastrowid))


def _create_series(store, sp: SeriesPlan) -> Result:
    with store.write() as con:
        cat = Catalog(con)
        crop_id = cat.ensure_crop(sp.crop)
        variety_id = cat.ensure_variety(crop_id, sp.variety)
        ref = cat.reference(crop_id)
        beds = cat.beds()
        hit = next((n for n in sp.beds if n in beds), None)
        bed = (hit, *beds[hit]) if hit else None                 # (nom, location_id, longueur de la planche)
        extra: list[str] = []
        if sp.beds and not bed:
            extra.append(f"Planche {', '.join(sp.beds)} absente de la base : emplacement non renseigné.")

        spacing = int(_ref(ref, "spacing_plants"))
        rows = sp.rows_hint or int(_ref(ref, "rows"))
        length = 0.0
        if bed:
            length = bed[2]
            if sp.plants_hint and not sp.rows_hint:
                length = min(bed[2], math.ceil(sp.plants_hint / rows) * spacing / 100)
        dtt = 0
        plant_date = sp.plant_date
        if sp.ptype == 2:
            if sp.plant_estimated:
                dtt = int(_ref(ref, "dtt"))
                plant_date = sp.sow_date + dt.timedelta(days=dtt)
            else:
                dtt = (sp.plant_date - sp.sow_date).days
        dtm, window = _harvest_durations(sp, plant_date, ref)
        values = {
            "planting_type": sp.ptype, "crop_id": crop_id, "variety_id": variety_id,
            "planting_date": plant_date.isoformat(), "dtt": dtt, "dtm": dtm, "harvest_window": window,
            "length": length, "rows": rows, "spacing_plants": spacing,
            "spacing_rows": int(_ref(ref, "spacing_rows")), "in_greenhouse": 1 if sp.greenhouse else 0,
            "unit_id": ref.get("unit_id") or 1,
            "yield_per_bed_meter": ref.get("yield_per_bed_meter"), "average_price": ref.get("average_price"),
        }
    pid = store.save_planting(values)
    with store.write() as con:
        tasks = _task_ids(con, pid)
        if sp.ptype == 2 and sp.sow_done and "sow" in tasks:
            con.execute("UPDATE task SET completed_date=? WHERE task_id=?", (_iso(sp.sow_date), tasks["sow"]))
        if sp.plant_done and "plant" in tasks:
            con.execute("UPDATE task SET completed_date=? WHERE task_id=?", (_iso(sp.plant_date), tasks["plant"]))
        if bed and length > 0:
            con.execute("INSERT INTO planting_location(planting_id, location_id, length) VALUES (?,?,?)",
                        (pid, bed[1], length))
        if sp.plant_estimated:
            extra.append("Date de plantation estimée (aucune plantation notée dans le journal).")
        _note(con, pid, sp, extra)
        view = con.execute("SELECT sowing_date, planting_date, beg_harvest_date, end_harvest_date "
                           "FROM planting_view WHERE planting_id=?", (pid,)).fetchone()
    details = [f"emplacement : {bed[0]} ({length:g} m)" if bed else "emplacement : non renseigné"]
    details += sp.warnings
    summary = (f"type {sp.ptype} · semis {_fr(view['sowing_date']) if sp.ptype != 3 else '—'} · plantation "
               f"{_fr(view['planting_date'])}{' (estimée)' if sp.plant_estimated else ''} · récolte "
               f"{_fr(view['beg_harvest_date'])} → {_fr(view['end_harvest_date'])}")
    return Result(f"{sp.crop} — {sp.variety or 'Inconnue'}", "créée", pid, summary, details)


def _harvest_durations(sp: SeriesPlan, plant_date: dt.date, ref: dict) -> tuple[int, int]:
    ref_dtm, ref_win = int(_ref(ref, "dtm")), int(_ref(ref, "harvest_window"))
    if sp.harvest_begin:
        dtm = (sp.harvest_begin - plant_date).days
        window = (sp.harvest_end - sp.harvest_begin).days if sp.harvest_end else ref_win
    elif sp.harvest_end:
        span = (sp.harvest_end - plant_date).days
        dtm = min(ref_dtm, max(span - 7, 0))
        window = max(span - dtm, 0)
    else:
        dtm, window = ref_dtm, ref_win
    return max(dtm, 0), max(window, 0)


def _update_existing(store, sp: SeriesPlan, pid: int, year: int) -> Result:
    with store.write() as con:
        before = dict(con.execute("SELECT * FROM planting_view WHERE planting_id=?", (pid,)).fetchone())
        tasks = _task_ids(con, pid)
        details: list[str] = []
        old_end = before["end_harvest_date"]
        if sp.ptype == 2 and sp.sow_date and sp.plant_date and "sow" in tasks:
            dtt = (sp.plant_date - sp.sow_date).days
            con.execute("UPDATE planting SET dtt=? WHERE planting_id=?", (dtt, pid))
            con.execute("UPDATE task SET link_days=? WHERE task_id=?", (dtt, tasks["plant"]))
            con.execute("UPDATE task SET assigned_date=? WHERE task_id=?", (_iso(sp.sow_date), tasks["sow"]))
            con.execute("UPDATE task SET assigned_date=? WHERE task_id=?", (_iso(sp.plant_date), tasks["plant"]))
            if sp.sow_done:
                con.execute("UPDATE task SET completed_date=? WHERE task_id=?", (_iso(sp.sow_date), tasks["sow"]))
        elif sp.plant_date and "plant" in tasks:
            con.execute("UPDATE task SET assigned_date=? WHERE task_id=?", (_iso(sp.plant_date), tasks["plant"]))
        if sp.plant_done and "plant" in tasks:
            con.execute("UPDATE task SET completed_date=? WHERE task_id=?", (_iso(sp.plant_date), tasks["plant"]))
        if sp.harvest_begin and sp.plant_date:
            dtm = max((sp.harvest_begin - sp.plant_date).days, 0)
            window = max((dt.date.fromisoformat(old_end) - sp.harvest_begin).days, 0)   # la fin reste celle de la base
            con.execute("UPDATE planting SET dtm=?, harvest_window=? WHERE planting_id=?", (dtm, window, pid))
        beds = Catalog(con).beds()
        wanted = next((n for n in sp.beds if n in beds), None)
        have = [r["name"] for r in con.execute("""SELECT l.name FROM planting_location pl
                                                  JOIN location l USING (location_id) WHERE pl.planting_id=?""", (pid,))]
        if wanted and have and wanted.upper() not in {h.upper() for h in have}:
            details.append(f"emplacement : le journal indique {wanted}, la base {', '.join(have)} → base conservée")
        _note(con, pid, sp, [])
        after = dict(con.execute("SELECT * FROM planting_view WHERE planting_id=?", (pid,)).fetchone())
    changes = []
    for key, name in (("sowing_date", "semis"), ("planting_date", "plantation"),
                      ("beg_harvest_date", "début récolte"), ("end_harvest_date", "fin récolte")):
        if before[key] != after[key]:
            changes.append(f"{name} {_fr(before[key])} → {_fr(after[key])}")
    return Result(f"{after['crop']} — {after['variety']}", "mise à jour", pid,
                  "; ".join(changes) or "dates identiques (tâches marquées faites)", details + sp.warnings)


# ----------------------------------------------------------------------------- feuille « Récoltes 2026 »
def compare_harvests(xlsx: str | Path, db_path: str | Path) -> dict:
    """Compare la feuille « Récoltes 2026 » avec les récoltes de la base (date + quantité + variété)."""
    from openpyxl import load_workbook
    wb = load_workbook(xlsx, data_only=True)
    sheet = next((s for s in wb.sheetnames if s.lower().startswith("récoltes")), None)
    if not sheet:
        return {"sheet": None, "rows": 0, "matched": 0, "missing": []}
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    db_rows = [(r["date"][:10], round(float(r["quantity"]), 3), r["variety"].lower())
               for r in con.execute("""SELECT h.date, h.quantity, pv.variety FROM harvest h
                                       JOIN planting_view pv USING (planting_id)""")]
    con.close()
    pool = list(db_rows)
    rows = matched = 0
    missing = []
    for r in wb[sheet].iter_rows(min_row=2, values_only=True):
        if not isinstance(r[0], dt.datetime) or r[4] is None:
            continue
        rows += 1
        item = (r[0].date().isoformat(), round(float(r[4]), 3), _text(r[2]).split(",", 1)[-1].strip().lower())
        hit = next((p for p in pool if p[0] == item[0] and p[2] == item[2]
                    and (abs(p[1] - item[1]) < 1e-6 or abs(p[1] - item[1] * 1000) < 1e-3)), None)   # base en g ou kg
        if hit:
            pool.remove(hit)
            matched += 1
        else:
            missing.append(item)
    return {"sheet": sheet, "rows": rows, "matched": matched, "missing": missing}


# ----------------------------------------------------------------------------- rapport
def build_report(xlsx_name: str, plans, skipped, results, created, harvest_check) -> str:
    out = [f"# Import du journal « {xlsx_name} »", "",
           f"Généré par `monbeaujardin/tools/import_calendrier.py` — {dt.date.today():%d/%m/%Y}.", "",
           "## Résumé", "",
           f"- Séries **créées** : {sum(r.action == 'créée' for r in results)}"
           + (f" (déjà importées, inchangées : {sum(r.action == 'déjà importée' for r in results)})"
              if any(r.action == 'déjà importée' for r in results) else ""),
           f"- Séries 2026 **mises à jour** (dates réelles, tâches faites) : {sum(r.action == 'mise à jour' for r in results)}",
           f"- Groupes de lignes **ignorés** : {len(skipped)}",
           f"- Éléments ajoutés au catalogue : {', '.join(created) if created else 'aucun'}"]
    if harvest_check.get("sheet"):
        hc = harvest_check
        out.append(f"- Feuille « {hc['sheet']} » : {hc['matched']}/{hc['rows']} récoltes déjà présentes en base"
                   + ("" if not hc["missing"] else f" ({len(hc['missing'])} absentes, voir ci-dessous)"))
    out += ["", "## Séries mises à jour", ""]
    for r in (x for x in results if x.action == "mise à jour"):
        out.append(f"- **{r.label}** (série {r.planting_id}) : {r.summary}")
        out += [f"  - {d}" for d in r.details]
    out += ["", "## Séries créées", "", "| Série | Détail |", "|---|---|"]
    for r in (x for x in results if x.action == "créée"):
        out.append(f"| {r.label} | {r.summary} · {' · '.join(r.details)} |")
    out += ["", "## Lignes non importées", "", "| Culture du journal | Raison | Lignes n° |", "|---|---|---|"]
    out += [f"| {s.label} | {s.reason} | {', '.join(map(str, s.rows))} |" for s in skipped]
    if harvest_check.get("missing"):
        out += ["", "## Récoltes de la feuille absentes de la base", ""]
        out += [f"- {d} · {q} kg · {v}" for d, q, v in harvest_check["missing"]]
    out += ["", "## Règles et limites", "",
            "- Seules les actions **faites en 2026** (colonne « Fait le ») sont importées ; les lignes seulement prévues ne le sont pas.",
            "- Une action n'est pas une série : les actions d'une même culture sont regroupées (voir l'en-tête de `monbeaujardin/tools/import_calendrier.py`).",
            "- Emplacement : seules les planches existant en base (T1R1…, T2R1…) sont renseignées ; JDP, P3, pots, serre… restent dans la note de la série.",
            "- Longueur : longueur de la planche, ou calculée d'après le nombre de plants et l'espacement de référence ; durées, espacements et rendements repris de la série la plus récente de la même culture, sinon valeurs par défaut.",
            "- Les remarques du journal (échecs, canicule…) sont conservées dans une **note** attachée à chaque série.",
            "- Les colonnes « Date 2025 / Semaine 2025 / Nb semaines estimées » (dates de l'année précédente) et les tableaux croisés (« A faire », « FAIT ») ne sont pas importés."]
    return "\n".join(out) + "\n"


# ----------------------------------------------------------------------------- ligne de commande
def run(xlsx: str | Path, db: str | Path, apply: bool, report: str | Path | None = None) -> str:
    rows = parse_liste(xlsx)
    plans, skipped = plan_import(rows)
    check = compare_harvests(xlsx, db)
    before = _catalog_names(Path(db))
    target = Path(db)
    tmp = None
    if not apply:                                              # simulation : on travaille sur une copie jetable
        tmp = Path(tempfile.mkdtemp()) / target.name
        shutil.copy(target, tmp)
        target = tmp
    import os
    os.environ.setdefault("DBGARDEN_BACKUP_DIR", str(Path(tempfile.gettempdir()) / "dbgarden-import-backups"))
    results = apply_plan(target, plans)
    _checkpoint(target)
    created = _catalog_diff(before, _catalog_names(target))
    text = build_report(Path(xlsx).name, plans, skipped, results, created, check)
    if report:
        Path(report).write_text(text, encoding="utf-8")
    if tmp:
        shutil.rmtree(tmp.parent, ignore_errors=True)
    return text


def _checkpoint(path: Path) -> None:
    """Rapatrie le journal WAL dans le fichier .db (sinon un .db copié seul serait incomplet)."""
    con = sqlite3.connect(path)
    try:
        con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        con.close()
    for suffix in ("-wal", "-shm"):
        side = Path(str(path) + suffix)
        if side.exists() and side.stat().st_size == 0:
            side.unlink()


def _catalog_names(path: Path):
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        return ({r[0] for r in con.execute("SELECT family FROM family")},
                {r[0] for r in con.execute("SELECT crop FROM crop")},
                {(r[0], r[1]) for r in con.execute("SELECT c.crop, v.variety FROM variety v JOIN crop c USING (crop_id)")})
    finally:
        con.close()


def _catalog_diff(before, after) -> list[str]:
    """Familles / cultures / variétés ajoutées au catalogue."""
    (f0, c0, v0), (f1, c1, v1) = before, after
    return ([f"famille « {x} »" for x in sorted(f1 - f0)] + [f"culture « {x} »" for x in sorted(c1 - c0)]
            + [f"variété « {v} » ({c})" for c, v in sorted(v1 - v0)])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("xlsx")
    ap.add_argument("--db", default=str(DATA_DIR / "dbgarden.db"))
    ap.add_argument("--apply", action="store_true", help="écrit dans la base (sinon simulation sur une copie)")
    ap.add_argument("--report", help="écrit le rapport Markdown dans ce fichier")
    args = ap.parse_args(argv)
    text = run(args.xlsx, args.db, args.apply, args.report)
    print(text)
    print("Base MODIFIÉE." if args.apply else "Simulation : base inchangée (ajoute --apply pour écrire).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
