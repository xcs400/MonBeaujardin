"""Module Récoltes : liste de la saison, ajout (multi-séries) et édition."""
from __future__ import annotations

from datetime import date, datetime
from urllib.parse import quote

from nicegui import app, ui

import appstate
import views_cumul
from qrop_db import UNIT_TO_BASE
from store import (QropError, norm_time, parse_date, parse_qty, min_to_time, split_equally,
                   time_to_min)
from ui_kit import confirm, fmt_date, fr_num, notify_error, page_frame, require_db, serie_label
from variety_images import ImageCatalog, ImageMappingError

SERIE_CELL = (
    '<q-td :props="props"><div class="row items-center no-wrap q-gutter-sm">'
    '<img v-if="props.row.image" :src="props.row.image" alt="" '
    'style="width:24px;height:24px;object-fit:contain" />'
    '<span>{{ props.value }}</span></div></q-td>'
)

SERIES_COLUMNS = [
    {"name": "serie", "label": "Série", "field": "serie", "align": "left"},
    {"name": "emp", "label": "Emplacements", "field": "emplacements", "align": "left"},
    {"name": "recolte", "label": "Récolte", "field": "fenetre", "align": "left"},
    {"name": "unit", "label": "Unité", "field": "unit", "align": "left"},
]
HARVEST_COLUMNS = [
    {"name": "date", "label": "Date", "field": "date_txt", "align": "left"},
    {"name": "serie", "label": "Série", "field": "serie", "align": "left", "sortable": True},
    {"name": "emp", "label": "Emplacements", "field": "emplacements", "align": "left"},
    {"name": "qte", "label": "Quantité", "field": "qty_txt", "align": "right"},
    {"name": "temps", "label": "Temps", "field": "time", "align": "right"},
]


def _image_urls(rows: list[dict]) -> dict[tuple[str, str], str]:
    catalog = ImageCatalog()
    images: dict[tuple[str, str], str | None] = {}
    error_notified = False
    for row in rows:
        key = (row.get("crop") or "", row.get("variety") or "")
        if key in images:
            continue
        try:
            image = catalog.display_image(*key)
            images[key] = f"/illustrations_potager/{quote(image)}" if image else None
        except ImageMappingError as error:
            images[key] = None
            if not error_notified:
                notify_error(error)
                error_notified = True
    return images


def _series_row(r: dict) -> dict:
    beg, end = r.get("beg_harvest_date"), r.get("end_harvest_date")
    return {**r, "serie": serie_label(r), "unit": r.get("unit") or "—",
            "emplacements": r.get("emplacements") or "",
            "fenetre": f"{fmt_date(beg)} → {fmt_date(end)}" if beg else ""}


def render() -> None:
    store = appstate.STORE
    with page_frame("recoltes"):
        if not require_db():
            return
        years = store.harvest_years()
        this_year = date.today().year
        saved_tab = app.storage.user.get("harvest_tab", "saisie")
        if saved_tab not in ("saisie", "cumul"):
            saved_tab = "saisie"
        view = {"year": int(years[-1]) if years else this_year, "search": "", "tab": saved_tab,
                "cumul": None, "cumul_refresh": None}

        @ui.refreshable
        def content():
            rows = store.list_harvests(view["year"])
            q = view["search"].strip().lower()
            shown = []
            for r in rows:
                row = {**r, "serie": f"{r['crop']} — {r['variety']}",
                       "date_txt": datetime.strptime(r["date"], "%Y-%m-%d").strftime("%d/%m/%Y"),
                       "qty_txt": f"{fr_num(r['quantity'], 3)} {r['unit'] or ''}".strip(),
                       "emplacements": r["emplacements"] or ""}
                if not q or q in f"{row['serie']} {row['emplacements']} {row['date_txt']}".lower():
                    shown.append(row)

            totals: dict[str, float] = {}
            minutes = 0
            for r in shown:
                factor, unit = UNIT_TO_BASE.get(r["unit"] or "?", (1.0, r["unit"] or "?"))
                totals[unit] = totals.get(unit, 0) + r["quantity"] * factor
                minutes += time_to_min(r["time"])
            with ui.row().classes("gap-6 items-baseline"):
                ui.label(f"{len(shown)} récolte(s)").classes("text-lg font-medium")
                for unit, v in totals.items():
                    ui.label(f"{fr_num(v, 2)} {unit}").classes("text-lg")
                ui.label(f"{min_to_time(minutes)} de travail").classes("text-grey-7")
            if not shown:
                ui.label("Aucune récolte pour cette sélection.").classes("text-grey-7 p-4")
                return
            images = _image_urls(shown)
            for row in shown:
                row["image"] = images.get((row.get("crop") or "", row.get("variety") or ""))
            t = ui.table(columns=HARVEST_COLUMNS, rows=shown, row_key="harvest_id",
                         pagination=25).props("flat bordered dense").classes("w-full")
            t.add_slot("body-cell-serie", SERIE_CELL)
            t.on("row-click", lambda e: open_dialog(e.args[1]["harvest_id"]))

        def set_year(delta: int) -> None:
            view["year"] += delta
            year_label.set_text(str(view["year"]))
            content.refresh()

        def on_search(e) -> None:
            view["search"] = e.value or ""
            content.refresh()

        saisie_tools: list = []                       # contrôles propres à la saisie (masqués dans « Cumul »)

        def switch_tab(tab: str) -> None:
            view["tab"] = tab
            app.storage.user["harvest_tab"] = tab
            saisie_box.set_visibility(tab == "saisie")
            cumul_box.set_visibility(tab == "cumul")
            for w in saisie_tools:
                w.set_visibility(tab == "saisie")
            if tab == "cumul":
                if view["cumul"] is None:             # construit à la première ouverture
                    view["cumul"] = views_cumul.new_state(
                        view["year"] if years else None, "harvest_cumul_subtab")
                    with cumul_box:
                        view["cumul_refresh"] = views_cumul.render(view["cumul"])
                else:
                    view["cumul_refresh"]()           # relit la base : la saisie a pu la modifier

        with ui.row().classes("w-full items-center gap-2 no-print"):
            ui.label("Récoltes").classes("text-2xl font-bold")
            with ui.tabs(value=view["tab"], on_change=lambda e: switch_tab(e.value)
                         ).props("dense no-caps").classes("ml-4"):
                ui.tab("saisie", "Saisie", icon="edit_note")
                ui.tab("cumul", "Cumul", icon="functions")
            ui.space()
            search = ui.input(placeholder="Rechercher…", on_change=on_search).props(
                "dense outlined clearable").classes("w-56")
            prev_btn = ui.button(icon="chevron_left", on_click=lambda: set_year(-1)).props("flat round dense")
            year_label = ui.label(str(view["year"])).classes("text-lg w-12 text-center")
            next_btn = ui.button(icon="chevron_right", on_click=lambda: set_year(1)).props("flat round dense")
            add_btn = ui.button("Ajouter des récoltes", icon="add",
                                on_click=lambda: open_dialog(None)).props("color=primary")
            saisie_tools.extend([search, prev_btn, year_label, next_btn, add_btn])
            ui.button(icon="print", on_click=lambda: ui.run_javascript("window.print()")).props(
                "flat round").tooltip("Imprimer")
        if not store.writable:
            add_btn.disable()
        saisie_box = ui.column().classes("w-full gap-2")
        cumul_box = ui.column().classes("w-full gap-2")
        cumul_box.set_visibility(False)
        with saisie_box:
            content()
        saisie_box.set_visibility(view["tab"] == "saisie")
        cumul_box.set_visibility(view["tab"] == "cumul")
        if view["tab"] == "cumul":
            switch_tab("cumul")

        # ------------------------------------------------------------ dialogue
        def open_dialog(harvest_id: int | None) -> None:
            if not store.writable:
                ui.notify(store.status or "Écriture impossible.", type="warning")
                return
            editing = harvest_id is not None
            h = None
            if editing:
                h = next((r for r in store.list_harvests() if r["harvest_id"] == harvest_id), None)
                if h is None:
                    ui.notify("Cette récolte n'existe plus.", type="warning")
                    content.refresh()
                    return
            st = {"selected": [h["planting_id"]] if h else [], "crop_id": None}

            with ui.dialog() as dlg, ui.card().classes("w-[min(1000px,96vw)] max-w-none"):
                ui.label("Modifier la récolte" if editing else "Ajouter des récoltes").classes(
                    "text-xl font-bold")
                with ui.row().classes("w-full no-wrap gap-6 items-start"):
                    with ui.column().classes("w-72 gap-3"):
                        with ui.input("Date", value=h["date"] if h else date.today().isoformat()
                                      ).props("outlined dense") as date_in:
                            with ui.menu().props("no-parent-event") as menu:
                                with ui.date().props("first-day-of-week=1").bind_value(date_in):
                                    with ui.row().classes("justify-end"):
                                        ui.button("OK", on_click=menu.close).props("flat")
                            with date_in.add_slot("append"):
                                ui.icon("edit_calendar").on("click", menu.open).classes("cursor-pointer")
                        qty_in = ui.input("Quantité", value=fr_num(h["quantity"], 3) if h else ""
                                          ).props("outlined dense inputmode=decimal autofocus")
                        time_in = ui.input("Temps de travail (HH:MM)", value=h["time"] if h else ""
                                           ).props("outlined dense")
                        preview = ui.label().classes("text-sm text-grey-8 whitespace-pre-line")
                    with ui.column().classes("grow gap-2 min-w-0"):
                        with ui.row().classes("w-full items-center gap-3"):
                            ui.label("Séries").classes("text-lg font-medium")
                            search_in = ui.input(placeholder="Filtrer…").props(
                                "dense outlined clearable").classes("grow")
                            active_cb = ui.checkbox("En cours", value=not editing)
                        crop_note = ui.row().classes("items-center gap-2")
                        table = ui.table(columns=SERIES_COLUMNS, rows=[], row_key="planting_id",
                                         selection="single" if editing else "multiple"
                                         ).props("flat bordered dense").classes("w-full")
                        table.add_slot("body-cell-serie", SERIE_CELL)
                        table.style("max-height: 340px; overflow:auto")
                with ui.row().classes("w-full justify-between"):
                    del_btn = ui.button("Supprimer", icon="delete",
                                        on_click=lambda: confirm(
                                            "Supprimer cette récolte ?", delete_it)).props(
                        "flat color=negative")
                    del_btn.set_visibility(editing)
                    with ui.row():
                        ui.button("Annuler", on_click=dlg.close).props("flat")
                        save_btn = ui.button("Enregistrer", icon="check", on_click=lambda: save()
                                             ).props("color=primary")
            dlg.on("hide", dlg.delete)

            def selected_rows() -> list[dict]:
                return [r for r in table.rows if r["planting_id"] in st["selected"]]

            def current_unit_ok() -> tuple[bool, str]:
                units = {r["unit"] for r in selected_rows()}
                return len(units) <= 1, next(iter(units), "")

            def reload() -> None:
                try:
                    d = parse_date(date_in.value)
                except QropError:
                    d = date.today().isoformat()
                data = store.list_series(on_date=d, only_active=active_cb.value,
                                         crop_id=st["crop_id"], include_ids=tuple(st["selected"]))
                have = {r["planting_id"] for r in data}
                for pid in st["selected"]:                      # garder les séries cochées visibles
                    if pid not in have and (s := store.get_series(pid)):
                        data.append(s)
                needle = (search_in.value or "").lower()
                rows = [_series_row(r) for r in data]
                rows = [r for r in rows if not needle or needle in
                        f"{r['serie']} {r['emplacements']}".lower() or r["planting_id"] in st["selected"]]
                images = _image_urls(rows)
                for row in rows:
                    row["image"] = images.get((row.get("crop") or "", row.get("variety") or ""))
                table.rows = rows
                table.selected = [r for r in rows if r["planting_id"] in st["selected"]]
                table.update()
                crop_note.clear()
                if st["crop_id"] is not None and not editing:
                    with crop_note:
                        ui.label("Liste limitée à l'espèce choisie").classes("text-sm text-grey-7")
                        ui.button("Voir toutes", on_click=reset_crop).props("flat dense no-caps")
                update_preview()

            def reset_crop() -> None:
                st["crop_id"] = None
                reload()

            def on_select() -> None:
                st["selected"] = [r["planting_id"] for r in table.selected]
                crop = table.selected[0]["crop_id"] if table.selected else None
                if not editing and crop != st["crop_id"]:
                    st["crop_id"] = crop
                    reload()                                    # Qrop : on se limite à l'espèce
                else:
                    update_preview()

            def update_preview() -> None:
                n = len(st["selected"])
                ok, unit = current_unit_ok()
                if not ok:
                    preview.set_text("⚠ Les séries choisies n'ont pas la même unité.")
                    save_btn.disable()
                    return
                save_btn.enable()
                try:
                    q, minutes = parse_qty(qty_in.value), time_to_min(norm_time(time_in.value))
                except QropError:
                    preview.set_text(f"{n} série(s) sélectionnée(s)" if n else "Aucune série sélectionnée")
                    return
                if n > 1:
                    q1, m1 = split_equally(q, minutes, n)[0]
                    preview.set_text(f"{n} récoltes seront créées, d'environ\n"
                                     f"{fr_num(q1, 3)} {unit} et {min_to_time(m1)} chacune.")
                else:
                    preview.set_text(f"{fr_num(q, 3)} {unit} · {min_to_time(minutes)}" if n else "")

            def save() -> None:
                try:
                    d, q = parse_date(date_in.value), parse_qty(qty_in.value)
                    t = norm_time(time_in.value)
                    if not st["selected"]:
                        raise QropError("Sélectionne au moins une série.")
                    ok, _ = current_unit_ok()
                    if not ok:
                        raise QropError("Les séries choisies n'ont pas la même unité.")
                    if editing:
                        store.update_harvest(harvest_id, d, q, t, st["selected"][0])
                        msg = "Récolte modifiée."
                    else:
                        n = store.add_harvests(d, q, t, st["selected"])
                        msg = f"{n} récolte(s) ajoutée(s)."
                except QropError as e:
                    notify_error(e)
                    return
                dlg.close()
                ui.notify(msg, type="positive")
                content.refresh()

            def delete_it() -> None:
                try:
                    store.delete_harvest(harvest_id)
                except QropError as e:
                    notify_error(e)
                    return
                dlg.close()
                ui.notify("Récolte supprimée.", type="positive")
                content.refresh()

            table.on_select(on_select)
            search_in.on_value_change(lambda: reload())
            active_cb.on_value_change(lambda: reload())
            date_in.on_value_change(lambda: reload() if active_cb.value else None)
            qty_in.on_value_change(update_preview)
            time_in.on_value_change(update_preview)
            reload()
            dlg.open()
