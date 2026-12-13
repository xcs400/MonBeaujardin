"""Onglet « Cumul » de la page Récoltes : totaux par famille/culture, CA, rendement, évolution.

Port de l'appli Streamlit `app.py` (sans sa colonne de gauche : la base est déjà ouverte
par l'application, et les filtres sont dans l'onglet).
"""
from __future__ import annotations

from typing import Callable

from nicegui import app, ui

import appstate
import cumul
from store import QropError
from ui_kit import notify_error

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
SUBTABS = {"cumul": "Cumul", "financier": "Financier", "rendement": "Rendement au m²",
           "evolution": "Évolution"}
TABLE_BODY = (
    '<q-tr :props="props" :class="props.row._kind === \'total\' ? \'cumul-total\' : '
    '(props.row._kind === \'soustotal\' ? \'cumul-sub\' : \'\')">'
    '<q-td v-for="col in props.cols" :key="col.name" :props="props">{{ col.value }}</q-td>'
    '</q-tr>')


def fixed(x: float, nd: int = 2) -> str:
    """Format français à décimales fixes (les montants gardent leurs deux décimales)."""
    return f"{x:,.{nd}f}".replace(",", "\u202f").replace(".", ",")


def new_state(year: int | None, sub_storage_key: str = "cumul_subtab") -> dict:
    saved_sub = app.storage.user.get(sub_storage_key, "cumul")
    if saved_sub not in SUBTABS:
        saved_sub = "cumul"
    return {"category": "famille", "period": year if year is not None else "all",
            "families": [], "crops": [], "basis": "base", "paths": False,
            "step": "mois", "sub": saved_sub, "sub_storage_key": sub_storage_key}


def _filters(state: dict) -> cumul.Filters:
    return cumul.Filters(category=state["category"],
                         year=None if state["period"] == "all" else int(state["period"]),
                         families=list(state["families"]), crops=list(state["crops"]),
                         price_basis=state["basis"], include_paths=state["paths"])


def _table(frame, decimals: dict[str, int]) -> None:
    columns, rows = cumul.table_rows(frame, decimals, fixed)
    t = ui.table(columns=columns, rows=rows, row_key="_id",
                 pagination={"rowsPerPage": 0}).props(
        "flat bordered dense hide-pagination").classes("w-full cumul")
    t.add_slot("body", TABLE_BODY)


def _bar_chart(labels: list[str], values: list[float], unit: str, horizontal: bool = False) -> None:
    cat = {"type": "category", "data": labels}
    val = {"type": "value", "name": unit}
    ui.echart({"tooltip": {"trigger": "axis"}, "grid": {"containLabel": True},
               "xAxis": val if horizontal else cat, "yAxis": cat if horizontal else val,
               "series": [{"type": "bar", "data": values}]}).classes("w-full h-72")


def _kpi(title: str, value: str) -> None:
    with ui.card().tight().classes("px-4 py-2 w-full"):
        ui.label(title).classes("text-caption text-grey-7")
        ui.label(value).classes("text-h6")


def render(state: dict) -> Callable[[], None]:
    """Construit l'onglet dans le conteneur courant ; retourne la fonction de rechargement."""
    store = appstate.STORE

    def read(basis: str | None = None, paths: bool | None = None):
        try:
            return cumul.load(store.path, state["basis"] if basis is None else basis,
                              state["paths"] if paths is None else paths)
        except Exception as e:                                     # base absente, fichier non Qrop…
            raise QropError(f"Impossible de lire la base : {e}") from e

    try:
        df0 = read()
    except QropError as e:
        ui.label(str(e)).classes("text-negative p-4")
        return lambda: None

    period_options = {"all": "Toutes les années", **{y: str(y) for y in cumul.years(df0)}}
    if state["period"] not in period_options:
        state["period"] = "all"

    # ------------------------------------------------------------ filtres
    with ui.row().classes("w-full items-center gap-3 no-print"):
        ui.toggle(cumul.CATEGORIES, value=state["category"],
                  on_change=lambda e: change(category=e.value)).props("no-caps")
        period_sel = ui.select(period_options, value=state["period"], label="Période",
                               on_change=lambda e: change(period=e.value, resync=True)
                               ).props("dense outlined").classes("w-44")
        fam_sel = ui.select([], multiple=True, label="Familles",
                            on_change=lambda e: change(families=list(e.value or []))
                            ).props("dense outlined use-chips clearable").classes("min-w-[12rem] grow")
        crop_sel = ui.select([], multiple=True, label="Cultures",
                             on_change=lambda e: change(crops=list(e.value or []))
                             ).props("dense outlined use-chips clearable").classes("min-w-[12rem] grow")
    with ui.expansion("Options de calcul", icon="tune").classes("w-full no-print").props("dense"):
        with ui.row().classes("items-center gap-6"):
            ui.radio({"base": "Prix par kg (unité de base)",
                      "planting": "Prix par unité de la plantation (ex. par g)"},
                     value=state["basis"], on_change=lambda e: change(basis=e.value)
                     ).props("dense")
            ui.checkbox("Inclure les allées dans la surface", value=state["paths"],
                        on_change=lambda e: change(paths=bool(e.value)))
        ui.label("Dans Qrop le prix se rapporte à l'unité de la plantation : si une culture est "
                 "saisie en g avec un prix de 3, c'est presque sûrement 3 €/kg (garde « par kg »)."
                 ).classes("text-caption text-grey-7")

    def sync_options(df) -> None:
        opts = cumul.options(df, None if state["period"] == "all" else int(state["period"]))
        state["families"] = [x for x in state["families"] if x in opts["families"]]
        state["crops"] = [x for x in state["crops"] if x in opts["crops"]]
        fam_sel.set_options(opts["families"], value=state["families"])
        crop_sel.set_options(opts["crops"], value=state["crops"])

    sync_options(df0)

    def change(resync: bool = False, **kw) -> None:
        state.update(kw)
        if resync:
            sync_options(read())
        results.refresh()

    # ------------------------------------------------------------ résultats
    @ui.refreshable
    def results() -> None:
        try:
            df = read()
        except QropError as e:
            notify_error(e)
            return
        if df.empty:
            ui.label("Aucune récolte enregistrée dans cette base.").classes("text-grey-7 p-4")
            return
        flt = _filters(state)
        f = cumul.apply_filters(df, flt)
        if f.empty:
            ui.label("Aucune récolte pour ces filtres.").classes("text-warning p-4")
            return
        rep = cumul.build_reports(f, flt.category)
        k = cumul.kpis(f, rep, flt.category)

        with ui.row().classes("w-full items-start gap-4"):
            with ui.column().classes("grow min-w-[22rem] gap-3"):
                with ui.tabs(value=state["sub"], on_change=lambda e: set_sub(e.value)
                             ).props("dense align=left no-caps"):
                    for key, label in SUBTABS.items():
                        ui.tab(key, label)
                {"cumul": lambda: sub_cumul(rep), "financier": lambda: sub_financier(f, rep),
                 "rendement": lambda: sub_rendement(f, rep),
                 "evolution": lambda: sub_evolution(f, flt.category)}[state["sub"]]()
            with ui.column().classes("w-60 shrink-0 gap-2"):          # totaux à droite
                _kpi("Récoltes", str(k["recoltes"]))
                _kpi("Catégories", str(k["categories"]))
                for unit, qty in k["totaux"]:
                    _kpi(f"Total ({unit})", fixed(qty, 3))
                _kpi("Chiffre d'affaires", f"{fixed(k['ca'], 2)} €")
                _kpi("CA au m²", f"{fixed(k['ca_m2'], 2)} €" if k["ca_m2"] else "n/d")
                with ui.column().classes("gap-1 no-print"):
                    ui.button("Excel (.xlsx)", icon="download",
                              on_click=lambda: ui.download(cumul.excel(rep), "qrop_rapports.xlsx",
                                                           XLSX)).props("flat no-caps dense")
                    ui.button("Financier (.csv)", icon="download",
                              on_click=lambda: ui.download(cumul.financial_csv(rep),
                                                           "qrop_financier.csv", "text/csv")
                              ).props("flat no-caps dense")

    def set_sub(value: str) -> None:
        if value != state["sub"]:
            state["sub"] = value
            app.storage.user[state["sub_storage_key"]] = value
            results.refresh()

    def sub_cumul(rep: cumul.Reports) -> None:
        _table(rep.report, {"Nb récoltes": 0, "Quantité": 3})
        ui.label("Les grammes sont convertis en kg. Les autres unités (botte, pièce…) ont leurs "
                 "propres sous-totaux et ne sont jamais additionnées aux kg."
                 ).classes("text-caption text-grey-7")

    def sub_financier(f, rep: cumul.Reports) -> None:
        _table(rep.financial, {"Quantité": 3, "Prix moyen (€/unité)": 2, "CA (€)": 2, "% du CA": 1})
        if names := cumul.missing_prices(f):
            ui.label("Prix de vente manquant (CA compté à 0 €) pour : " + ", ".join(names)
                     ).classes("text-warning")
        ui.label("Le CA est une somme d'euros : sous-totaux et total consolidé additionnent toutes les "
                 "unités. CA = quantité récoltée × prix moyen saisi sur la plantation."
                 ).classes("text-caption text-grey-7")
        labels, values = cumul.ranking(rep.financial, "CA (€)")
        if len(labels) > 1:
            _bar_chart(labels, values, "€")

    def sub_rendement(f, rep: cumul.Reports) -> None:
        _table(rep.yields, {"Plantations": 0, "Surface (m²)": 2, "Quantité": 3,
                            "Rendement (unité/m²)": 2, "CA (€/m²)": 2})
        if names := cumul.missing_surfaces(f):
            ui.label("Surface inconnue (plantation exclue du rendement) pour : " + ", ".join(names)
                     ).classes("text-warning")
        ui.label("Surface = longueur occupée × largeur de planche de chaque emplacement (allées en "
                 "option). Chaque plantation n'est comptée qu'une fois ; avec un filtre de période, le "
                 "rendement porte sur les récoltes de cette période pour la surface totale de la "
                 "plantation.").classes("text-caption text-grey-7")
        labels, values = cumul.ranking(rep.yields, "Rendement (unité/m²)", "kg")
        if len(labels) > 1:
            _bar_chart(labels, values, "kg/m²")

    def sub_evolution(f, category: str) -> None:
        labels, series = cumul.evolution(f, category, state["step"])
        if not series:
            ui.label("Aucune récolte en kg à représenter.").classes("text-grey-7 p-4")
            return
        ui.toggle({"mois": "Par mois", "semaine": "Par semaine"}, value=state["step"],
                  on_change=lambda e: (state.update(step=e.value), results.refresh())
                  ).props("no-caps dense")
        ui.label("Quantités récoltées (kg)").classes("text-subtitle1")
        ui.echart({"tooltip": {"trigger": "axis"}, "legend": {"type": "scroll"},
                   "grid": {"containLabel": True},
                   "xAxis": {"type": "category", "data": labels},
                   "yAxis": {"type": "value", "name": "kg"},
                   "series": [{"name": n, "type": "bar", "stack": "kg", "data": v}
                              for n, v in series.items()]}).classes("w-full h-80")
        ui.label("Répartition par catégorie (kg)").classes("text-subtitle1")
        totals = sorted(((n, sum(v)) for n, v in series.items()), key=lambda x: -x[1])
        _bar_chart([n for n, _ in totals], [round(t, 3) for _, t in totals], "kg")

    results()
    return results.refresh
