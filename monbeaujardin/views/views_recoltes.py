"""Module Récoltes : liste de la saison, ajout (multi-séries) et édition."""
from __future__ import annotations

from datetime import date, datetime
from urllib.parse import quote

from nicegui import ui

from monbeaujardin.core import appstate
from monbeaujardin.core.dbgarden_db import UNIT_TO_BASE
from monbeaujardin.core.store import DBGardenError, parse_date, parse_qty
from monbeaujardin.logic import dates
from monbeaujardin.views.ui_kit import DateInput, confirm, fmt_date, fr_num, notify_error, page_frame, require_db, serie_label
from monbeaujardin.logic.variety_images import ImageCatalog, ImageMappingError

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
        view = {"year": int(years[-1]) if years else this_year, "search": ""}

        @ui.refreshable
        def content():
            rows = store.list_harvests(view["year"])
            q = view["search"].strip().lower()
            shown = []
            for r in rows:
                row = {**r, "serie": f"{r['crop']} — {r['variety']}",
                       "date_txt": dates.to_display(r["date"]),
                       "qty_txt": f"{fr_num(r['quantity'], 3)} {r['unit'] or ''}".strip(),
                       "emplacements": r["emplacements"] or ""}
                if not q or q in f"{row['serie']} {row['emplacements']} {row['date_txt']}".lower():
                    shown.append(row)

            totals: dict[str, float] = {}
            for r in shown:
                factor, unit = UNIT_TO_BASE.get(r["unit"] or "?", (1.0, r["unit"] or "?"))
                totals[unit] = totals.get(unit, 0) + r["quantity"] * factor
            with ui.row().classes("gap-6 items-baseline"):
                ui.label(f"{len(shown)} récolte(s)").classes("text-lg font-medium")
                for unit, v in totals.items():
                    ui.label(f"{fr_num(v, 2)} {unit}").classes("text-lg")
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

        with ui.row().classes("w-full items-center gap-2 no-print"):
            ui.label("Récoltes").classes("text-2xl font-bold")
            ui.space()
            ui.input(placeholder="Rechercher…", on_change=on_search).props(
                "dense outlined clearable").classes("w-56")
            ui.button(icon="chevron_left", on_click=lambda: set_year(-1)).props("flat round dense")
            year_label = ui.label(str(view["year"])).classes("text-lg w-12 text-center")
            ui.button(icon="chevron_right", on_click=lambda: set_year(1)).props("flat round dense")
            add_btn = ui.button("Ajouter des récoltes", icon="add",
                                on_click=lambda: open_dialog(None)).props("color=primary")
            ui.button(icon="print", on_click=lambda: ui.run_javascript("window.print()")).props(
                "flat round").tooltip("Imprimer")
        if not store.writable:
            add_btn.disable()
        content()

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
                        date_in = DateInput("Date", h["date"] if h else date.today().isoformat())
                        qty_in = ui.input("Quantité", value=fr_num(h["quantity"], 3) if h else ""
                                          ).props("outlined dense inputmode=decimal autofocus")
                        preview = ui.label().classes("text-sm text-grey-8 whitespace-pre-line")
                    with ui.column().classes("grow gap-2 min-w-0"):
                        if editing:
                            # édition : la série est celle de la récolte cliquée — pas de filtre ni sélection
                            ui.label("Série récoltée").classes("text-lg font-medium")
                            series = store.get_series(h["planting_id"]) or {}
                            with ui.card().props("flat bordered").classes("w-full p-3 gap-1"):
                                image = _image_urls([series]).get(
                                    (series.get("crop") or "", series.get("variety") or ""))
                                with ui.row().classes("items-center gap-3 no-wrap"):
                                    if image:
                                        ui.image(image).classes("w-10 h-10 object-contain shrink-0")
                                    with ui.column().classes("gap-0"):
                                        ui.label(serie_label(series)).classes("font-medium")
                                        if series.get("emplacements"):
                                            ui.label(f"Emplacements : {series['emplacements']}"
                                                     ).classes("text-sm text-grey-7")
                                beg, end = series.get("beg_harvest_date"), series.get("end_harvest_date")
                                if beg:
                                    ui.label(f"Récolte prévue : {fmt_date(beg)} → {fmt_date(end)}"
                                             ).classes("text-sm text-grey-7")
                                ui.label(f"Unité : {series.get('unit') or '—'}").classes(
                                    "text-sm text-grey-7")
                        else:
                            # ajout : filtre et sélection des séries (inchangés)
                            with ui.row().classes("w-full items-center gap-3"):
                                ui.label("Séries").classes("text-lg font-medium")
                                search_in = ui.input(placeholder="Filtrer…").props(
                                    "dense outlined clearable").classes("grow")
                                active_cb = ui.checkbox("En cours", value=True)
                            crop_note = ui.row().classes("items-center gap-2")
                            table = ui.table(columns=SERIES_COLUMNS, rows=[], row_key="planting_id",
                                             selection="multiple"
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
                if editing:
                    return True, h["unit"] or ""
                units = {r["unit"] for r in selected_rows()}
                return len(units) <= 1, next(iter(units), "")

            def reload() -> None:
                try:
                    d = parse_date(date_in.iso)
                except DBGardenError:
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
                    reload()                                    # DBGarden : on se limite à l'espèce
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
                    q = parse_qty(qty_in.value)
                except DBGardenError:
                    preview.set_text(f"{n} série(s) sélectionnée(s)" if n else "Aucune série sélectionnée")
                    return
                if n > 1:
                    preview.set_text(f"{n} récoltes seront créées, d'environ\n"
                                     f"{fr_num(q / n, 3)} {unit} chacune.")
                else:
                    preview.set_text(f"{fr_num(q, 3)} {unit}" if n else "")

            def save() -> None:
                try:
                    d, q = parse_date(date_in.iso), parse_qty(qty_in.value)
                    if not st["selected"]:
                        raise DBGardenError("Sélectionne au moins une série.")
                    ok, _ = current_unit_ok()
                    if not ok:
                        raise DBGardenError("Les séries choisies n'ont pas la même unité.")
                    if editing:
                        store.update_harvest(harvest_id, d, q, st["selected"][0])
                        msg = "Récolte modifiée."
                    else:
                        n = store.add_harvests(d, q, st["selected"])
                        msg = f"{n} récolte(s) ajoutée(s)."
                except DBGardenError as e:
                    notify_error(e)
                    return
                dlg.close()
                ui.notify(msg, type="positive")
                content.refresh()

            def delete_it() -> None:
                try:
                    store.delete_harvest(harvest_id)
                except DBGardenError as e:
                    notify_error(e)
                    return
                dlg.close()
                ui.notify("Récolte supprimée.", type="positive")
                content.refresh()

            qty_in.on_value_change(update_preview)
            if editing:                    # pas de liste de séries : seul l'aperçu suit la saisie
                update_preview()
            else:
                table.on_select(on_select)
                search_in.on_value_change(lambda: reload())
                active_cb.on_value_change(lambda: reload())
                date_in.on_value_change(lambda: reload() if active_cb.value else None)
                reload()
            dlg.open()
