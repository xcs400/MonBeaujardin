"""Analyses → Achat : la liste des courses (plants à acheter, graines des semis directs et des semis en pépinière)."""
from __future__ import annotations

from datetime import date

from nicegui import ui

from monbeaujardin.core import appstate
from monbeaujardin.logic import achat, dates
from monbeaujardin.views.ui_kit import fr_num

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

SECTIONS = {
    "plants": ("Plants à acheter", "Séries « Plant acheté » : plants à avoir en main à la plantation.",
               "Plants", "À planter à"),
    "seeds_direct": ("Graines — semis direct", "Séries « Semis direct » : graines à semer sur la planche "
                     "(plants × graines par trou).", "Graines", "À semer à"),
    "seeds_nursery": ("Graines — semis en pépinière", "Séries « Mes plants » : graines à semer en pépinière, "
                      "perte de pépinière comprise.", "Graines", "À semer à"),
}


def columns(kind: str) -> list[dict]:
    _, _, quantity_label, date_label = SECTIONS[kind]
    cols = [("crop", "Culture"), ("variety", "Variété"), ("company", "Fournisseur"), ("quantity", quantity_label)]
    if kind != "plants":                            # graines : PMG et fourchette du poids total
        cols += [("pmg", "PMG (g)"), ("weight", "Poids total (g)")]
    if kind == "seeds_nursery":
        cols.append(("to_start", "Plants à produire"))
    cols += [("series", "Séries"), ("detail", date_label)]
    numeric = {"quantity", "pmg", "weight", "to_start", "series"}
    return [{"name": key, "label": label, "field": key, "align": "right" if key in numeric else "left",
             "sortable": key != "detail"} for key, label in cols]


def table_rows(rows: list[dict]) -> list[dict]:
    return [{**row, "id": i, "first": dates.to_display(row["first"]),
             "quantity": row["quantity"], "to_start": row["to_start"]} for i, row in enumerate(rows)]


def render() -> None:
    store = appstate.STORE
    series = store.list_purchase_source()
    years = achat.purchase_years(series)
    if not years:
        ui.label("Rien à acheter : aucune série n'a de plants ni de graines à prévoir.").classes("text-grey-7")
        return
    state = {"year": achat.default_year(series), "upcoming": False, "data": None}

    @ui.refreshable
    def lists() -> None:
        today = date.today().isoformat() if state["upcoming"] else None
        state["data"] = achat.purchase_lists(series, state["year"], today)
        data = state["data"]
        total = achat.totals(data)
        for kind, (title, hint, quantity_label, _) in SECTIONS.items():
            with ui.card().classes("w-full p-4 gap-1"):
                with ui.row().classes("items-baseline gap-3"):
                    ui.label(title).classes("text-lg font-medium")
                    ui.label(f"{fr_num(total[kind], 0)} {quantity_label.lower()}").classes(
                        "text-lg font-bold text-primary").mark(f"achat-total-{kind}")
                ui.label(hint).classes("text-xs text-grey-7")
                if not data[kind]:
                    ui.label("Rien à acheter pour cette période.").classes("text-grey-7 text-sm")
                    continue
                ui.table(columns=columns(kind), rows=table_rows(data[kind]), row_key="id",
                         pagination={"rowsPerPage": 0}).props("dense flat").classes("w-full").mark(
                    f"achat-{kind}")

    def changed() -> None:
        lists.refresh()

    with ui.row().classes("w-full items-center gap-4 no-print"):
        ui.select({y: str(y) for y in years}, value=state["year"], label="Année d'achat",
                  on_change=lambda e: (state.update(year=e.value), changed())).props(
            "outlined dense").classes("w-40").mark("achat-year")
        ui.checkbox("Seulement à partir d'aujourd'hui", value=False,
                    on_change=lambda e: (state.update(upcoming=bool(e.value)), changed())).mark("achat-upcoming")
        ui.space()
        ui.button("Excel (.xlsx)", icon="download",
                  on_click=lambda: ui.download(achat.excel(state["data"]),
                                               f"dbgarden_achat_{state['year']}.xlsx", XLSX)).props(
            "flat no-caps dense")
        ui.button("PDF", icon="picture_as_pdf",
                  on_click=lambda: ui.run_javascript("window.print()")).props("flat no-caps dense").tooltip(
            "Imprimer la liste d'achat ou l'enregistrer en PDF").mark("achat-pdf")
    ui.label("Quantités calculées pour chaque série du plan de culture, regroupées par variété et fournisseur. "
             "La date est celle où il faut avoir les plants ou les graines.").classes("text-xs text-grey-7")
    lists()
