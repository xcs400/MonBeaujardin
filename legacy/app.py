"""Application Streamlit : récoltes, finances et rendement DBGarden par catégorie de légume.

Lancement (depuis la racine du dépôt) :  streamlit run legacy/app.py
"""
import sys
from pathlib import Path

# Permet `streamlit run legacy/app.py` depuis la racine : le paquet monbeaujardin doit être importable.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import tempfile

import json

import numpy as np
import pandas as pd
import streamlit as st

from monbeaujardin.logic import rnm
from monbeaujardin.paths import DATA_DIR, PROJECT_ROOT
from monbeaujardin.core.dbgarden_db import (build_financial_report, build_report, build_yield_report,
                     load_harvests, load_dbgarden_prices, to_excel_bytes)

MAP_FILE = DATA_DIR / "rnm_mapping.json"
CONFIG_FILE = PROJECT_ROOT / "config.json"


def load_config() -> dict:
    try:
        return json.loads(CONFIG_FILE.read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def save_config(cfg: dict) -> None:
    CONFIG_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=1), "utf-8")

st.set_page_config(page_title="DBGarden – Récoltes", page_icon="🥕", layout="wide")
st.title("🥕 DBGarden – Récoltes, finances et rendement")

# ---------------------------------------------------------------- source
with st.sidebar:
    st.header("Base de données")
    uploaded = st.file_uploader("Importer un fichier DBGarden", type=["db", "sqlite", "sqlite3"])
    cfg = load_config()
    default_path = cfg.get("db_path") or str(DATA_DIR / "dbgarden.db")
    path = st.text_input("…ou chemin du fichier", default_path,
                         help="Mémorisé dans config.json dès qu'il pointe vers un fichier valide.").strip().strip('"')
    if path and Path(path).is_file() and path != cfg.get("db_path") and uploaded is None:
        save_config({**cfg, "db_path": path})
    st.button("🔄 Relire la base", help="Recharge les données (la base est relue "
                                         "aussi à chaque rafraîchissement de la page).")

    if uploaded is not None:
        tmp = Path(tempfile.gettempdir()) / f"dbgarden_upload_{uploaded.file_id}.db"
        tmp.write_bytes(uploaded.getvalue())
        path = str(tmp)

    st.header("Calculs")
    price_basis = st.radio(
        "Le prix de vente est exprimé…", ["base", "planting"],
        format_func=lambda x: {"base": "par kg (unité de base)",
                               "planting": "par unité de la plantation (ex. par g)"}[x],
        help="Dans DBGarden, le prix se rapporte à l'unité choisie sur la plantation. "
             "Si une culture est saisie en g avec un prix de 3, c'est presque sûrement "
             "3 €/kg : garde alors « par kg ».")
    include_paths = st.checkbox(
        "Inclure les allées dans la surface", value=False,
        help="Surface = longueur × (largeur de planche + largeur d'allée).")


# Pas de cache : la base peut être modifiée par une autre appli (DBGarden) à tout moment,
# et la relire prend quelques millisecondes. La connexion est fermée aussitôt après.
def _load(p: str, basis: str, paths: bool) -> pd.DataFrame:
    return load_harvests(p, basis, paths)


def _qprices(p: str, basis: str) -> pd.DataFrame:
    return load_dbgarden_prices(p, basis)


try:
    df = _load(path, price_basis, include_paths)
except Exception as e:  # base absente, fichier non DBGarden, etc.
    st.error(f"Impossible de lire la base : {e}")
    st.stop()

if df.empty:
    st.info("Aucune récolte enregistrée dans cette base.")
    st.stop()

# ---------------------------------------------------------------- filtres
with st.sidebar:
    st.header("Filtres")
    category = st.radio("Catégorie de légume", ["famille", "culture"],
                        format_func=lambda x: {"famille": "Famille botanique",
                                               "culture": "Culture (légume)"}[x])
    dmin, dmax = df["date"].min().date(), df["date"].max().date()
    period = st.date_input("Période", (dmin, dmax), min_value=dmin, max_value=dmax)
    families = st.multiselect("Familles", sorted(df["famille"].unique()))
    crops = st.multiselect("Cultures", sorted(df["culture"].unique()))

mask = pd.Series(True, index=df.index)
if isinstance(period, tuple) and len(period) == 2:
    mask &= df["date"].dt.date.between(*period)
if families:
    mask &= df["famille"].isin(families)
if crops:
    mask &= df["culture"].isin(crops)
f = df[mask]

if f.empty:
    st.warning("Aucune récolte pour ces filtres.")
    st.stop()


def style(frame: pd.DataFrame, number_formats: dict):
    def row_style(row):
        if row["Type"] == "total":
            return ["font-weight:bold; background-color:#c9ddb8; color:#1b2a12"] * len(row)
        if row["Type"] == "soustotal":
            return ["font-weight:bold; background-color:#e8f0e3; color:#1b2a12"] * len(row)
        return [""] * len(row)
    return frame.style.apply(row_style, axis=1).format(number_formats, na_rep="")


def show(frame: pd.DataFrame, number_formats: dict):
    st.dataframe(style(frame, number_formats), hide_index=True, width="stretch",
                 height=min(80 + 35 * len(frame), 700), column_config={"Type": None})


# ---------------------------------------------------------------- calculs
report = build_report(f, category)
fin = build_financial_report(f, category)
yld = build_yield_report(f, category)

plantings = f.drop_duplicates("planting_id")
surface_total = plantings["surface_m2"].sum()
ca_total = fin.loc[fin["Type"] == "total", "CA (€)"].iloc[0]  # même valeur que le tableau

totals = report[report["Type"] == "total"]
cols = st.columns(len(totals) + 4)
cols[0].metric("Récoltes", len(f))
cols[1].metric("Catégories", f[category].nunique())
for c, (_, r) in zip(cols[2:], totals.iterrows()):
    c.metric(f"Total ({r['Unité']})", f"{r['Quantité']:,.2f}".replace(",", " "))
cols[-2].metric("Chiffre d'affaires", f"{ca_total:,.2f} €".replace(",", " "))
cols[-1].metric("CA au m²", f"{ca_total / surface_total:,.2f} €".replace(",", " ")
                if surface_total else "n/d")

tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs(
    ["📊 Récoltes", "💶 Financier", "📐 Rendement au m²", "📅 Évolution", "🧾 Détail",
     "🏷️ Prix marché bio"])
cmp_df = None   # tableau de comparaison des prix (rempli dans l'onglet 6, exporté en Excel)

# ---------------------------------------------------------------- récoltes
with tab1:
    show(report, {"Quantité": "{:,.2f}"})
    st.caption("Les grammes sont convertis en kg. Les autres unités (botte, pièce…) "
               "ont leurs propres sous-totaux et ne sont jamais additionnées aux kg.")

# ---------------------------------------------------------------- financier
with tab2:
    st.subheader("Chiffre d'affaires par variété")
    show(fin, {"Quantité": "{:,.2f}", "Prix moyen (€/unité)": "{:,.2f}",
               "CA (€)": "{:,.2f}", "% du CA": "{:.1f} %"})
    missing = plantings[plantings["prix"].fillna(0) <= 0]
    if not missing.empty:
        st.warning("Prix de vente manquant (CA compté à 0 €) pour : "
                   + ", ".join(sorted(missing["variete"].unique())))
    st.caption("Le CA est une somme d'euros : sous-totaux et total consolidé "
               "additionnent toutes les unités. CA = quantité récoltée × prix moyen "
               "saisi sur la plantation (en €).")
    det = fin[fin["Type"] == "detail"].sort_values("CA (€)", ascending=False)
    if len(det) > 1:
        st.bar_chart(det.set_index("Variété")["CA (€)"])

# ---------------------------------------------------------------- rendement
with tab3:
    st.subheader("Rendement au m² par variété")
    show(yld, {"Surface (m²)": "{:,.2f}", "Quantité": "{:,.2f}",
               "Rendement (unité/m²)": "{:,.2f}", "CA (€/m²)": "{:,.2f}"})
    no_surf = plantings[plantings["surface_m2"].isna()]
    if not no_surf.empty:
        st.warning("Surface inconnue (plantation exclue du rendement) pour : "
                   + ", ".join(sorted(no_surf["variete"].unique())))
    st.caption("Surface = longueur occupée × largeur de planche de chaque emplacement "
               "(allées en option). Chaque plantation n'est comptée qu'une fois. "
               "Si tu filtres sur une période, le rendement porte sur les récoltes "
               "de cette période seulement, pour la surface totale de la plantation.")
    det = yld[(yld["Type"] == "detail") & (yld["Unité"] == "kg")]
    if len(det) > 1:
        st.bar_chart(det.set_index("Variété")["Rendement (unité/m²)"])

# ---------------------------------------------------------------- évolution
with tab4:
    kg = f[f["unite"] == "kg"]
    if kg.empty:
        st.info("Aucune récolte en kg à représenter.")
    else:
        step = st.radio("Regrouper par", ["mois", "semaine"], horizontal=True)
        key = kg["date"].dt.to_period("M" if step == "mois" else "W").dt.start_time
        piv = (kg.assign(periode=key).pivot_table(index="periode", columns=category,
                                                  values="quantite", aggfunc="sum",
                                                  fill_value=0))
        st.subheader(f"Quantités récoltées (kg) par {step}")
        st.bar_chart(piv)
        st.subheader("Répartition par catégorie (kg)")
        st.bar_chart(kg.groupby(category)["quantite"].sum().sort_values(ascending=False))

# ---------------------------------------------------------------- détail
with tab5:
    detail = (f[["date", "famille", "culture", "variete", "quantite", "unite", "ca",
                 "emplacements", "planting_id"]]
              .rename(columns={"date": "Date", "famille": "Famille", "culture": "Culture",
                               "variete": "Variété", "quantite": "Quantité", "unite": "Unité",
                               "ca": "CA (€)", "emplacements": "Emplacements",
                               "planting_id": "Plantation"})
              .sort_values("Date", ascending=False))
    detail["Date"] = detail["Date"].dt.date
    detail["CA (€)"] = detail["CA (€)"].round(2)
    st.dataframe(detail, hide_index=True, width="stretch")

# ---------------------------------------------------------------- prix marché bio
with tab6:
    st.subheader("Prix saisis dans DBGarden vs prix bio du marché (RNM FranceAgriMer)")
    qp = _qprices(path, price_basis)
    if qp.empty:
        st.info("Aucun prix de vente saisi dans DBGarden (champ « prix moyen » des plantations).")
    else:

        saved = json.loads(MAP_FILE.read_text("utf-8")) if MAP_FILE.exists() else {}
        crops_q = sorted(qp["culture"].unique())
        map_df = pd.DataFrame({"Culture": crops_q,
                               "Code RNM ou nom": [saved.get(c, rnm.default_code(c))
                                                   for c in crops_q]})
        with st.expander("🔗 Correspondance culture DBGarden → produit RNM", expanded=not saved):
            st.caption("Saisis le code de la page RNM (ex. **M3027** pour "
                       "rnm.franceagrimer.fr/prix?M3027) ou le nom du produit. "
                       "Laisse vide pour ignorer une culture.")
            edited = st.data_editor(map_df, hide_index=True, disabled=["Culture"],
                                    key="rnm_map", width="stretch")
            if st.button("💾 Enregistrer la correspondance"):
                MAP_FILE.write_text(json.dumps(
                    dict(zip(edited["Culture"], edited["Code RNM ou nom"].fillna("").str.strip())),
                    ensure_ascii=False, indent=1), "utf-8")
                st.success("Correspondance enregistrée.")
        codes = dict(zip(edited["Culture"], edited["Code RNM ou nom"].fillna("").str.strip()))

        c1, c2, c3 = st.columns([2, 2, 3])
        force = c1.checkbox("Ignorer le cache (6 h)")
        go = c2.button("🔄 Récupérer les prix en direct", type="primary")
        seuil = c3.slider("Écart toléré (%)", 0, 50, 10)

        store = st.session_state.setdefault("rnm", {})
        if go:
            todo = {c: k for c, k in codes.items() if k}
            bar = st.progress(0.0, text="Lecture du RNM…")
            for i, (crop, code) in enumerate(todo.items(), start=1):
                url = rnm.product_url(code)
                entry = {"rows": pd.DataFrame(), "url": url, "code": code, "when": None,
                         "cached": False, "error": None}
                try:
                    html, when, cached = rnm.fetch_html(url, force)
                    entry.update(rows=rnm.parse_prices(html), when=when, cached=cached)
                    if entry["rows"].empty:
                        entry["error"] = ("Page lue mais aucun tableau de prix reconnu "
                                          "(HTML brut dans le dossier .rnm_cache).")
                except rnm.RnmError as e:
                    entry["error"] = str(e)
                    store[crop] = entry
                    if e.fatal:
                        st.error(f"Arrêt : {e}")
                        break
                store[crop] = entry
                bar.progress(i / len(todo), text=f"{crop}…")
            bar.empty()

        fetched = {c: d for c, d in store.items() if not d["rows"].empty}
        stades = sorted({s for d in fetched.values()
                         for s in d["rows"].loc[d["rows"]["bio"], "stade"] if s})
        if not fetched:
            st.info("Clique sur « Récupérer les prix en direct » pour lire les cotations bio.")
        else:
            stade = st.selectbox("Stade de référence", stades,
                                 index=stades.index("Grossistes") if "Grossistes" in stades else 0,
                                 help="Expédition = départ ferme/station, Grossistes = marchés de "
                                      "gros, détail = prix consommateur. Prix HT sauf mention.")
            out = []
            for _, q in qp[qp["unite"] == "kg"].iterrows():
                d = fetched.get(q["culture"])
                excl = set(st.session_state.get(f"excl_{q['culture']}", []))
                ref = rnm.reference_price(d["rows"], stade, excl) if d else None
                pm = ref["prix"] if ref else np.nan
                out.append({"Culture": q["culture"], "Variété": q["variete"],
                            "Prix DBGarden (€/kg)": q["prix_dbgarden"],
                            "Prix marché bio (€/kg)": round(pm, 2) if ref else np.nan,
                            "Écart (€)": round(q["prix_dbgarden"] - pm, 2) if ref else np.nan,
                            "Écart (%)": round(100 * (q["prix_dbgarden"] - pm) / pm, 1) if ref else np.nan,
                            "Min–max marché": f"{ref['mini']:.2f} – {ref['maxi']:.2f}" if ref else "",
                            "Variantes": ref["n"] if ref else 0,
                            "Cotation du": ref["date"] if ref else None,
                            "Suggestion": rnm.suggestion(q["prix_dbgarden"], pm if ref else None, seuil),
                            "Lien RNM": d["url"] if d else None})
            cmp_df = pd.DataFrame(out)
            shown = cmp_df.copy()
            shown["Prix marché bio (€/kg)"] = [
                f"{u}#{p:.2f}" if pd.notna(p) and u else None
                for u, p in zip(shown["Lien RNM"], shown["Prix marché bio (€/kg)"])]
            st.dataframe(
                shown.drop(columns="Lien RNM"), hide_index=True, width="stretch",
                column_config={
                    "Prix marché bio (€/kg)": st.column_config.LinkColumn(
                        "Prix marché bio (€/kg) 🔗", display_text=r"#(.+)$",
                        help="Clique pour ouvrir la page d'origine sur le RNM "
                             "(toutes les variantes et l'historique)."),
                    "Prix DBGarden (€/kg)": st.column_config.NumberColumn(format="%.2f"),
                    "Écart (%)": st.column_config.NumberColumn(format="%+.1f %%"),
                    "Écart (€)": st.column_config.NumberColumn(format="%+.2f")})
            skipped = qp[qp["unite"] != "kg"]
            if not skipped.empty:
                st.caption("Non comparés (unité autre que le kg) : "
                           + ", ".join(f"{r.variete} ({r.unite})" for r in skipped.itertuples()))
            st.caption("Prix de référence = médiane des variantes bio vendues au kg, au stade "
                       "choisi. Les variantes sont listées dans le détail ci-dessous.")

            # ---------------- détail d'un légume
            st.divider()
            st.subheader("Détail par légume : variantes et historique")
            crop = st.selectbox("Légume", sorted(fetched))
            d = fetched[crop]
            rows = d["rows"]
            l1, l2, l3 = st.columns([1, 1, 2])
            l1.link_button("🔗 Page RNM (prix du jour)", d["url"])
            hurl = rnm.product_url(d["code"], history=True)
            l2.link_button("🔗 Historique 12 mois", hurl)
            l3.caption(f"Relevé le {d['when']:%d/%m/%Y %H:%M} "
                       + ("(cache local)" if d["cached"] else "(en direct)"))

            variantes = sorted(rows.loc[rows["unite"] == "kg", "libelle"].unique())
            st.multiselect("Variantes à exclure du prix de référence", variantes,
                           key=f"excl_{crop}",
                           help="Utile quand une variante n'a rien à voir avec ta production "
                                "(ex. carottes sablées vs carottes lavées).")
            excl = set(st.session_state.get(f"excl_{crop}", []))
            conv = st.checkbox("Afficher aussi le conventionnel", False, key=f"conv_{crop}")
            view = rows if conv else rows[rows["bio"]]
            view = view.assign(dans_ref=(view["bio"] & (view["unite"] == "kg")
                                         & (view["stade"] == stade)
                                         & ~view["libelle"].isin(excl)))
            st.dataframe(
                view[["libelle", "stade", "marche", "date", "unite", "taxe", "prix_moyen",
                      "variation", "mini", "maxi", "qte", "bio", "dans_ref"]].rename(columns={
                    "libelle": "Variante", "stade": "Stade", "marche": "Marché", "date": "Date",
                    "unite": "Unité", "taxe": "HT/TTC", "prix_moyen": "Prix moyen",
                    "variation": "Variation", "mini": "Mini", "maxi": "Maxi", "qte": "Qté",
                    "bio": "Bio", "dans_ref": "Dans la référence"}),
                hide_index=True, width="stretch")

            hkey = f"hist_{crop}"
            if st.button("📈 Charger l'historique 12 mois", key=f"hbtn_{crop}"):
                try:
                    html, _, _ = rnm.fetch_html(hurl, force)
                    st.session_state[hkey] = rnm.parse_history(html)
                except rnm.RnmError as e:
                    st.session_state[hkey] = str(e)
            h = st.session_state.get(hkey)
            if isinstance(h, str):
                st.error(h)
            elif h is not None:
                if h.empty:
                    st.info("Historique téléchargé mais format non reconnu : ouvre le lien "
                            "« Historique 12 mois » (HTML brut dans .rnm_cache).")
                else:
                    names = [s for s in h["serie"].unique() if rnm.BIO_RE.search(s)] \
                        or list(h["serie"].unique())
                    st.line_chart(h[h["serie"].isin(names)]
                                  .pivot_table(index="date", columns="serie", values="prix"))

        errs = {c: d["error"] for c, d in store.items() if d["error"]}
        if errs:
            with st.expander(f"⚠️ {len(errs)} produit(s) non lus"):
                for c, e in errs.items():
                    st.write(f"**{c}** ({store[c]['code']}) : {e}")

# ---------------------------------------------------------------- exports
st.divider()
c1, c2 = st.columns(2)
c1.download_button(
    "⬇️ Exporter en Excel (.xlsx)",
    to_excel_bytes({"Récoltes": report, "Financier": fin, "Rendement m2": yld,
                    **({"Prix marché bio": cmp_df} if cmp_df is not None else {}),
                    "Détail": detail}),
    file_name="dbgarden_rapports.xlsx",
    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
c2.download_button(
    "⬇️ Exporter le rapport financier (.csv)",
    fin.drop(columns="Type").to_csv(index=False, sep=";").encode("utf-8-sig"),
    file_name="dbgarden_financier.csv", mime="text/csv")
