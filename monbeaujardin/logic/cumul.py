"""Cumul des récoltes (port de l'appli Streamlit `app.py`) : logique sans interface.

S'appuie sur `dbgarden_db` (lecture seule de la base, rapports pandas). Ce module ne
connaît ni NiceGUI ni la base ouverte : la vue lui passe le chemin et les filtres.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import pandas as pd

from monbeaujardin.core import dbgarden_db

CATEGORIES = {"famille": "Famille botanique", "culture": "Culture (légume)"}
KIND_COL = "Type"                       # detail | soustotal | total


@dataclass
class Filters:
    """Filtres du cumul. `year=None` : toutes les années."""
    category: str = "famille"
    year: int | None = None
    families: list[str] = field(default_factory=list)
    crops: list[str] = field(default_factory=list)
    price_basis: str = "base"           # "base" (€/kg) ou "planting" (€/unité de la plantation)
    include_paths: bool = False


def load(path: str | Path, price_basis: str = "base", include_paths: bool = False) -> pd.DataFrame:
    """Toutes les récoltes de la base (quantités g -> kg, CA, surface)."""
    return dbgarden_db.load_harvests(path, price_basis, include_paths)


def years(df: pd.DataFrame) -> list[int]:
    return sorted(int(y) for y in df["annee"].unique()) if not df.empty else []


def by_period(df: pd.DataFrame, year: int | None) -> pd.DataFrame:
    return df if year is None or df.empty else df[df["annee"] == year]


def apply_filters(df: pd.DataFrame, flt: Filters) -> pd.DataFrame:
    """Période, familles et cultures ; une liste vide = pas de filtre."""
    f = by_period(df, flt.year)
    if flt.families:
        f = f[f["famille"].isin(flt.families)]
    if flt.crops:
        f = f[f["culture"].isin(flt.crops)]
    return f


def options(df: pd.DataFrame, year: int | None) -> dict[str, list[str]]:
    """Familles et cultures proposées (celles de la période choisie)."""
    p = by_period(df, year)
    return {"families": sorted(p["famille"].unique()), "crops": sorted(p["culture"].unique())}


@dataclass
class Reports:
    report: pd.DataFrame
    financial: pd.DataFrame
    yields: pd.DataFrame
    detail: pd.DataFrame


def detail_frame(f: pd.DataFrame) -> pd.DataFrame:
    """Une ligne par récolte, la plus récente d'abord (feuille « Détail » de l'export)."""
    d = (f[["date", "famille", "culture", "variete", "quantite", "unite", "ca",
            "emplacements", "planting_id"]]
         .rename(columns={"date": "Date", "famille": "Famille", "culture": "Culture",
                          "variete": "Variété", "quantite": "Quantité", "unite": "Unité",
                          "ca": "CA (€)", "emplacements": "Emplacements",
                          "planting_id": "Plantation"})
         .sort_values("Date", ascending=False))
    d["Date"] = d["Date"].dt.date
    d["CA (€)"] = d["CA (€)"].round(2)
    return d


def build_reports(f: pd.DataFrame, category: str) -> Reports:
    return Reports(dbgarden_db.build_report(f, category),
                   dbgarden_db.build_financial_report(f, category),
                   dbgarden_db.build_yield_report(f, category),
                   detail_frame(f))


def kpis(f: pd.DataFrame, rep: Reports, category: str) -> dict:
    """Chiffres clés : jamais de somme entre unités différentes (kg, botte, pièce…)."""
    totals = rep.report[rep.report[KIND_COL] == "total"]
    ca = float(rep.financial.loc[rep.financial[KIND_COL] == "total", "CA (€)"].iloc[0])
    surface = float(f.drop_duplicates("planting_id")["surface_m2"].sum())
    return {"recoltes": int(len(f)), "categories": int(f[category].nunique()),
            "totaux": [(str(r["Unité"]), float(r["Quantité"])) for _, r in totals.iterrows()],
            "ca": ca, "surface": surface, "ca_m2": ca / surface if surface else None}


def missing_prices(f: pd.DataFrame) -> list[str]:
    """Variétés dont le prix est absent (leur CA est compté à 0 €)."""
    p = f.drop_duplicates("planting_id")
    return sorted(p.loc[p["prix"].fillna(0) <= 0, "variete"].unique())


def missing_surfaces(f: pd.DataFrame) -> list[str]:
    """Variétés sans surface connue (exclues du rendement au m²)."""
    p = f.drop_duplicates("planting_id")
    return sorted(p.loc[p["surface_m2"].isna(), "variete"].unique())


# ------------------------------------------------------------------ tableaux
def table_rows(frame: pd.DataFrame, decimals: dict[str, int],
               fmt: Callable[[float, int], str]) -> tuple[list[dict], list[dict]]:
    """(colonnes, lignes) prêts pour `ui.table`.

    - clés de champ positionnelles (`c0`, `c1`…) : les libellés contiennent espaces et « € » ;
    - `_kind` conserve detail / soustotal / total pour le style ;
    - sur les lignes de détail, la catégorie n'est écrite qu'à sa première ligne.
    """
    shown = [c for c in frame.columns if c != KIND_COL]
    columns = []
    for i, c in enumerate(shown):
        numeric = pd.api.types.is_numeric_dtype(frame[c]) and c not in ("Catégorie",)
        columns.append({"name": f"c{i}", "label": c, "field": f"c{i}",
                        "align": "right" if numeric else "left"})
    rows, last_cat = [], None
    for n, (_, r) in enumerate(frame.iterrows()):
        kind = r[KIND_COL]
        row = {"_id": n, "_kind": kind}
        for i, c in enumerate(shown):
            v = r[c]
            if pd.isna(v) or v == "":
                row[f"c{i}"] = ""
            elif c in decimals:
                row[f"c{i}"] = fmt(float(v), decimals[c]) + (" %" if c == "% du CA" else "")
            else:
                row[f"c{i}"] = str(v)
        if kind == "detail":
            if r["Catégorie"] == last_cat:
                row["c0"] = ""
            last_cat = r["Catégorie"]
        else:
            last_cat = None
        rows.append(row)
    return columns, rows


# ------------------------------------------------------------------ graphiques
def evolution(f: pd.DataFrame, category: str, step: str = "mois") -> tuple[list[str], dict[str, list[float]]]:
    """Quantités récoltées en kg par période (mois ou semaine) et par catégorie."""
    kg = f[f["unite"] == "kg"]
    if kg.empty:
        return [], {}
    freq = "M" if step == "mois" else "W"
    key = kg["date"].dt.to_period(freq).dt.start_time
    piv = (kg.assign(periode=key)
           .pivot_table(index="periode", columns=category, values="quantite",
                        aggfunc="sum", fill_value=0).sort_index())
    labels = [p.strftime("%m-%Y" if step == "mois" else "%d-%m-%Y") for p in piv.index]
    return labels, {str(c): [round(float(x), 3) for x in piv[c]] for c in piv.columns}


def ranking(frame: pd.DataFrame, value_col: str, unit: str | None = None) -> tuple[list[str], list[float]]:
    """Lignes de détail triées par valeur décroissante (CA ou rendement)."""
    d = frame[frame[KIND_COL] == "detail"]
    if unit:
        d = d[d["Unité"] == unit]
    d = d.dropna(subset=[value_col]).sort_values(value_col, ascending=False)
    return [str(v) for v in d["Variété"]], [round(float(x), 3) for x in d[value_col]]


# ------------------------------------------------------------------ export
def excel(rep: Reports) -> bytes:
    return dbgarden_db.to_excel_bytes({"Récoltes": rep.report, "Financier": rep.financial,
                                   "Rendement m2": rep.yields, "Détail": rep.detail})


def financial_csv(rep: Reports) -> bytes:
    return rep.financial.drop(columns=KIND_COL).to_csv(index=False, sep=";").encode("utf-8-sig")
