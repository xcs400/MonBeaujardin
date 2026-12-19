"""Accès en lecture seule à une base DBGarden et rapports (récoltes, finances, rendement)."""
from __future__ import annotations

import sqlite3
from contextlib import closing
from io import BytesIO
from pathlib import Path

import numpy as np
import pandas as pd

# Conversion vers l'unité de base (la masse est ramenée en kg).
# Les autres unités (botte, pièce...) ne sont pas additionnables avec des kg :
# elles restent dans leur propre unité et ont leurs propres sous-totaux.
UNIT_TO_BASE = {"g": (0.001, "kg"), "kg": (1.0, "kg")}

HARVEST_SQL = """
SELECT h.harvest_id,
       h.date,
       h.quantity,
       u.abbreviation AS unit_raw,
       p.planting_id,
       p.code          AS planting_code,
       p.average_price AS prix,
       f.family        AS famille,
       cr.crop         AS culture,
       v.variety       AS variete,
       (SELECT group_concat(l.name, ', ')
          FROM planting_location pl JOIN location l USING (location_id)
         WHERE pl.planting_id = p.planting_id) AS emplacements
FROM harvest h
JOIN planting p      ON p.planting_id = h.planting_id
JOIN variety v       ON v.variety_id  = p.variety_id
JOIN crop cr         ON cr.crop_id    = v.crop_id
JOIN family f        ON f.family_id   = cr.family_id
LEFT JOIN unit u     ON u.unit_id     = p.unit_id
ORDER BY h.date, f.family, cr.crop
"""

SURFACE_SQL = """
SELECT p.planting_id,
       p.surface  AS p_surface,
       pl.length  AS pl_length,
       pl.surface AS pl_surface,
       ly.bed_width,
       l.path_width
FROM planting p
LEFT JOIN planting_location pl ON pl.planting_id = p.planting_id
LEFT JOIN location l           ON l.location_id  = pl.location_id
LEFT JOIN location_year ly     ON ly.location_id = pl.location_id AND ly.year = COALESCE(
     (SELECT MAX(y.year) FROM location_year y WHERE y.location_id = pl.location_id
         AND y.year <= CAST(substr((SELECT pv.planting_date FROM planting_view pv
                                  WHERE pv.planting_id = p.planting_id), 1, 4) AS INTEGER)),
     (SELECT MIN(y.year) FROM location_year y WHERE y.location_id = pl.location_id))
"""


def connect_ro(path: str | Path) -> sqlite3.Connection:
    """Ouvre la base en lecture seule, sans jamais écrire ni garder de verrou.

    À utiliser avec `closing(...)` : la connexion est fermée dès la lecture terminée,
    ce qui laisse DBGarden (ou toute autre appli) libre d'écrire dans le fichier.
    """
    p = Path(path).expanduser().resolve()
    if not p.is_file():
        raise FileNotFoundError(f"Base introuvable : {p}")
    con = sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True, timeout=10)
    con.execute("PRAGMA query_only = ON")
    return con


def load_surfaces(con: sqlite3.Connection, include_paths: bool = False) -> pd.DataFrame:
    """Surface cultivée (m²) par plantation.

    Pour chaque emplacement occupé : surface saisie si elle existe, sinon
    longueur occupée × largeur de planche (+ largeur d'allée si include_paths).
    À défaut d'emplacement exploitable, on retombe sur planting.surface.
    Surface inconnue -> NaN (la plantation est alors ignorée dans les rendements).
    """
    s = pd.read_sql_query(SURFACE_SQL, con)
    width = s["bed_width"] + (s["path_width"].fillna(0) if include_paths else 0)
    area = np.where(s["pl_surface"] > 0, s["pl_surface"], s["pl_length"] * width)
    s["area"] = pd.to_numeric(area)
    g = s.groupby("planting_id").agg(loc_area=("area", lambda x: x.sum(min_count=1)),
                                     p_surface=("p_surface", "first")).reset_index()
    g["surface_m2"] = g["loc_area"].where(
        g["loc_area"].notna(), g["p_surface"].where(g["p_surface"] > 0))
    return g[["planting_id", "surface_m2"]]


def load_harvests(path: str | Path, price_basis: str = "base",
                  include_paths: bool = False) -> pd.DataFrame:
    """Toutes les récoltes, quantités normalisées (g -> kg), avec CA et surface.

    price_basis :
      "base"     -> le prix est un prix par unité de base (€/kg pour une masse) ;
      "planting" -> le prix est par unité saisie sur la plantation (ex. €/g).
    """
    with closing(connect_ro(path)) as con:
        df = pd.read_sql_query(HARVEST_SQL, con)
        surf = load_surfaces(con, include_paths)
    if df.empty:
        return df.assign(unite=[], quantite=[], ca=[], surface_m2=[])

    df["date"] = pd.to_datetime(df["date"])
    df["annee"] = df["date"].dt.year
    df["mois"] = df["date"].dt.to_period("M").astype(str)

    raw = df["unit_raw"].fillna("?")
    df["facteur"] = raw.map(lambda u: UNIT_TO_BASE.get(u, (1.0, u))[0])
    df["unite"] = raw.map(lambda u: UNIT_TO_BASE.get(u, (1.0, u))[1])
    df["quantite"] = df["quantity"] * df["facteur"]

    prix = df["prix"].fillna(0)
    df["ca"] = (df["quantite"] if price_basis == "base" else df["quantity"]) * prix
    return df.merge(surf, on="planting_id", how="left")


# ------------------------------------------------------------------ hiérarchie
def _walk(df, category, metrics, subtotal_by_unit, total_label="TOTAL GÉNÉRAL"):
    """Lignes détail (culture/variété/unité) + sous-totaux par catégorie + total."""
    cat_col = "famille" if category == "famille" else "culture"
    rows = []

    def add(label, cu, va, kind, g):
        rows.append({"Catégorie": label, "Culture": cu, "Variété": va,
                     "Type": kind, **metrics(g)})

    def splits(frame):
        return [g for _, g in frame.groupby("unite", sort=True)] if subtotal_by_unit \
            else [frame]

    for cat, sub in df.groupby(cat_col, sort=True):
        for (cu, va, _), g in sub.groupby(["culture", "variete", "unite"], sort=True):
            add(cat, cu, va, "detail", g)
        for g in splits(sub):
            add(f"Sous-total {cat}", "", "", "soustotal", g)
    for g in splits(df):
        add(total_label, "", "", "total", g)
    return rows


def _qty_unit(g):
    """(quantité, unité) ; unité « mixte » si plusieurs unités (non additionnables)."""
    units = g["unite"].unique()
    return (g["quantite"].sum(), units[0]) if len(units) == 1 else (np.nan, "mixte")


# ------------------------------------------------------------------ rapports
def build_report(df: pd.DataFrame, category: str = "famille") -> pd.DataFrame:
    """Récoltes : sous-totaux par catégorie (famille ou culture) et total général."""
    cols = ["Catégorie", "Culture", "Variété", "Nb récoltes", "Quantité", "Unité", "Type"]
    if df.empty:
        return pd.DataFrame(columns=cols)

    def m(g):
        return {"Nb récoltes": len(g), "Quantité": round(g["quantite"].sum(), 3),
                "Unité": g["unite"].iloc[0]}

    return pd.DataFrame(_walk(df, category, m, True))[cols]


def build_financial_report(df: pd.DataFrame, category: str = "famille") -> pd.DataFrame:
    """Chiffre d'affaires par variété, sous-totaux par catégorie, total consolidé.

    Le CA est une somme d'euros : les sous-totaux et le total additionnent donc
    toutes les unités. La quantité n'est affichée que si l'unité est unique.
    """
    cols = ["Catégorie", "Culture", "Variété", "Quantité", "Unité",
            "Prix moyen (€/unité)", "CA (€)", "% du CA", "Type"]
    if df.empty:
        return pd.DataFrame(columns=cols)
    total = df["ca"].sum()

    def m(g):
        q, u = _qty_unit(g)
        ca = g["ca"].sum()
        return {"Quantité": round(q, 3) if pd.notna(q) else np.nan, "Unité": u,
                "Prix moyen (€/unité)": round(ca / q, 2) if q and pd.notna(q) else np.nan,
                "CA (€)": round(ca, 2),
                "% du CA": round(100 * ca / total, 1) if total else np.nan}

    return pd.DataFrame(_walk(df, category, m, False, "TOTAL CONSOLIDÉ"))[cols]


def build_yield_report(df: pd.DataFrame, category: str = "famille") -> pd.DataFrame:
    """Rendement au m² par variété (sous-totaux par catégorie et par unité).

    Chaque plantation n'est comptée qu'une fois pour la surface. Les plantations
    sans surface connue sont exclues du rendement (sinon il serait surestimé).
    """
    cols = ["Catégorie", "Culture", "Variété", "Plantations", "Surface (m²)",
            "Quantité", "Unité", "Rendement (unité/m²)", "CA (€/m²)", "Type"]
    if df.empty:
        return pd.DataFrame(columns=cols)

    def m(g):
        known = g[g["surface_m2"].notna()]
        surf = known.drop_duplicates("planting_id")["surface_m2"].sum()
        q = known["quantite"].sum()
        return {"Plantations": g["planting_id"].nunique(),
                "Surface (m²)": round(surf, 2) if surf else np.nan,
                "Quantité": round(g["quantite"].sum(), 3), "Unité": g["unite"].iloc[0],
                "Rendement (unité/m²)": round(q / surf, 3) if surf else np.nan,
                "CA (€/m²)": round(known["ca"].sum() / surf, 2) if surf else np.nan}

    return pd.DataFrame(_walk(df, category, m, True))[cols]


# ------------------------------------------------------------------ export
def to_excel_bytes(sheets: dict[str, pd.DataFrame]) -> bytes:
    """Classeur Excel ; les feuilles ayant une colonne « Type » ont leurs
    sous-totaux (vert clair) et totaux (vert) en gras."""
    from openpyxl.styles import Font, PatternFill

    fill = {"soustotal": "E8F0E3", "total": "C9DDB8"}
    buf = BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl", date_format="DD-MM-YYYY",
                        datetime_format="DD-MM-YYYY HH:MM") as xw:
        for name, frame in sheets.items():
            kinds = frame["Type"].tolist() if "Type" in frame else []
            frame.drop(columns="Type", errors="ignore").to_excel(
                xw, sheet_name=name, index=False)
            ws = xw.sheets[name]
            for i, t in enumerate(kinds, start=2):
                if t in fill:
                    for cell in ws[i]:
                        cell.font = Font(bold=True)
                        cell.fill = PatternFill("solid", fgColor=fill[t])
            for col in ws.columns:
                w = max(len(str(c.value)) if c.value is not None else 0 for c in col)
                ws.column_dimensions[col[0].column_letter].width = min(w + 2, 40)
    return buf.getvalue()


# ------------------------------------------------------------------ prix saisis dans DBGarden
PRICE_SQL = """
SELECT cr.crop AS culture, v.variety AS variete, u.abbreviation AS unit_raw,
       AVG(p.average_price) AS prix, COUNT(*) AS nb_plantations
FROM planting p
JOIN variety v   ON v.variety_id = p.variety_id
JOIN crop cr     ON cr.crop_id   = v.crop_id
LEFT JOIN unit u ON u.unit_id    = p.unit_id
WHERE p.average_price > 0
GROUP BY cr.crop, v.variety, u.abbreviation
ORDER BY cr.crop, v.variety
"""


def load_dbgarden_prices(path: str | Path, price_basis: str = "base") -> pd.DataFrame:
    """Prix de vente saisis dans DBGarden, par variété, ramenés en €/kg quand c'est une masse.

    price_basis "planting" : le prix est par unité de la plantation (un prix « par g »
    est alors multiplié par 1000 pour obtenir des €/kg) ; "base" : déjà par kg.
    """
    with closing(connect_ro(path)) as con:
        df = pd.read_sql_query(PRICE_SQL, con)
    raw = df["unit_raw"].fillna("?")
    mult = np.where((raw == "g") & (price_basis == "planting"), 1000.0, 1.0)
    df["unite"] = raw.map(lambda u: UNIT_TO_BASE.get(u, (1.0, u))[1])
    df["prix_dbgarden"] = (df["prix"] * mult).round(2)
    return df[["culture", "variete", "unite", "prix_dbgarden", "nb_plantations"]]
