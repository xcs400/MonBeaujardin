"""Interface du parcellaire et de l'assolement."""
from __future__ import annotations

import html
import math
import re
from datetime import date
from urllib.parse import quote

from nicegui import app, ui

from monbeaujardin.core import appstate
from monbeaujardin.logic import parcel_logic
from monbeaujardin.views.views_plan import open_series_dialog
from monbeaujardin.logic import parcel_drag
from monbeaujardin.core.store import DBGardenError
from monbeaujardin.views import views_vue
from monbeaujardin.views.ui_kit import confirm, fmt_date, fr_num, notify_error, page_frame, require_db
from monbeaujardin.logic.variety_images import ImageCatalog, ImageMappingError

PARCEL_LABEL_WIDTH = 168
TIMELINE_WIDTH = 1200
TIMELINE_BAR_HEIGHT = 28
TIMELINE_ROW_GAP = 2
OCC_STRIP_HEIGHT = 12           # barre « % d'occupation » en bas de chaque planche
PARCEL_PRINT_CSS = """
.parcel-print-title { display: none; }
@media print {
  @page { size: A4 landscape; margin: 8mm; }
  .parcel-print-title { display: block !important; font-size: 14pt; font-weight: 600; }
  .parcel-calendar-scroll { overflow: visible !important; zoom: 0.7; }
  .parcel-calendar-scroll .q-btn, .parcel-calendar-scroll .q-checkbox {
    display: none !important;
  }
  .parcel-calendar-row { break-inside: avoid; page-break-inside: avoid; }
  .parcel-unplaced-panel { display: none !important; }
}
"""


def render() -> None:
    store = appstate.STORE
    with page_frame("parcellaire"):
        if not require_db():
            return
        ui.add_css(PARCEL_PRINT_CSS)
        default_year = store.default_plan_year()
        saved_position = app.storage.user.get("parcellaire_calendar", {})
        if not isinstance(saved_position, dict):
            saved_position = {}
        try:
            year = int(saved_position.get("year", default_year))
            if not 1 <= year <= 9999:
                raise ValueError
        except (TypeError, ValueError):
            year = default_year
        view = {
            "year": year,
            "search": "",
            "show_plantings": saved_position.get("show_plantings", True) is not False,
            "edit": False,
            "selected": None,
            "checked": set(),
            "picked": None,
        }

        selected_tab = app.storage.user.get("parcellaire_tab", "Parcellaire")
        if selected_tab not in ("Parcellaire", "Assolement", "Vue"):
            selected_tab = "Parcellaire"

        def save_calendar_position() -> None:
            app.storage.user["parcellaire_calendar"] = {
                "year": view["year"],
                "show_plantings": view["show_plantings"],
            }

        with ui.tabs(value=selected_tab).classes("hidden") as tabs:
            main_tab = ui.tab("Parcellaire")
            rotation_tab = ui.tab("Assolement")
            vue_tab = ui.tab("Vue").mark("vue-tab")
        if selected_tab == "Parcellaire":
            initial_tab = main_tab
        elif selected_tab == "Assolement":
            initial_tab = rotation_tab
        else:
            initial_tab = vue_tab
        with ui.tab_panels(tabs, value=initial_tab).classes("w-full"):
            with ui.tab_panel(main_tab):
                @ui.refreshable
                def parcel_content():
                    ui.label(
                        f"Parcellaire — {view['year']}"
                    ).classes("parcel-print-title")
                    rows = store.location_tree(view["year"])
                    occupations = store.location_occupations()
                    # Le tableau montre toute l'année ; la saison choisie n'est qu'une bande grisée.
                    yearly = store.location_occupations(view["year"])
                    plantings = store.plantings_to_place(view["year"], None, view["search"])
                    alerts = store.location_alerts(view["year"])
                    catalog = ImageCatalog()
                    image_by_variety: dict[tuple[str, str], str | None] = {}
                    image_error_notified = False

                    def variety_image(item: dict) -> str | None:
                        nonlocal image_error_notified
                        key = (item.get("crop") or "", item.get("variety") or "")
                        if key not in image_by_variety:
                            try:
                                image_by_variety[key] = catalog.display_image(*key)
                            except ImageMappingError as error:
                                image_by_variety[key] = None
                                if not image_error_notified:
                                    notify_error(error)
                                    image_error_notified = True
                        return image_by_variety[key]

                    alerts_by_location: dict[int, list[str]] = {}
                    for item in alerts["capacity"]:
                        alerts_by_location.setdefault(int(item["location_id"]), []).append(
                            f"Sur-occupation le {item['date']} : "
                            f"{fr_num(item['total_length'], 1)} m pour {item['bed_length']} m.")
                    for item in alerts["rotation"]:
                        alerts_by_location.setdefault(int(item["location_id"]), []).append(
                            f"{item['family']} : rotation de {item['interval']} ans, "
                            f"{item['years_apart']} an(s) d'intervalle.")

                    assigned: dict[int, list[dict]] = {}
                    for item in yearly:
                        assigned.setdefault(int(item["location_id"]), []).append(item)

                    with ui.row().classes("parcel-main w-full items-start gap-4"):
                        with ui.element("div").classes(
                                "parcel-calendar-scroll grow min-w-0 overflow-x-auto"):
                            with ui.row().classes(
                                    "no-wrap items-start gap-0 border-b border-grey-3"
                            ).style(
                                f"min-width:{PARCEL_LABEL_WIDTH + TIMELINE_WIDTH}px"
                            ):
                                with ui.element("div").classes(
                                        "shrink-0 flex items-end px-2"
                                ).style(
                                    f"width:{PARCEL_LABEL_WIDTH}px;"
                                    f"height:{parcel_logic.PARCEL_CALENDAR_HEADER_HEIGHT}px"
                                ):
                                    ui.label("Emplacement").classes("text-xs text-grey-7")
                                ui.html(parcel_logic.build_parcel_calendar_header_svg(
                                    view["year"], TIMELINE_WIDTH
                                ), sanitize=False).mark("parcel-table-calendar-header")

                            for row in rows:
                                location_id = int(row["location_id"])
                                is_leaf = bool(row["is_leaf"])
                                indent = int(row["depth"]) * 20
                                background = ("#fff" if is_leaf else
                                              ("#fff8e1" if int(row["depth"]) == 0 else "#fffdf5"))
                                line_items = assigned.get(location_id, [])
                                line_height = max(
                                    64 if is_leaf else 34, len(line_items) * (TIMELINE_BAR_HEIGHT + TIMELINE_ROW_GAP) + 4)
                                has_strip = is_leaf and row.get("bed_length") is not None
                                strip_offset = OCC_STRIP_HEIGHT + 3 if has_strip else 0
                                line_height += strip_offset          # bande d'occupation = en-tête de ligne
                                line = ui.row().classes(
                                    "parcel-calendar-row w-full items-stretch no-wrap "
                                    "border-b border-grey-3 gap-0"
                                ).style(
                                    f"height:{line_height}px;min-width:"
                                    f"{PARCEL_LABEL_WIDTH + TIMELINE_WIDTH}px;background:{background}"
                                )
                                line.on("click", lambda e, lid=location_id: select_location(lid))
                                line.props(f"data-loc={location_id}")
                                with line:
                                    with ui.row().classes(
                                            "relative shrink-0 items-center no-wrap gap-1 px-2"
                                    ).style(
                                        f"width:{PARCEL_LABEL_WIDTH}px;padding-left:{indent + 8}px"
                                    ):
                                        if view["edit"]:
                                            cb = ui.checkbox(value=location_id in view["checked"])
                                            cb.on_value_change(
                                                lambda e, lid=location_id: toggle_checked(lid, e.value))
                                        ui.label(row["name"]).classes(
                                            "font-medium cursor-pointer truncate min-w-[40px]")
                                        if row.get("area") is not None:
                                            ui.label(f"{fr_num(row['area'], 1)} m²").classes(
                                                "text-xs text-grey-7 shrink-0 ml-auto").tooltip(
                                                "Surface totale de l'emplacement")
                                        warning = alerts_by_location.get(location_id, [])
                                        if warning:
                                            ui.icon("warning", color="negative").tooltip(
                                                "\n".join(warning))
                                        if has_strip:                # intitulé de la bande d'occupation
                                            ui.label("Occupation (année)").classes(
                                                "absolute text-grey-7 px-2").style(
                                                f"left:0;top:1px;width:{PARCEL_LABEL_WIDTH}px;"
                                                f"height:{OCC_STRIP_HEIGHT}px;line-height:{OCC_STRIP_HEIGHT}px;"
                                                "font-size:10px;background:#eceff1;"
                                                "border-bottom:1px dashed #90a4ae")
                                        if view["picked"] is not None:
                                            disable_here = not _has_room(
                                                rows, occupations, location_id, view["picked"], False)
                                            ui.button(icon="check",
                                                on_click=lambda e, lid=location_id: assign(lid, False)
                                            ).props("dense flat round size=sm").tooltip(
                                                "Pas de place" if disable_here else "Placer ici"
                                            ).set_enabled(not disable_here)
                                            disable_follow = not _has_room(
                                                rows, occupations, location_id, view["picked"], True)
                                            ui.button(icon="playlist_add_check",
                                                on_click=lambda e, lid=location_id: assign(lid, True)
                                            ).props("dense flat round size=sm").tooltip(
                                                "Pas de place" if disable_follow else "Placer ici et suivants"
                                            ).set_enabled(not disable_follow)
                                    with ui.element("div").classes(
                                            "relative shrink-0 overflow-hidden"
                                    ).style(
                                        f"width:{TIMELINE_WIDTH}px;height:{line_height}px"
                                    ).mark("parcel-table-calendar-row").props("data-timeline=1"):
                                        ui.html(parcel_logic.build_parcel_calendar_row_grid_svg(
                                            view["year"], TIMELINE_WIDTH, line_height
                                        ), sanitize=False).classes(
                                            "absolute inset-0 pointer-events-none")
                                        for slot, item in enumerate(line_items):
                                            span = parcel_logic.occupation_span(
                                                item.get("start"), item.get("end"), view["year"])
                                            if span is None:
                                                continue
                                            left = span[0] * TIMELINE_WIDTH
                                            bar_width = max(
                                                2, (span[1] - span[0]) * TIMELINE_WIDTH)
                                            label = (f"{item.get('crop') or '—'} — "
                                                     f"{item.get('variety') or '—'} · "
                                                     f"{fr_num(item.get('length') or 0, 1)} m")
                                            color = item.get("crop_color") or "#66bb6a"
                                            bar = ui.element("div").classes(
                                                "absolute flex items-center gap-1 overflow-hidden "
                                                "whitespace-nowrap rounded px-1 text-white cursor-pointer"
                                            ).style(
                                                f"left:{left:.2f}px;"
                                                f"top:{2 + strip_offset + slot * (TIMELINE_BAR_HEIGHT + TIMELINE_ROW_GAP)}px;"
                                                f"width:{bar_width:.2f}px;height:{TIMELINE_BAR_HEIGHT}px;"
                                                f"background:{color};z-index:1;font-size:20px;line-height:24px"
                                            ).mark("parcel-table-calendar-bar").props(
                                                f"data-drag-planting={item['planting_id']} "
                                                f"data-from={location_id} "
                                                f"data-start={str(item.get('start'))[:10]}")
                                            bar.on(
                                                "click.stop",
                                                lambda e, pid=item["planting_id"]:
                                                open_series_dialog(store, pid, refresh_parcel_views))
                                            bar.tooltip(
                                                f"{label} · {fmt_date(item.get('start'))} → "
                                                f"{fmt_date(item.get('end'))}. Cliquer pour modifier.")
                                            with bar:
                                                if bar_width >= 72:
                                                    ui.label(label).classes("truncate")
                                        if has_strip:
                                            segments = parcel_logic.occupation_profile(
                                                rows, yearly, location_id, view["year"])
                                            ui.html(parcel_logic.build_occupation_strip_svg(
                                                view["year"], TIMELINE_WIDTH, OCC_STRIP_HEIGHT, segments),
                                                sanitize=False).classes("absolute").style(
                                                f"left:0;top:1px;width:{TIMELINE_WIDTH}px;"
                                                f"height:{OCC_STRIP_HEIGHT}px;z-index:1;"
                                                "border-bottom:1px dashed #90a4ae;background:#eceff1"
                                            ).mark("parcel-occupation-strip")
                            if not rows:
                                ui.label("Aucun emplacement. Active le mode édition pour en ajouter.")
                            else:
                                ui.label("Bande en haut de chaque planche : taux d'occupation sur toute l'année "
                                         "(gris jusqu'à 100 %, rouge hachuré au-delà).").classes(
                                    "text-caption text-grey-7 no-print")

                        if view["show_plantings"]:
                            with ui.column().classes(
                                    "parcel-unplaced-panel w-[340px] shrink-0 border-l pl-3 no-print"):
                                ui.label("Séries à placer").classes("text-lg font-medium")
                                for planting in plantings:
                                    picked = view["picked"] == int(planting["planting_id"])
                                    card = ui.card().classes(
                                        "w-full cursor-pointer " +
                                        ("bg-green-1" if picked else ""))
                                    card.props(f"data-drag-planting={int(planting['planting_id'])}")
                                    card.on("click", lambda e, pid=int(planting["planting_id"]):
                                            pick_planting(pid))
                                    with card:
                                        with ui.row().classes("items-center gap-2 no-wrap"):
                                            image = variety_image(planting)
                                            if image:
                                                ui.image(
                                                    f"/illustrations_potager/{quote(image)}"
                                                ).classes("w-8 h-8 shrink-0 object-contain")
                                            else:
                                                ui.icon("image_not_supported").classes(
                                                    "w-8 h-8 shrink-0 text-grey-5")
                                            ui.label(f"{planting.get('crop') or '—'} — "
                                                     f"{planting.get('variety') or '—'}").classes(
                                                         "font-medium")
                                        ui.label(
                                            f"{fmt_date(planting.get('start'))} → "
                                            f"{fmt_date(planting.get('end'))} · "
                                            + ("longueur à définir" if planting["no_length"]
                                               else f"reste {fr_num(planting['to_place'], 1)} m")
                                        ).classes("text-sm text-grey-7")
                                if not plantings:
                                    ui.label("Aucune série à placer pour cette année.").classes(
                                        "text-grey-7")

                    if view["edit"]:
                        with ui.row().classes("w-full gap-2 mt-2"):
                            ui.button("Ajouter des emplacements", icon="add",
                                      on_click=lambda: open_create([None]))
                            parents = sorted(view["checked"]) or (
                                [view["selected"]] if view["selected"] is not None else [])
                            ui.button("Ajouter des sous-emplacements", icon="account_tree",
                                      on_click=lambda: open_create(parents)).set_enabled(bool(parents))
                            ui.button("Dupliquer", icon="content_copy",
                                      on_click=duplicate_selected).set_enabled(
                                          view["selected"] is not None)
                            ui.button("Modifier", icon="edit",
                                      on_click=edit_selected).set_enabled(
                                          view["selected"] is not None)
                            ui.button("Déplacer", icon="drive_file_move",
                                      on_click=move_selected).set_enabled(
                                          view["selected"] is not None)
                            ui.button("Supprimer", icon="delete",
                                      on_click=delete_selected).props("color=negative").set_enabled(
                                          view["selected"] is not None)

                def set_year(delta: int) -> None:
                    view["year"] += delta
                    save_calendar_position()
                    year_label.set_text(str(view["year"]))
                    parcel_content.refresh()

                def search_changed(event) -> None:
                    view["search"] = event.value or ""
                    parcel_content.refresh()

                def toggle_checked(location_id: int, checked: bool) -> None:
                    if checked:
                        view["checked"].add(location_id)
                    else:
                        view["checked"].discard(location_id)

                def select_location(location_id: int) -> None:
                    view["selected"] = location_id
                    if view["edit"]:
                        parcel_content.refresh()

                def pick_planting(planting_id: int) -> None:
                    view["picked"] = None if view["picked"] == planting_id else planting_id
                    parcel_content.refresh()

                def _has_room(rows: list[dict], occupations: list[dict],
                              target_id: int, planting_id: int, following: bool) -> bool:
                    planting = next((p for p in store.plantings_to_place(
                        view["year"], None, include_placed=True)
                        if int(p["planting_id"]) == int(planting_id)), None)
                    if planting is None or not planting.get("start") or not planting.get("end"):
                        return False
                    targets = parcel_logic.leaves_under(rows, target_id)
                    if following:
                        targets.extend(lid for sibling in parcel_logic.following_siblings(
                            rows, target_id) for lid in parcel_logic.leaves_under(rows, sibling))
                    total = sum(parcel_logic.free_length(
                        rows, occupations, lid, planting["start"], planting["end"], planting_id)
                        for lid in dict.fromkeys(targets))
                    return total >= math.ceil(float(planting["to_place"]))

                def assign(location_id: int, following: bool) -> None:
                    place(int(view["picked"]), location_id, following)

                def open_create(parent_ids: list[int | None]) -> None:
                    if not store.writable:
                        ui.notify(store.status or "Écriture impossible.", type="warning")
                        return
                    with ui.dialog() as dialog, ui.card().classes("w-[420px]"):
                        ui.label("Ajouter des emplacements").classes("text-lg font-bold")
                        name = ui.input("Nom de départ", value="1")
                        count = ui.number("Nombre", value=1, min=1, max=100, precision=0)
                        length = ui.number("Longueur (m)", value=4, min=0)
                        width = ui.number("Largeur (m)", value=0.8, min=0)
                        preview = ui.label()

                        def update_names() -> None:
                            try:
                                preview.set_text(" · ".join(parcel_logic.generate_names(
                                    name.value, int(count.value or 1))))
                            except DBGardenError as error:
                                preview.set_text(str(error))

                        def create() -> None:
                            try:
                                store.create_locations(
                                    parent_ids, name.value, int(count.value),
                                    length.value, width.value, year=view["year"])
                            except DBGardenError as error:
                                notify_error(error)
                                return
                            dialog.close()
                            ui.notify("Emplacements ajoutés.", type="positive")
                            parcel_content.refresh()
                            rotation_content.refresh()

                        name.on_value_change(update_names)
                        count.on_value_change(update_names)
                        update_names()
                        with ui.row().classes("w-full justify-end"):
                            ui.button("Annuler", on_click=dialog.close).props("flat")
                            ui.button("Ajouter", on_click=create).props("color=primary")
                    dialog.on("hide", dialog.delete)
                    dialog.open()

                def edit_selected() -> None:
                    location = store.get_location(view["selected"], view["year"])
                    if location is None:
                        return
                    with ui.dialog() as dialog, ui.card().classes("w-[420px]"):
                        ui.label("Modifier l'emplacement").classes("text-lg font-bold")
                        name = ui.input("Nom", value=location["name"])
                        length = ui.number("Longueur (m)", value=location["bed_length"], min=0)
                        width = ui.number("Largeur (m)", value=location["bed_width"], min=0)
                        path = ui.number("Largeur d'allée (cm)", value=location["path_width"], min=0)
                        greenhouse = ui.checkbox("Serre", value=bool(location["greenhouse"]))
                        surface = ui.number("Surface (m²)", value=location["surface"], min=0)

                        def save() -> None:
                            try:
                                store.save_location({
                                    "name": name.value, "bed_length": length.value,
                                    "bed_width": width.value, "path_width": path.value,
                                    "greenhouse": greenhouse.value, "surface": surface.value,
                                }, view["selected"], year=view["year"])
                            except DBGardenError as error:
                                notify_error(error)
                                return
                            dialog.close()
                            parcel_content.refresh()
                            rotation_content.refresh()

                        with ui.row().classes("w-full justify-end"):
                            ui.button("Annuler", on_click=dialog.close).props("flat")
                            ui.button("Enregistrer", on_click=save).props("color=primary")
                    dialog.on("hide", dialog.delete)
                    dialog.open()

                def duplicate_selected() -> None:
                    try:
                        store.duplicate_location(view["selected"], view["year"])
                    except DBGardenError as error:
                        notify_error(error)
                        return
                    parcel_content.refresh()

                def move_selected() -> None:
                    rows = store.location_tree(view["year"])
                    options = {"": "Racine", **{
                        str(row["location_id"]): row["path"] for row in rows
                        if int(row["location_id"]) != int(view["selected"])
                        and int(row["location_id"]) not in
                        parcel_logic.descendants(rows, view["selected"])
                    }}
                    with ui.dialog() as dialog, ui.card():
                        ui.label("Déplacer l'emplacement").classes("text-lg font-bold")
                        parent = ui.select(options, value="", label="Nouvel emplacement parent")

                        def move() -> None:
                            try:
                                store.move_location(
                                    view["selected"],
                                    int(parent.value) if parent.value not in ("", None) else None)
                            except DBGardenError as error:
                                notify_error(error)
                                return
                            dialog.close()
                            parcel_content.refresh()

                        ui.button("Déplacer", on_click=move)
                    dialog.on("hide", dialog.delete)
                    dialog.open()

                def delete_selected() -> None:
                    impact = store.location_delete_impact(view["selected"], view["year"])
                    message = (
                        f"Supprimer {impact['locations']} emplacement(s), "
                        f"{impact['plantings']} liaison(s) de série, {impact['tasks']} tâche(s), "
                        f"{impact['notes']} note(s) et {impact['expenses']} dépense(s) ?"
                    )

                    def remove() -> None:
                        try:
                            store.delete_location(view["selected"], view["year"])
                        except DBGardenError as error:
                            notify_error(error)
                            return
                        view["selected"] = None
                        parcel_content.refresh()
                        rotation_content.refresh()

                    confirm(message, remove)

                with ui.row().classes("w-full items-center gap-2 no-print"):
                    ui.label("Parcellaire").classes("text-2xl font-bold")
                    show_cb = ui.checkbox("Séries à placer", value=view["show_plantings"])
                    show_cb.on_value_change(lambda e: (
                        view.update(show_plantings=bool(e.value)), save_calendar_position(),
                        parcel_content.refresh()))
                    ui.input(placeholder="Rechercher…", on_change=search_changed).props(
                        "dense outlined clearable").classes("w-48")
                    ui.space()
                    ui.button("«", on_click=lambda: set_year(-1)).props(
                        "flat dense").mark("parcel-year-prev")
                    year_label = ui.label(str(view["year"])).classes(
                        "min-w-20 text-center").mark("parcel-year-label")
                    ui.button("»", on_click=lambda: set_year(1)).props(
                        "flat dense").mark("parcel-year-next")
                    ui.button(
                        "PDF", icon="picture_as_pdf",
                        on_click=lambda: ui.run_javascript("window.print()"),
                    ).props("flat no-caps").tooltip(
                        "Imprimer le parcellaire ou l’enregistrer en PDF"
                    ).mark("parcel-calendar-pdf")
                    edit_button = ui.button("Mode édition", icon="edit",
                                            on_click=lambda: toggle_edit())
                    if not store.writable:
                        edit_button.disable()

                def toggle_edit() -> None:
                    view["edit"] = not view["edit"]
                    view["checked"].clear()
                    edit_button.set_text("Terminer l'édition" if view["edit"] else "Mode édition")
                    parcel_content.refresh()

                parcel_content()

            with ui.tab_panel(rotation_tab):
                @ui.refreshable
                def rotation_content():
                    tree_rows = store.location_tree(view["year"])
                    rows = [r for r in tree_rows if r.get("is_leaf")]
                    occupations = store.location_occupations()
                    dates = [str(row["start"])[:4] for row in occupations if row.get("start")]
                    first_year = min(map(int, dates), default=view["year"])
                    last_year = max(map(int, dates), default=view["year"]) + 1
                    years = list(range(first_year, last_year + 1))
                    rotation_alerts = parcel_logic.rotation_conflicts(
                        tree_rows, occupations)
                    capacity_alerts = parcel_logic.capacity_conflicts(
                        tree_rows, occupations)
                    alert_pairs = {(int(a["location_id"]), int(a["planting_id"]))
                                   for a in rotation_alerts}
                    alert_pairs.update(
                        (int(a["location_id"]), int(pid))
                        for a in capacity_alerts for pid in a["planting_ids"])
                    ui.label(f"{len(rotation_alerts) + len(capacity_alerts)} alerte(s)").classes(
                        "text-sm text-grey-7")
                    rotation_catalog = ImageCatalog()
                    crop_images: dict[str, str | None] = {}
                    rotation_image_error = False

                    def crop_image(item: dict) -> str | None:
                        """Illustration de l'espèce (image de la première variété rencontrée)."""
                        nonlocal rotation_image_error
                        crop = str(item.get("crop") or "")
                        if crop not in crop_images:
                            try:
                                image = rotation_catalog.display_image(
                                    crop, str(item.get("variety") or ""))
                                crop_images[crop] = (f"/illustrations_potager/{quote(image)}"
                                                     if image else None)
                            except ImageMappingError as error:
                                crop_images[crop] = None
                                if not rotation_image_error:
                                    notify_error(error)
                                    rotation_image_error = True
                        return crop_images[crop]

                    parts = ['<div class="overflow-x-auto"><table class="q-table w-full"><thead><tr>',
                             '<th>Planche</th>']
                    parts.extend(f"<th>{year}</th>" for year in years)
                    parts.append("</tr></thead><tbody>")
                    for bed in rows:
                        parts.append(f'<tr><td>{html.escape(str(bed["path"]))}</td>')
                        for y in years:
                            year_items = [item for item in occupations
                                          if parcel_logic.linked(
                                              tree_rows, int(bed["location_id"]),
                                              int(item["location_id"]))
                                          and item.get("start")
                                          and str(item["start"])[:4] == str(y)]
                            labels = []                       # une entrée par espèce (sans la variété)
                            cell_crops: dict[str, str | None] = {}
                            family_color = "#eeeeee"
                            alerted = False
                            for item in year_items:
                                crop = str(item.get("crop") or "—")
                                labels.append(crop)
                                if crop not in cell_crops:
                                    cell_crops[crop] = crop_image(item)
                                color = str(item.get("family_color") or "")
                                if re.fullmatch(r"#[0-9a-fA-F]{6}", color):
                                    rgb = [int(color[index:index + 2], 16)
                                           for index in (1, 3, 5)]
                                    family_color = "#" + "".join(
                                        f"{round(channel + (255 - channel) * 0.82):02x}"
                                        for channel in rgb)
                                alerted |= (int(item["location_id"]), int(item["planting_id"])) in alert_pairs
                                alerted |= any(pid == int(item["planting_id"])
                                               and parcel_logic.linked(
                                                   tree_rows, alert_location, int(bed["location_id"]))
                                               for alert_location, pid in alert_pairs)
                            tooltip = html.escape("\n".join(dict.fromkeys(labels)), quote=True)
                            style = f"background:{family_color};"
                            if alerted:
                                style += "border:2px solid #d32f2f;"
                            content = '<div style="display:flex;flex-wrap:wrap;gap:2px 10px">' + "".join(
                                '<span style="display:inline-flex;align-items:center;gap:4px">'
                                + (f'<img src="{html.escape(url, quote=True)}" alt="" '
                                   'style="width:28px;height:28px;object-fit:contain" />' if url else "")
                                + f"{html.escape(name)}</span>"
                                for name, url in cell_crops.items()) + "</div>"
                            parts.append(f'<td style="{style}" title="{tooltip}">{content}</td>')
                        parts.append("</tr>")
                    parts.append("</tbody></table></div>")
                    ui.html("".join(parts), sanitize=False)
                    families = store.ref_options("family")
                    ui.label("Familles : " + " · ".join(families.values())).classes(
                        "text-sm text-grey-7")

                rotation_content()

            with ui.tab_panel(vue_tab):
                views_vue.render()

        def refresh_parcel_views() -> None:
            parcel_content.refresh()
            rotation_content.refresh()

        dialogs = ui.column()           # hors des zones redessinées

        def place(planting_id: int, target: int, following: bool = False) -> None:
            def done() -> None:
                view["picked"] = None
                ui.notify("Série placée.", type="positive")
                refresh_parcel_views()

            planting = store.get_planting(planting_id)
            if planting is None or float(planting["length"] or 0) > 0 or planting["emplacements"]:
                try:
                    store.assign_planting(planting_id, target, following)
                except DBGardenError as error:
                    notify_error(error)
                    return
                done()
                return

            with dialogs, ui.dialog() as dialog, ui.card():
                ui.label(f"{planting['crop']} — longueur à définir").classes("font-bold")
                length = ui.number("Longueur (m)", min=1, step=1, format="%d").props("autofocus")

                def confirm_length() -> None:
                    if not length.value or length.value < 1:
                        ui.notify("Saisis une longueur d'au moins 1 m.", type="warning")
                        return
                    try:
                        store.set_planting_length(planting_id, int(length.value))
                        try:
                            store.assign_planting(planting_id, target, following)
                        except DBGardenError:
                            store.set_planting_length(planting_id, 0)   # rien n'est changé
                            raise
                    except DBGardenError as error:
                        notify_error(error)
                        return
                    dialog.close()
                    done()

                length.on("keydown.enter", confirm_length)
                with ui.row().classes("w-full justify-end"):
                    ui.button("Annuler", on_click=dialog.close).props("flat")
                    ui.button("Placer", on_click=confirm_length).props("color=primary")
            dialog.open()

        def on_drop(event) -> None:
            args = event.args
            planting_id, source, target = int(args["planting"]), args["from"], int(args["to"])
            try:
                if source is None:                  # venue des « Séries à placer »
                    place(planting_id, int(target))
                    return
                elif int(source) == target:         # même ligne : date de plantation
                    day = store.shift_planting(planting_id, int(args["days"]), keep_sowing=True)
                    message = f"Plantation déplacée au {fmt_date(day)}."
                else:
                    store.move_assignment(planting_id, int(source), target, view["year"])
                    message = "Série déplacée."
            except (DBGardenError, ValueError) as error:
                notify_error(error)
                return
            view["picked"] = None
            ui.notify(message, type="positive")
            refresh_parcel_views()

        ui.on("parcel_drop", on_drop)
        ui.add_body_html(parcel_drag.SCRIPT)
