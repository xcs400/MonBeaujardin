"""Prix de vente saisis dans DBGarden comparés aux prix bio du marché (RNM FranceAgriMer).

Port de l'onglet « Prix marché bio » de l'appli Streamlit `app.py`, sans interface :
la vue (`views_analyses.py`) appelle ces fonctions, qui s'appuient sur `rnm.py` (lecture
des pages du site) et `dbgarden_db.py` (prix saisis dans la base, lecture seule).
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd

from monbeaujardin.core import dbgarden_db
from monbeaujardin.logic import rnm
from monbeaujardin.paths import DATA_DIR

MAP_FILE = Path(os.environ.get("DBGARDEN_RNM_MAP", DATA_DIR / "rnm_mapping.json"))
SNAPSHOT_FILE = Path(os.environ.get("DBGARDEN_RNM_LAST", DATA_DIR / "rnm_derniere_recherche.json"))
REFERENCE_FILE = Path(os.environ.get("DBGARDEN_RNM_REFERENCE", DATA_DIR / "rnm_produits_reference.json"))
ROW_KEYS = ["libelle", "marche", "stade", "date", "unite", "taxe", "prix_moyen",
            "variation", "mini", "maxi", "qte", "bio"]
NUMERIC_KEYS = ("prix_moyen", "variation", "mini", "maxi", "qte")
PRICE_BASES = {"base": "Par kg (unité de base)",
               "planting": "Par unité de la plantation (ex. par g)"}
DEFAULT_STAGE = "Grossistes"
NO_ROWS = "Page lue mais aucun tableau de prix reconnu."


# ------------------------------------------------------------------ prix DBGarden
def dbgarden_prices(path: str | Path, price_basis: str = "base") -> pd.DataFrame:
    """Prix de vente saisis dans DBGarden (culture, variété, unité, prix en €/kg pour une masse)."""
    return dbgarden_db.load_dbgarden_prices(path, price_basis)


# ------------------------------------------------------------------ correspondance
def load_mapping() -> dict[str, str]:
    """Culture -> code(s) RNM, séparés par des virgules (« M3027, M3028 ») ou nom de produit."""
    try:
        data = json.loads(MAP_FILE.read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}


def save_mapping(codes: dict[str, str]) -> None:
    """Enregistre en CONSERVANT les correspondances des cultures absentes de `codes`
    (l'appli Streamlit les perdait dès qu'une culture n'avait plus de prix)."""
    merged = {**load_mapping(), **{c: ", ".join(rnm.split_codes(k)) for c, k in codes.items()}}
    MAP_FILE.write_text(json.dumps(dict(sorted(merged.items())), ensure_ascii=False, indent=1),
                        "utf-8")


def mapping_rows(crops: list[str], guess_for: set[str] | None = None) -> list[dict]:
    """Une ligne par culture : le code enregistré, sinon (pour les cultures de `guess_for`, toutes par
    défaut) le nom de produit RNM probable."""
    saved = load_mapping()
    return [{"culture": c, "code": saved.get(c, rnm.default_code(c)
                                              if guess_for is None or c in guess_for else "")}
            for c in crops]


# ------------------------------------------------------------------ dernière recherche enregistrée
def load_snapshot() -> dict[str, dict]:
    """Produits RNM déjà lus (code -> {code, url, name, when, rows}) ; vide si le fichier manque ou est illisible."""
    try:
        data = json.loads(SNAPSHOT_FILE.read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    products = data.get("products") if isinstance(data, dict) else None
    if not isinstance(products, dict):
        return {}
    return {str(k): v for k, v in products.items() if isinstance(v, dict) and isinstance(v.get("rows"), list)}


def save_snapshot(products: dict[str, dict]) -> None:
    SNAPSHOT_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = SNAPSHOT_FILE.with_name(SNAPSHOT_FILE.name + ".tmp")
    tmp.write_text(json.dumps({"version": 1, "products": dict(sorted(products.items()))},
                              ensure_ascii=False, indent=1), "utf-8")
    tmp.replace(SNAPSHOT_FILE)                                  # écriture atomique


def _number(value) -> float | None:
    return None if value is None or pd.isna(value) else float(value)


TEXT_KEYS = ("libelle", "marche", "stade", "unite", "taxe")


def _rows_to_json(frame: pd.DataFrame) -> list[dict]:
    out = []
    for r in frame.to_dict("records"):
        day = r.get("date")
        row = {k: "" if pd.isna(r.get(k)) else str(r.get(k)) for k in TEXT_KEYS}
        row["date"] = day.isoformat()[:10] if isinstance(day, (date, datetime)) else None
        row.update({k: _number(r.get(k)) for k in NUMERIC_KEYS}, bio=bool(r.get("bio")))
        out.append({k: row[k] for k in ROW_KEYS})
    return out


def _rows_from_json(rows: list[dict]) -> pd.DataFrame:
    records = []
    for r in rows:
        try:
            day = date.fromisoformat(r["date"]) if r.get("date") else None
        except ValueError:
            day = None
        records.append({**{k: str(r.get(k) or "") for k in TEXT_KEYS},
                        "date": day,
                        **{k: np.nan if r.get(k) is None else float(r[k]) for k in NUMERIC_KEYS},
                        "bio": bool(r.get("bio"))})
    return pd.DataFrame(records, columns=ROW_KEYS)


def _when(text: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(text) if text else None
    except ValueError:
        return None


def catalog() -> list[dict]:
    """Produits RNM déjà lus (nom, code, date du relevé, libellés de variantes), triés par nom."""
    items = [{"code": p.get("code") or k, "name": p.get("name") or p.get("code") or k,
              "url": p.get("url") or rnm.product_url(k), "when": _when(p.get("when")),
              "labels": sorted({str(r.get("libelle") or "") for r in p["rows"]} - {""})}
             for k, p in load_snapshot().items()]
    return sorted(items, key=lambda i: (rnm.default_code(i["name"]), i["code"]))


def reference_catalog() -> list[dict]:
    """Produits du catalogue RNM de référence (rnm_produits_reference.json) jamais encore lus.

    Même format que catalog() : le nom est le code lisible (« BETTERAVE-ROUGE » -> « Betterave rouge »)."""
    try:
        data = json.loads(REFERENCE_FILE.read_text("utf-8"))
        codes = data.get("produits") if isinstance(data, dict) else None
    except (OSError, ValueError):
        return []
    if not isinstance(codes, list):
        return []

    def readable(code: str) -> str:
        return " ".join(w.capitalize() for w in str(code).lower().split("-"))

    return [{"code": str(c), "name": readable(str(c)), "url": rnm.product_url(str(c)),
             "when": None, "labels": []} for c in codes]


def full_catalog() -> list[dict]:
    """Tous les choix proposés dans la correspondance : produits déjà lus, puis catalogue de
    référence jamais lu (même format que catalog(), sans doublon de code)."""
    items = catalog()
    known = {i["code"].lower() for i in items}
    return items + [i for i in reference_catalog() if i["code"].lower() not in known]


def suggestions(crop: str, items: list[dict]) -> list[dict]:
    """Produits du catalogue dont le nom ou un libellé de variante contient tous les mots de la culture."""
    return [i for i in items if rnm.matches(crop, [i["name"], *i["labels"]])]


def mapping_options(crop: str, items: list[dict], selected: list[str]) -> dict[str, str]:
    """Choix proposés pour une culture : ses codes actuels, puis les produits qui lui ressemblent,
    puis tout le catalogue. code -> libellé affiché."""
    def label(i: dict) -> str:
        return f"{i['name']} ({i['code']})"
    known = {i["code"]: i for i in items}
    options = {code: label(known[code]) if code in known else code for code in selected}
    for i in [*suggestions(crop, items), *items]:
        options.setdefault(i["code"], label(i))
    return options


# ------------------------------------------------------------------ récupération
@dataclass
class Product:
    """Une page produit du RNM : lue en direct, ou reprise de la dernière recherche si la lecture échoue."""
    code: str
    url: str
    name: str = ""
    rows: pd.DataFrame = field(default_factory=lambda: pd.DataFrame(columns=ROW_KEYS))
    when: datetime | None = None
    saved: bool = False
    error: str | None = None
    fatal: bool = False


@dataclass
class Entry:
    """Cotations d'une culture : une ou plusieurs pages produit du RNM réunies."""
    crop: str
    code: str
    url: str
    rows: pd.DataFrame = field(default_factory=pd.DataFrame)
    when: datetime | None = None
    saved: bool = False                  # données de la dernière recherche enregistrée (pas lues à l'instant)
    error: str | None = None
    fatal: bool = False
    urls: list[str] = field(default_factory=list)

    @property
    def first_code(self) -> str:
        codes = rnm.split_codes(self.code)
        return codes[0] if codes else self.code.strip()


def fetch_product(code: str) -> Product:
    """Lit une page produit en direct et l'enregistre. Ne lève jamais : en cas d'échec, l'erreur est dans le
    produit, qui reprend le dernier relevé enregistré s'il existe."""
    product = Product(code, rnm.product_url(code))
    snapshot = load_snapshot()
    try:
        html, when = rnm.fetch_html(product.url)
        rows = rnm.parse_prices(html)
        error, fatal = (NO_ROWS if rows.empty else None), False
    except rnm.RnmError as e:
        rows, when, error, fatal = pd.DataFrame(columns=ROW_KEYS), None, str(e), e.fatal
    if error is None:
        product.rows, product.when = rows, when
        product.name = rnm.product_name(rows["libelle"].tolist())
        snapshot[code] = {"code": code, "url": product.url, "name": product.name,
                          "when": when.isoformat(timespec="seconds"), "rows": _rows_to_json(rows)}
        try:
            save_snapshot(snapshot)
        except OSError as e:
            product.error = f"Relevé non enregistré : {e}"
        return product
    product.error, product.fatal = error, fatal
    if previous := snapshot.get(code):
        product.rows, product.name = _rows_from_json(previous["rows"]), previous.get("name") or ""
        product.when, product.saved = _when(previous.get("when")), True
        if product.when:
            product.error = f"{error} (relevé du {product.when:%d-%m-%Y} conservé)"
    return product


def _entry_from(crop: str, code: str, products: list[Product]) -> Entry:
    entry = Entry(crop, code, products[0].url if products else "", urls=[p.url for p in products])
    frames = [p.rows for p in products if not p.rows.empty]
    entry.rows = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=ROW_KEYS)
    entry.when = min((p.when for p in products if p.when and not p.rows.empty), default=None)
    entry.saved = bool(frames) and all(p.saved for p in products if not p.rows.empty)
    errors = [(p.code, p.error) for p in products if p.error]
    entry.error = (errors[0][1] if len(products) == 1 else " ; ".join(f"{c} : {e}" for c, e in errors)) \
        if errors else None
    entry.fatal = any(p.fatal for p in products)
    return entry


def fetch_entry(crop: str, code: str) -> Entry:
    """Pages d'une culture (un ou plusieurs codes séparés par des virgules), lues en direct et enregistrées.
    Ne lève jamais : l'erreur est dans l'entrée. Bloquant (réseau, pause de politesse) : à lancer dans un
    thread depuis l'interface."""
    products: list[Product] = []
    for one in rnm.split_codes(code):
        products.append(fetch_product(one))
        if products[-1].fatal:                                  # réseau coupé, blocage : inutile d'insister
            break
    return _entry_from(crop, code, products)


def saved_entries(codes: dict[str, str]) -> dict[str, Entry]:
    """Entrées de la dernière recherche enregistrée, sans aucun accès réseau (cultures jamais lues absentes)."""
    snapshot, out = load_snapshot(), {}
    for crop, text in codes.items():
        products = []
        for code in rnm.split_codes(text):
            if previous := snapshot.get(code):
                products.append(Product(code, rnm.product_url(code), previous.get("name") or "",
                                        _rows_from_json(previous["rows"]), _when(previous.get("when")), True))
        if products:
            out[crop] = _entry_from(crop, text, products)
    return out


def fetch_history(entry: Entry) -> pd.DataFrame:
    """Historique 12 mois du produit ; lève `rnm.RnmError` si la page est inaccessible."""
    html, _ = rnm.fetch_html(rnm.product_url(entry.first_code, history=True))
    return rnm.parse_history(html)


def history_url(entry: Entry) -> str:
    return rnm.product_url(entry.first_code, history=True)


# ------------------------------------------------------------------ comparaison
def usable(entries: dict[str, Entry]) -> dict[str, Entry]:
    return {c: e for c, e in entries.items() if not e.rows.empty}


def errors(entries: dict[str, Entry]) -> dict[str, Entry]:
    return {c: e for c, e in entries.items() if e.error}


def stages(entries: dict[str, Entry]) -> list[str]:
    """Stades de cotation bio disponibles (expédition, grossistes, détail…)."""
    return sorted({s for e in usable(entries).values()
                   for s in e.rows.loc[e.rows["bio"], "stade"] if s})


def default_stage(stage_list: list[str]) -> str | None:
    return DEFAULT_STAGE if DEFAULT_STAGE in stage_list else (stage_list[0] if stage_list else None)


COMPARE_COLUMNS = ["Culture", "Variété", "Prix DBGarden (€/kg)", "Prix marché bio (€/kg)",
                   "Écart (€)", "Écart (%)", "Min–max marché", "Variantes", "Cotation du",
                   "Suggestion", "Lien RNM"]


def compare(qp: pd.DataFrame, entries: dict[str, Entry], stage: str | None,
            excluded: dict[str, set[str]] | None = None, tolerance_pct: float = 10) -> pd.DataFrame:
    """Prix DBGarden (en €/kg) face au prix bio de référence : médiane des variantes vendues au kg.
    Les cultures dont les cotations sont connues mais qui n'ont aucun prix saisi forment des lignes sans variété."""
    excluded = excluded or {}
    fetched = usable(entries)
    out = []
    for _, q in qp[qp["unite"] == "kg"].iterrows():
        d = fetched.get(q["culture"])
        ref = rnm.reference_price(d.rows, stage, set(excluded.get(q["culture"], ()))) if d else None
        pm = ref["prix"] if ref else np.nan
        out.append({"Culture": q["culture"], "Variété": q["variete"],
                    "Prix DBGarden (€/kg)": q["prix_dbgarden"],
                    "Prix marché bio (€/kg)": round(pm, 2) if ref else np.nan,
                    "Écart (€)": round(q["prix_dbgarden"] - pm, 2) if ref else np.nan,
                    "Écart (%)": round(100 * (q["prix_dbgarden"] - pm) / pm, 1) if ref else np.nan,
                    "Min–max marché": f"{ref['mini']:.2f} – {ref['maxi']:.2f}" if ref else "",
                    "Variantes": ref["n"] if ref else 0,
                    "Cotation du": ref["date"] if ref else None,
                    "Suggestion": rnm.suggestion(q["prix_dbgarden"], pm if ref else None, tolerance_pct),
                    "Lien RNM": d.url if d else None})
    priced = set(qp["culture"])
    for crop in sorted(set(fetched) - priced):                  # cotations connues, aucun prix saisi
        d = fetched[crop]
        ref = rnm.reference_price(d.rows, stage, set(excluded.get(crop, ())))
        out.append({"Culture": crop, "Variété": "", "Prix DBGarden (€/kg)": np.nan,
                    "Prix marché bio (€/kg)": round(ref["prix"], 2) if ref else np.nan,
                    "Écart (€)": np.nan, "Écart (%)": np.nan,
                    "Min–max marché": f"{ref['mini']:.2f} – {ref['maxi']:.2f}" if ref else "",
                    "Variantes": ref["n"] if ref else 0, "Cotation du": ref["date"] if ref else None,
                    "Suggestion": "— prix de vente non saisi" if ref else "— pas de prix bio",
                    "Lien RNM": d.url})
    return pd.DataFrame(out, columns=COMPARE_COLUMNS)


def not_compared(qp: pd.DataFrame) -> list[str]:
    """Variétés non comparées : prix exprimé dans une unité autre que le kg."""
    return [f"{r.variete} ({r.unite})" for r in qp[qp["unite"] != "kg"].itertuples()]


def compare_rows(cmp_df: pd.DataFrame, fmt: Callable[[float, int], str]) -> list[dict]:
    """Lignes pour `ui.table` : nombres au format français, signe explicite sur les écarts."""
    def num(x, nd, signed=False):
        if pd.isna(x):
            return ""
        s = fmt(abs(float(x)), nd)
        return (("+" if x > 0 else "−" if x < 0 else "") + s) if signed else fmt(float(x), nd)

    rows = []
    for i, r in cmp_df.iterrows():
        d = r["Cotation du"]
        rows.append({"_id": i, "culture": r["Culture"], "variete": r["Variété"],
                     "prix_dbgarden": num(r["Prix DBGarden (€/kg)"], 2),
                     "prix_marche": num(r["Prix marché bio (€/kg)"], 2),
                     "ecart": num(r["Écart (€)"], 2, True),
                     "ecart_pct": num(r["Écart (%)"], 1, True) + (" %" if pd.notna(r["Écart (%)"]) else ""),
                     "minmax": r["Min–max marché"], "n": int(r["Variantes"]),
                     "date": d.strftime("%d-%m-%Y") if pd.notna(d) and d is not None else "",
                     "suggestion": r["Suggestion"],
                     "url": r["Lien RNM"] if isinstance(r["Lien RNM"], str) else ""})
    return rows


# ------------------------------------------------------------------ détail d'un légume
def reference_for_crop(crop: str) -> dict | None:
    """Prix bio de référence d'une culture d'après la dernière recherche enregistrée (aucun accès réseau).

    Retourne {"entry": cotations, "lines": [{"stade", "prix", "mini", "maxi", "n", "date"}…]} avec un prix
    (médiane des variantes vendues au kg) par stade de cotation, le stade par défaut en premier ;
    None si la culture n'a pas de produit RNM associé, n'a jamais été lue ou n'a pas de prix bio au kg."""
    codes = load_mapping().get(crop) or rnm.default_code(crop)
    entry = saved_entries({crop: codes}).get(crop)
    if entry is None or entry.rows.empty:
        return None
    stage_list = sorted({st for st in entry.rows.loc[entry.rows["bio"], "stade"] if st})
    first = default_stage(stage_list)
    lines = []
    for stage in sorted(stage_list, key=lambda st: (st != first, st)):
        if ref := rnm.reference_price(entry.rows, stage):
            lines.append({"stade": stage, **ref})
    return {"entry": entry, "lines": lines} if lines else None


def variants(entry: Entry) -> list[str]:
    """Variantes vendues au kg (celles qu'on peut exclure du prix de référence)."""
    r = entry.rows
    return sorted(r.loc[r["unite"] == "kg", "libelle"].unique())


def detail(entry: Entry, stage: str | None, excluded: set[str], conventional: bool) -> pd.DataFrame:
    """Cotations affichées pour un légume, avec la colonne « Dans la référence »."""
    rows = entry.rows if conventional else entry.rows[entry.rows["bio"]]
    return rows.assign(dans_ref=(rows["bio"] & (rows["unite"] == "kg") & (rows["stade"] == stage)
                                 & ~rows["libelle"].isin(excluded)))


DETAIL_LABELS = {"libelle": "Variante", "stade": "Stade", "marche": "Marché", "date": "Date",
                 "unite": "Unité", "taxe": "HT/TTC", "prix_moyen": "Prix moyen",
                 "variation": "Variation", "mini": "Mini", "maxi": "Maxi", "qte": "Qté",
                 "bio": "Bio", "dans_ref": "Dans la référence"}


def detail_rows(frame: pd.DataFrame, fmt: Callable[[float, int], str]) -> list[dict]:
    rows = []
    for i, (_, r) in enumerate(frame.iterrows()):
        row = {"_id": i}
        for key in DETAIL_LABELS:
            v = r[key]
            if key in ("prix_moyen", "variation", "mini", "maxi", "qte"):
                row[key] = "" if pd.isna(v) else fmt(float(v), 2)
            elif key == "date":
                row[key] = v.strftime("%d-%m-%Y") if pd.notna(v) and v is not None else ""
            elif key in ("bio", "dans_ref"):
                row[key] = "✓" if bool(v) else ""
            else:
                row[key] = "" if v is None else str(v)
        rows.append(row)
    return rows


def history_series(hist: pd.DataFrame) -> tuple[list[str], dict[str, list[float | None]]]:
    """Séries bio (à défaut toutes) de l'historique, alignées sur les dates : prêt pour un graphique."""
    if hist.empty:
        return [], {}
    names = [s for s in hist["serie"].unique() if rnm.BIO_RE.search(s)] or list(hist["serie"].unique())
    piv = hist[hist["serie"].isin(names)].pivot_table(index="date", columns="serie", values="prix"
                                                      ).sort_index()
    return ([d.strftime("%d-%m-%Y") for d in piv.index],
            {str(c): [None if pd.isna(x) else round(float(x), 3) for x in piv[c]] for c in piv.columns})


def excel(cmp_df: pd.DataFrame) -> bytes:
    return dbgarden_db.to_excel_bytes({"Prix marché bio": cmp_df.drop(columns="Lien RNM")})
