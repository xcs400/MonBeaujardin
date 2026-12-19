"""Prix de vente saisis dans DBGarden comparés aux prix bio du marché (RNM FranceAgriMer).

Port de l'onglet « Prix marché bio » de l'appli Streamlit `app.py`, sans interface :
la vue (`views_analyses.py`) appelle ces fonctions, qui s'appuient sur `rnm.py` (lecture
des pages du site) et `dbgarden_db.py` (prix saisis dans la base, lecture seule).
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd

from monbeaujardin.core import dbgarden_db
from monbeaujardin.logic import rnm
from monbeaujardin.paths import DATA_DIR

MAP_FILE = Path(os.environ.get("DBGARDEN_RNM_MAP", DATA_DIR / "rnm_mapping.json"))
PRICE_BASES = {"base": "Par kg (unité de base)",
               "planting": "Par unité de la plantation (ex. par g)"}
DEFAULT_STAGE = "Grossistes"
NO_ROWS = "Page lue mais aucun tableau de prix reconnu (HTML brut dans le dossier .rnm_cache)."


# ------------------------------------------------------------------ prix DBGarden
def dbgarden_prices(path: str | Path, price_basis: str = "base") -> pd.DataFrame:
    """Prix de vente saisis dans DBGarden (culture, variété, unité, prix en €/kg pour une masse)."""
    return dbgarden_db.load_dbgarden_prices(path, price_basis)


# ------------------------------------------------------------------ correspondance
def load_mapping() -> dict[str, str]:
    try:
        data = json.loads(MAP_FILE.read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}


def save_mapping(codes: dict[str, str]) -> None:
    """Enregistre en CONSERVANT les correspondances des cultures absentes de `codes`
    (l'appli Streamlit les perdait dès qu'une culture n'avait plus de prix)."""
    merged = {**load_mapping(), **{c: (k or "").strip() for c, k in codes.items()}}
    MAP_FILE.write_text(json.dumps(dict(sorted(merged.items())), ensure_ascii=False, indent=1),
                        "utf-8")


def mapping_rows(crops: list[str]) -> list[dict]:
    """Une ligne par culture : le code enregistré, sinon le nom de produit RNM probable."""
    saved = load_mapping()
    return [{"culture": c, "code": saved.get(c, rnm.default_code(c))} for c in crops]


# ------------------------------------------------------------------ récupération
@dataclass
class Entry:
    """Résultat de la lecture d'une page produit du RNM."""
    crop: str
    code: str
    url: str
    rows: pd.DataFrame = field(default_factory=pd.DataFrame)
    when: datetime | None = None
    cached: bool = False
    error: str | None = None
    fatal: bool = False


def _read(entry: Entry, html: str, when: datetime, cached: bool) -> Entry:
    entry.rows = rnm.parse_prices(html)
    entry.when, entry.cached = when, cached
    if entry.rows.empty:
        entry.error = NO_ROWS
    return entry


def fetch_entry(crop: str, code: str, force: bool = False) -> Entry:
    """Page d'un produit (réseau ou cache de 6 h). Ne lève jamais : l'erreur est dans l'entrée.
    Bloquant (réseau, pause de politesse) : à lancer dans un thread depuis l'interface."""
    entry = Entry(crop, code, rnm.product_url(code))
    try:
        html, when, cached = rnm.fetch_html(entry.url, force)
        return _read(entry, html, when, cached)
    except rnm.RnmError as e:
        entry.error, entry.fatal = str(e), e.fatal
        return entry


def cached_entries(codes: dict[str, str]) -> dict[str, Entry]:
    """Entrées déjà présentes dans le cache disque (frais), sans aucun accès réseau."""
    out: dict[str, Entry] = {}
    for crop, code in codes.items():
        if not code:
            continue
        entry = Entry(crop, code, rnm.product_url(code))
        if hit := rnm.cached_html(entry.url):
            out[crop] = _read(entry, hit[0], hit[1], True)
    return out


def fetch_history(entry: Entry, force: bool = False) -> pd.DataFrame:
    """Historique 12 mois du produit ; lève `rnm.RnmError` si la page est inaccessible."""
    html, _, _ = rnm.fetch_html(rnm.product_url(entry.code, history=True), force)
    return rnm.parse_history(html)


def history_url(entry: Entry) -> str:
    return rnm.product_url(entry.code, history=True)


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
    """Prix DBGarden (en €/kg) face au prix bio de référence : médiane des variantes vendues au kg."""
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
                     "date": d.strftime("%d/%m/%Y") if pd.notna(d) and d is not None else "",
                     "suggestion": r["Suggestion"],
                     "url": r["Lien RNM"] if isinstance(r["Lien RNM"], str) else ""})
    return rows


# ------------------------------------------------------------------ détail d'un légume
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
                row[key] = v.strftime("%d/%m/%Y") if pd.notna(v) and v is not None else ""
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
    return ([d.strftime("%d/%m/%y") for d in piv.index],
            {str(c): [None if pd.isna(x) else round(float(x), 3) for x in piv[c]] for c in piv.columns})


def excel(cmp_df: pd.DataFrame) -> bytes:
    return dbgarden_db.to_excel_bytes({"Prix marché bio": cmp_df.drop(columns="Lien RNM")})
