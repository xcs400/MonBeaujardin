"""Module Plan de culture : calendrier des séries et formulaire d'édition."""
from __future__ import annotations

from collections.abc import Callable
from datetime import date
from urllib.parse import quote

from nicegui import app, ui

import appstate
import parcel_logic
import plan_logic
import plan_sheet
from store import QropError
from ui_kit import confirm, fmt_date, fr_num, notify_error, page_frame, require_db
from variety_images import ImageCatalog, ImageMappingError


ROW_HEIGHT = 44
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
SHEET_CSS = """
.plan-sheet .q-table__middle { max-height: 68vh; }
.plan-sheet thead tr th { position: sticky; top: 0; z-index: 2; background: #e8f0e3; font-weight: 600; }
.plan-sheet tbody td:nth-child(-n+2), .plan-sheet thead th:nth-child(-n+2) {
  position: sticky; background: #fff; z-index: 1; }
.plan-sheet tbody td:first-child, .plan-sheet thead th:first-child { left: 0; }
.plan-sheet tbody td:nth-child(2), .plan-sheet thead th:nth-child(2) { left: 48px; }
.plan-sheet thead th:nth-child(-n+2) { z-index: 3; background: #e8f0e3; }
.plan-sheet-copy tbody td:nth-child(3), .plan-sheet-copy thead th:nth-child(3) {
  position: sticky; left: 96px; background: #fff; z-index: 1; }
.plan-sheet-copy thead th:nth-child(3) { z-index: 3; background: #e8f0e3; }
.plan-sheet tbody tr:hover td { background: #f1f8e9; }
.plan-sheet td { white-space: nowrap; }
.plan-sheet tbody td.plan-date-pair-0 { background-color: #e8f2de; }
.plan-sheet tbody td.plan-date-pair-1 { background-color: #d5e7c4; }
.plan-sheet thead th.plan-date-pair-0 { background-color: #dcead2; }
.plan-sheet thead th.plan-date-pair-1 { background-color: #c9ddb6; }
.plan-sheet td.plan-sheet-img, .plan-sheet th.plan-sheet-img { padding: 2px 6px; }
"""
IMAGE_COLUMN = {"name": "image", "label": "", "field": "image", "align": "center", "sortable": False,
                "classes": "plan-sheet-img", "headerClasses": "plan-sheet-img",
                "style": "width:48px;min-width:48px;max-width:48px",
                "headerStyle": "width:48px;min-width:48px;max-width:48px"}


def image_urls(rows: list[dict]) -> dict[tuple[str, str], str | None]:
    """URL de l'illustration de chaque (culture, variété), comme dans Récoltes (None si aucune)."""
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
        except ImageMappingError as exc:
            images[key] = None
            if not error_notified:
                notify_error(exc)
                error_notified = True
    return images


def saved_sheet_columns() -> list[str]:
    """Colonnes mémorisées de l'utilisateur ; réinitialisées quand de nouvelles colonnes par défaut apparaissent."""
    storage = app.storage.user
    if storage.get("plan_sheet_columns_version") != plan_sheet.COLUMNS_VERSION:
        storage["plan_sheet_columns"] = list(plan_sheet.DEFAULT_VISIBLE)
        storage["plan_sheet_columns_version"] = plan_sheet.COLUMNS_VERSION
    return plan_sheet.sanitize_columns(storage.get("plan_sheet_columns") or plan_sheet.DEFAULT_VISIBLE)


def render_sheet(shown: list[dict], keys: list[str], year: int, on_open: Callable[[int], object],
                 copy_mode: bool, selected_ids: list[int],
                 on_start_copy: Callable[[], object], on_cancel_copy: Callable[[], object],
                 on_selection_change: Callable[[list[int]], object],
                 on_copy: Callable[[], object]) -> None:
    """Onglet « Tableur » : les séries filtrées en tableau triable, exportable, éditable au clic."""
    rows = plan_sheet.sheet_rows(shown)
    with ui.row().classes("items-center gap-2 no-print"):
        ui.button("Excel (.xlsx)", icon="download", on_click=lambda: ui.download(
            plan_sheet.to_xlsx(rows, keys), f"plan_de_culture_{year}.xlsx", XLSX)
        ).props("flat no-caps dense")
        ui.button("CSV", icon="download", on_click=lambda: ui.download(
            plan_sheet.to_csv(rows, keys), f"plan_de_culture_{year}.csv", "text/csv")
        ).props("flat no-caps dense")
        if copy_mode:
            ui.button(f"Valider la copie vers {year + 1}", icon="content_copy",
                      on_click=on_copy).props("color=primary dense")
            ui.button("Annuler", on_click=on_cancel_copy).props("flat dense")
            ui.label("Sélectionne les séries à copier.").classes("text-xs text-grey-7")
        else:
            ui.button("Dupliquer vers année n+1", icon="content_copy",
                      on_click=on_start_copy).props("flat no-caps dense")
            ui.label("Clique sur un en-tête pour trier, sur une ligne pour modifier la série."
                     ).classes("text-xs text-grey-7")
    images = image_urls(rows)
    table_rows = plan_sheet.table_rows(rows, keys)
    for source, item in zip(rows, table_rows):
        item["image"] = images.get((source.get("crop") or "", source.get("variety") or ""))
    table = ui.table(
        columns=[IMAGE_COLUMN, *plan_sheet.table_columns(keys)], rows=table_rows,
        row_key="planting_id", pagination={"rowsPerPage": 0},
        selection="multiple" if copy_mode else None,
    ).props("dense flat bordered hide-pagination").classes(
        "plan-sheet plan-sheet-copy w-full" if copy_mode else "plan-sheet w-full"
    ).mark("plan-sheet")
    if copy_mode:
        table.selected = [row for row in table_rows if row["planting_id"] in selected_ids]
        table.add_slot("header-selection",
                       '<q-th auto-width><q-checkbox v-model="props.selected" /></q-th>')
        selection_cell = ('<q-td auto-width @click.stop>'
                          '<q-checkbox v-model="props.selected" dense /></q-td>')
        row_class = ""
        row_click = ""
    else:
        selection_cell = ""
        row_class = "cursor-pointer"
        row_click = '@click="$parent.$emit(\'rowclick\', props.row.planting_id)"'
    template = """
      <q-tr :props="props" class="ROW_CLASS" ROW_CLICK>
        SELECTION_CELL
        <q-td v-for="col in props.cols" :key="col.name" :props="props">
          <img v-if="col.name === 'image'" :src="props.row.image || undefined" alt=""
               v-show="props.row.image" style="width:32px;height:32px;object-fit:contain;display:block" />
          <template v-else>{{ props.row[col.name + '__fr'] }}</template>
        </q-td>
      </q-tr>"""
    table.add_slot("body", template.replace("ROW_CLASS", row_class)
                   .replace("ROW_CLICK", row_click)
                   .replace("SELECTION_CELL", selection_cell))
    if copy_mode:
        table.on_select(lambda e: on_selection_change(
            [int(row["planting_id"]) for row in e.selection]))
    else:
        table.on("rowclick", lambda e: on_open(int(e.args)))


def with_icon(field, name: str):
    """Ajoute une icône à gauche d'un champ (retourne le champ)."""
    with field.add_slot("prepend"):
        ui.icon(name)
    return field


def section(icon: str, title: str) -> None:
    """Titre de groupe du formulaire."""
    with ui.row().classes("items-center gap-2 mt-1"):
        ui.icon(icon, color="primary")
        ui.label(title).classes("text-subtitle1 font-medium text-primary")


def open_series_dialog(store, planting_id: int | None,
                       refresh_page: Callable[[], object]) -> None:
    if planting_id is not None:
        planting = store.get_planting(planting_id)
        if planting is None:
            ui.notify("Cette série n'existe plus.", type="warning")
            refresh_page()
            return
    else:
        planting = None
    if not store.writable:
        ui.notify(store.status or "Écriture impossible.", type="warning")
        return

    editing = planting is not None
    crop_options = store.ref_options("crop")
    unit_options = store.ref_options("unit")
    keyword_options = store.ref_options("keyword")
    selected_location_ids = {r["location_id"] for r in planting["emplacements"]} if planting else set()
    location_options = {
        r["location_id"]: r["path"] for r in store.list_locations()
        if r["is_leaf"] or r["location_id"] in selected_location_ids
    }

    crop_id = planting["crop_id"] if planting else next(iter(crop_options), None)
    variety_options = {r["variety_id"]: r["variety"]
                       for r in store.ref_list("variety", crop_id)}
    variety_id = planting["variety_id"] if planting else next(iter(variety_options), None)
    planting_date_value = planting["planting_date"] if planting else date.today().isoformat()
    try:
        week_year = [date.fromisoformat(str(planting_date_value)[:10]).year]
    except ValueError:
        week_year = [date.today().year]

    with ui.dialog() as dlg, ui.card().classes("w-[min(1100px,96vw)] max-w-none"):
        ui.label("Modifier la série" if editing else "Nouvelle série").classes(
            "text-xl font-bold")
        with ui.row().classes("w-full gap-6 items-start"):
            with ui.column().classes("w-[420px] gap-2"):
                section("eco", "Culture")
                crop_select = with_icon(ui.select(crop_options, value=crop_id,
                                        label="Espèce").props("outlined dense"), "eco")
                variety_select = with_icon(ui.select(variety_options, value=variety_id,
                                           label="Variété").props("outlined dense"), "spa")
                type_select = ui.radio(
                    {1: "Semis direct", 2: "Plant élevé", 3: "Plant acheté"},
                    value=planting["planting_type"] if planting else 1)
                greenhouse_cb = ui.checkbox("Sous serre",
                                            value=bool(planting["in_greenhouse"]) if planting else False)
                culture_note = ui.label().classes("text-caption text-primary")

                section("event", "Calendrier")
                planting_date_in = with_icon(ui.input(
                    "Date de plantation",
                    value=planting_date_value
                ).props("outlined dense"), "event")
                planting_week_out = ui.input("Semaine de la date saisie").props(
                    "outlined dense readonly").classes("w-full")
                dtt_in = with_icon(ui.number("Jours en pépinière",
                                    value=planting["dtt"] if planting else 0,
                                    min=0).props("outlined dense"), "grass")
                dtm_in = with_icon(ui.number("Jours jusqu'à récolte",
                                   value=planting["dtm"] if planting else 0,
                                   min=0).props("outlined dense"), "schedule")
                window_in = with_icon(ui.number("Fenêtre de récolte (jours)",
                                      value=planting["harvest_window"] if planting else 0,
                                      min=0).props("outlined dense"), "date_range")
                sowing_date_out = ui.input("Date de semis calculée").props(
                    "outlined dense readonly").classes("w-full")
                planting_date_out = ui.input("Date de plantation calculée").props(
                    "outlined dense readonly").classes("w-full")
                harvest_start_out = ui.input("Début de récolte calculé").props(
                    "outlined dense readonly").classes("w-full")
                harvest_end_out = ui.input("Fin de récolte calculée").props(
                    "outlined dense readonly").classes("w-full")
            with ui.column().classes("w-[300px] gap-2"):
                section("straighten", "Implantation")
                length_in = with_icon(ui.number("Longueur de planche (m)",
                                      value=planting["length"] if planting else 0,
                                      min=0).props("outlined dense"), "straighten")
                rows_in = with_icon(ui.number("Rangs",
                                    value=planting["rows"] if planting else 1,
                                    min=1).props("outlined dense"), "view_week")
                spacing_in = with_icon(ui.number("Espacement sur le rang (cm)",
                                       value=planting["spacing_plants"] if planting else 0,
                                       min=0).props("outlined dense"), "swap_horiz")
                spacing_rows_in = with_icon(ui.number("Espacement entre rangs (cm)",
                                            value=planting["spacing_rows"] if planting else 0,
                                            min=0).props("outlined dense"), "swap_vert")
                loss_in = with_icon(ui.number("Perte en pépinière (%)",
                                    value=planting["estimated_gh_loss"] if planting else 0,
                                    min=0).props("outlined dense"), "trending_down")
                seeds_in = with_icon(ui.number("Graines par trou",
                                     value=planting["seeds_per_hole"] if planting else 1,
                                     min=1).props("outlined dense"), "grain")
            with ui.column().classes("grow gap-2"):
                section("sell", "Vente")
                unit_select = with_icon(ui.select(unit_options,
                                        value=planting["unit_id"] if planting else None,
                                        label="Unité").props("outlined dense"), "scale")
                yield_in = with_icon(ui.number("Rendement par m",
                                     value=planting["yield_per_bed_meter"] if planting else 0,
                                     min=0).props("outlined dense"), "agriculture")
                price_in = with_icon(ui.number("Prix moyen",
                                     value=planting["average_price"] if planting else 0,
                                     min=0).props("outlined dense"), "euro")
                ui.label("Prix par unité choisie ci-dessus (€/kg si l'unité est le kg).").classes(
                    "text-caption text-grey-7")
                defaults_note = ui.label().classes("text-caption text-primary")

                section("place", "Emplacement")
                location_select = with_icon(ui.select(
                    location_options,
                    value=[r["location_id"] for r in planting["emplacements"]] if planting else [],
                    label="Emplacements",
                    multiple=True).props("outlined dense use-chips"), "place")
                keyword_select = with_icon(ui.select(
                    keyword_options,
                    value=planting["keyword_ids"] if planting else [],
                    label="Mots-clés",
                    multiple=True).props("outlined dense use-chips"), "label")
                preview = ui.label().classes(
                    "whitespace-pre-line p-3 rounded bg-green-1 text-sm")
                alert_preview = ui.label().classes(
                    "whitespace-pre-line text-orange-9 text-sm")
                free_preview = ui.label().classes("text-sm text-grey-7")

        if editing:
            ui.separator()
            ui.label("Notes").classes("text-lg font-medium")
            notes_box = ui.column().classes("gap-1")
            note_input = ui.input("Ajouter une note").props("outlined dense").classes("w-full")
            add_note_btn = ui.button("Ajouter", icon="add", on_click=lambda: add_note())

        with ui.row().classes("w-full justify-between"):
            left_buttons = ui.row()
            with left_buttons:
                if editing:
                    duplicate_btn = ui.button("Dupliquer", icon="content_copy",
                                              on_click=lambda: duplicate_it())
                    ui.button("Supprimer", icon="delete",
                              on_click=lambda: delete_it()).props("flat color=negative")
            with ui.row():
                ui.button("Annuler", on_click=dlg.close).props("flat")
                ui.button("Enregistrer", icon="check",
                          on_click=lambda: save()).props("color=primary")
    dlg.on("hide", dlg.delete)

    def refresh_varieties() -> None:
        cid = crop_select.value
        options = {r["variety_id"]: r["variety"]
                   for r in store.ref_list("variety", int(cid)) if cid not in (None, "")}
        variety_select.options = options
        if variety_select.value not in options:
            variety_select.value = next(iter(options), None)
        variety_select.update()

    def refresh_preview() -> None:
        try:
            ptype = int(type_select.value)
            dates = plan_logic.compute_dates(
                ptype, planting_date_in.value or "1970-01-01",
                int(dtt_in.value or 0), int(dtm_in.value or 0),
                int(window_in.value or 0))
            def date_with_week(iso: str | None) -> str:
                return (f"{fmt_date(iso)} · {plan_sheet.week_label(iso)}"
                        if iso else "—")

            planting_week_out.set_value(plan_sheet.week_label(dates["planting"]))
            sowing_date_out.set_value(date_with_week(dates["sowing"]))
            planting_date_out.set_value(date_with_week(dates["planting"]))
            harvest_start_out.set_value(date_with_week(dates["beg_harvest"]))
            harvest_end_out.set_value(date_with_week(dates["end_harvest"]))
            quantities = plan_logic.compute_quantities(
                float(length_in.value or 0), int(rows_in.value or 0),
                int(spacing_in.value or 0), int(loss_in.value or 0),
                int(seeds_in.value or 1), ptype)
            text = (
                f"Semis : {fmt_date(dates['sowing']) if dates['sowing'] else '—'}\n"
                f"Plantation : {fmt_date(dates['planting'])}\n"
                f"Récolte : {fmt_date(dates['beg_harvest'])} → {fmt_date(dates['end_harvest'])}\n"
                f"Plants nécessaires : {quantities['plants_needed']}  ·  "
                f"À démarrer : {quantities['plants_to_start']}  ·  "
                f"Graines : {quantities['seeds_number']}")
            preview.set_text(text)
            with store.read() as con:
                family_row = con.execute(
                    "SELECT family_id FROM crop WHERE crop_id=?",
                    (crop_select.value,)).fetchone()
            family_id = family_row["family_id"] if family_row else None
            alerts = store.alerts_for_planting({
                "location_ids": list(location_select.value or []),
                "planting_date": dates["planting"],
                "end_harvest_date": dates["end_harvest"],
                "length": length_in.value,
                "family_id": family_id,
            }, planting_id)
            alert_preview.set_text("\n".join(alerts))
            chosen = list(location_select.value or [])
            if len(chosen) == 1:
                location_id = int(chosen[0])
                rows = store.location_tree()
                selected_row = next((r for r in rows
                                     if int(r["location_id"]) == location_id), None)
                if selected_row and selected_row["is_leaf"]:
                    occupations = store.location_occupations()
                    free = parcel_logic.free_length(
                        rows, occupations, location_id, dates["planting"],
                        dates["end_harvest"], planting_id)
                    free_preview.set_text(
                        "Libre sur la planche : sans limite" if free == float("inf") else
                        f"Libre sur la planche : {fr_num(free, 1)} m")
                else:
                    free_preview.set_text("")
            else:
                free_preview.set_text("")
        except (QropError, ValueError, TypeError):
            preview.set_text("Renseigne une date et des valeurs valides.")
            planting_week_out.set_value("")
            sowing_date_out.set_value("")
            planting_date_out.set_value("")
            harvest_start_out.set_value("")
            harvest_end_out.set_value("")
            alert_preview.set_text("")
            free_preview.set_text("")

    def on_planting_date_change(event) -> None:
        value = str(event.value or "").strip()
        week_value = value.upper().replace(" ", "")
        if week_value.startswith("S") and week_value[1:].isdigit():
            week_number = int(week_value[1:])
            try:
                monday = date.fromisocalendar(week_year[0], week_number, 1)
            except ValueError:
                ui.notify(
                    f"La semaine S{week_number} n'existe pas en {week_year[0]}.",
                    type="warning")
                refresh_preview()
                return
            planting_date_in.set_value(monday.isoformat())
            refresh_preview()
            return
        try:
            week_year[0] = date.fromisoformat(value).year
        except ValueError:
            pass
        refresh_preview()

    known_lengths = ({r["location_id"]: r["length"] for r in planting["emplacements"]}
                     if planting else {})

    def locations_from_form() -> list[dict]:
        """Conserve la longueur déjà saisie par emplacement ; un seul emplacement
        reprend la longueur de la série, un nouvel emplacement aussi."""
        chosen = [int(v) for v in (location_select.value or [])]
        total = float(length_in.value or 0)
        return [{"location_id": v,
                 "length": known_lengths[v] if known_lengths.get(v) is not None
                 else total} for v in chosen]

    def values_from_form() -> dict:
        return {
            "variety_id": variety_select.value,
            "crop_id": crop_select.value,
            "planting_type": type_select.value,
            "in_greenhouse": greenhouse_cb.value,
            "planting_date": planting_date_in.value,
            "dtt": dtt_in.value,
            "dtm": dtm_in.value,
            "harvest_window": window_in.value,
            "length": length_in.value,
            "rows": rows_in.value,
            "spacing_plants": spacing_in.value,
            "spacing_rows": spacing_rows_in.value,
            "estimated_gh_loss": loss_in.value,
            "seeds_per_hole": seeds_in.value,
            "unit_id": unit_select.value,
            "yield_per_bed_meter": yield_in.value,
            "average_price": price_in.value,
            "locations": locations_from_form(),
            "keyword_ids": list(keyword_select.value or []),
            "finished": planting["finished"] if planting else None,
        }

    def save() -> None:
        try:
            pid = store.save_planting(values_from_form(),
                                      planting_id=planting_id)
        except QropError as e:
            notify_error(e)
            return
        dlg.close()
        ui.notify("Série enregistrée.", type="positive")
        refresh_page()

    def delete_it() -> None:
        with store.read() as con:
            harvest_count = con.execute(
                "SELECT COUNT(*) FROM harvest WHERE planting_id=?", (planting_id,)
            ).fetchone()[0]

        def do_delete() -> None:
            try:
                store.delete_planting(planting_id)
            except QropError as e:
                notify_error(e)
                return
            dlg.close()
            ui.notify("Série supprimée.", type="positive")
            refresh_page()

        confirm(
            f"Supprimer cette série ?\n{harvest_count} récolte(s) liée(s) sera/seront supprimée(s).",
            do_delete)

    def duplicate_it() -> None:
        try:
            store.duplicate_planting(planting_id, 365)
        except QropError as e:
            notify_error(e)
            return
        dlg.close()
        ui.notify("Série dupliquée.", type="positive")
        refresh_page()

    def refresh_notes() -> None:
        if not editing:
            return
        current = store.get_planting(planting_id)
        notes_box.clear()
        with notes_box:
            if not current["notes"]:
                ui.label("Aucune note").classes("text-grey-7 text-sm")
            for note in current["notes"]:
                ui.label(f"{fmt_date(note['date'])} — {note['content']}").classes("text-sm")

    def add_note() -> None:
        try:
            store.add_planting_note(planting_id, note_input.value)
        except QropError as e:
            notify_error(e)
            return
        note_input.value = ""
        refresh_notes()
        ui.notify("Note ajoutée.", type="positive")

    # Nouvelle série : unité, prix et rendement repris de la dernière série connue de la variété
    # (sinon de l'espèce). Un champ modifié à la main n'est plus jamais écrasé.
    touched: set[str] = set()
    applying = {"on": False}

    def apply_defaults() -> None:
        if editing:
            return
        found = store.last_sale_defaults(variety_select.value, crop_select.value)
        applying["on"] = True
        try:
            if "unit" not in touched:
                unit_id = found["unit_id"] if found else None
                unit_select.set_value(unit_id if unit_id in unit_options else None)
            if "yield" not in touched:
                yield_in.set_value(found["yield_per_bed_meter"] if found else 0)
            if "price" not in touched:
                price_in.set_value(found["average_price"] if found else 0)
        finally:
            applying["on"] = False
        shown = dict(found) if found else None          # la note ne cite que ce qui est encore prérempli
        if shown and "price" in touched:
            shown["price_source"] = None
        if shown and "yield" in touched:
            shown["yield_source"] = None
        defaults_note.set_text(plan_logic.sale_defaults_note(shown))

    def mark(name: str):
        return lambda: None if applying["on"] else touched.add(name)

    # Calendrier et implantation : repris de la dernière série connue (même variété, sinon espèce).
    # Le type et le mode (serre) choisis à la main restreignent la recherche aux séries de même type.
    culture_fields = {
        "type": (type_select, "planting_type", 1), "gh": (greenhouse_cb, "in_greenhouse", False),
        "dtt": (dtt_in, "dtt", 0), "dtm": (dtm_in, "dtm", 0), "window": (window_in, "harvest_window", 0),
        "rows": (rows_in, "rows", 1), "spacing": (spacing_in, "spacing_plants", 0),
        "spacing_rows": (spacing_rows_in, "spacing_rows", 0), "loss": (loss_in, "estimated_gh_loss", 0),
        "seeds": (seeds_in, "seeds_per_hole", 1)}

    def apply_culture() -> None:
        if editing:
            return
        found = store.last_culture_defaults(
            variety_select.value, crop_select.value,
            int(type_select.value) if "type" in touched else None,
            bool(greenhouse_cb.value) if "gh" in touched else None)
        applying["on"] = True
        try:
            for key, (element, field, default) in culture_fields.items():
                if key not in touched:
                    element.set_value(found[field] if found else default)
        finally:
            applying["on"] = False
        culture_note.set_text(plan_logic.culture_defaults_note(found))

    def on_mode_change(name: str):
        def handler() -> None:
            if applying["on"]:
                return
            touched.add(name)
            apply_culture()
        return handler

    for key, (element, _, _) in culture_fields.items():
        if key in ("type", "gh"):
            element.on_value_change(on_mode_change(key))
        else:
            element.on_value_change(mark(key))
    unit_select.on_value_change(mark("unit"))
    yield_in.on_value_change(mark("yield"))
    price_in.on_value_change(mark("price"))
    variety_select.on_value_change(lambda: (apply_defaults(), apply_culture()))
    crop_select.on_value_change(lambda: refresh_varieties())
    planting_date_in.on_value_change(on_planting_date_change)
    for element in (type_select, dtt_in, dtm_in, window_in,
                    length_in, rows_in, spacing_in, loss_in, seeds_in,
                    location_select, crop_select):
        element.on_value_change(lambda: refresh_preview())
    refresh_preview()
    apply_defaults()
    apply_culture()
    refresh_notes()
    dlg.open()
def render() -> None:
    store = appstate.STORE
    with page_frame("plan"):
        if not require_db():
            return
        family_refs = store.ref_options("family")
        sort_options = ["espèce", "date de plantation", "date de récolte"]
        saved_filters = app.storage.user.get("plan_filters", {})
        if not isinstance(saved_filters, dict):
            saved_filters = {}
        try:
            year = int(saved_filters.get("year", store.default_plan_year()))
            if not 1 <= year <= 9999:
                raise ValueError
        except (TypeError, ValueError):
            year = store.default_plan_year()
        try:
            family = int(saved_filters["family"])
            if family not in family_refs:
                family = None
        except (KeyError, TypeError, ValueError):
            family = None
        sort = saved_filters.get("sort")
        if sort not in sort_options:
            sort = "espèce"
        tab = saved_filters.get("tab")
        if tab not in ("calendrier", "tableur"):
            tab = "calendrier"
        saved_show_weeks = saved_filters.get("show_weeks", True)
        show_weeks = saved_show_weeks if isinstance(saved_show_weeks, bool) else True
        columns = saved_sheet_columns()
        view = {
            "year": year,
            "search": "",
            "family": family,
            "finished": False,
            "sort": sort,
            "tab": tab,
            "show_weeks": show_weeks,
            "column_settings_open": False,
            "columns": columns,
            "order_column": columns[0],
            "copy_mode": False,
            "copy_selected_ids": [],
        }
        ui.add_css(SHEET_CSS)

        def save_filters() -> None:
            app.storage.user["plan_filters"] = {
                "year": view["year"],
                "family": view["family"],
                "sort": view["sort"],
                "tab": view["tab"],
                "show_weeks": view["show_weeks"],
            }

        def start_copy() -> None:
            view["copy_mode"] = True
            view["copy_selected_ids"] = []
            content.refresh()

        def cancel_copy() -> None:
            view["copy_mode"] = False
            view["copy_selected_ids"] = []
            content.refresh()

        def selection_changed(ids: list[int]) -> None:
            view["copy_selected_ids"] = sorted(set(ids))

        def duplicate_selected() -> None:
            selected = sorted(set(view["copy_selected_ids"]))
            if not selected:
                ui.notify("Sélectionne au moins une série à copier.", type="warning")
                return
            if view["year"] >= 9999:
                ui.notify("Impossible de copier après l'année 9999.", type="negative")
                return
            target_year = view["year"] + 1

            def do_copy() -> None:
                copied = 0
                try:
                    for planting_id in selected:
                        source = store.get_planting(planting_id)
                        if source is None:
                            raise QropError("Une série sélectionnée n'existe plus.")
                        try:
                            source_date = date.fromisoformat(
                                str(source["planting_date"])[:10])
                        except (TypeError, ValueError) as exc:
                            raise QropError(
                                f"Date de plantation invalide pour la série {planting_id}.") from exc
                        try:
                            target_date = source_date.replace(year=target_year)
                        except ValueError:
                            target_date = date(target_year, source_date.month, 28)
                        shift_days = (target_date - source_date).days
                        store.duplicate_planting(planting_id, shift_days)
                        copied += 1
                except QropError as exc:
                    view["copy_mode"] = False
                    view["copy_selected_ids"] = []
                    if copied:
                        ui.notify(f"{copied} série(s) copiée(s), puis erreur : {exc}",
                                  type="negative")
                    else:
                        notify_error(exc)
                    content.refresh()
                    return
                view["copy_mode"] = False
                view["copy_selected_ids"] = []
                ui.notify(f"{copied} série(s) copiée(s) vers {target_year}.", type="positive")
                content.refresh()

            confirm(
                f"Copier {len(selected)} série(s) vers l'année {target_year} ?",
                do_copy, yes_label="Valider", danger=False)

        @ui.refreshable
        def content():
            rows = store.list_plan(view["year"])
            needle = view["search"].strip().lower()
            shown = []
            for row in rows:
                if not view["finished"] and row.get("finished"):
                    continue
                if view["family"] is not None and row.get("family_id") != view["family"]:
                    continue
                haystack = " ".join(str(row.get(k) or "") for k in
                                    ("crop", "variety", "emplacements", "family", "keywords"))
                if needle and needle not in haystack.lower():
                    continue
                shown.append(row)

            if view["sort"] == "date de plantation":
                shown.sort(key=lambda r: r.get("planting_date") or "")
            elif view["sort"] == "date de récolte":
                shown.sort(key=lambda r: r.get("beg_harvest_date") or "")
            else:
                shown.sort(key=lambda r: ((r.get("crop") or "").lower(),
                                          r.get("planting_date") or ""))

            ui.label(f"{len(shown)} série(s)").classes("text-lg font-medium")
            if not shown:
                ui.label("Aucune série pour cette sélection.").classes("text-grey-7 p-4")
                return

            if view["tab"] == "tableur":
                render_sheet(
                    shown, view["columns"], view["year"], lambda pid: open_dialog(pid),
                    view["copy_mode"], view["copy_selected_ids"], start_copy, cancel_copy,
                    selection_changed, duplicate_selected)
                return

            catalog = ImageCatalog()
            image_by_variety = {}
            for row in shown:
                key = (row.get("crop") or "", row.get("variety") or "")
                if key not in image_by_variety:
                    try:
                        image_by_variety[key] = catalog.display_image(*key)
                    except ImageMappingError as exc:
                        image_by_variety[key] = None
                        notify_error(exc)

            svg = plan_logic.build_plan_svg(
                shown, view["year"], date.today().isoformat(),
                width=900, row_height=ROW_HEIGHT, show_weeks=view["show_weeks"])
            ui.label("Fais glisser le planning horizontalement : libellés et barres défilent "
                     "ensemble.").classes("sm:hidden text-xs text-grey-7")
            # Un seul conteneur défilant (libellés + barres). Les images des légumes sont dans une
            # couche superposée dont chaque image est « sticky » : elle reste visible, par-dessus
            # les barres, dès que le défilement latéral a commencé.
            with ui.element("div").classes(
                    "w-full max-w-full overflow-x-auto overscroll-x-contain"
            ).style(
                "-webkit-overflow-scrolling:touch;touch-action:pan-x pan-y"
            ).props(
                "role=region aria-label='Planning annuel, défilement horizontal'"
            ).mark("plan-timeline-scroll"):
                with ui.row().classes("no-wrap items-start gap-3").style(
                        "position:relative;width:max-content;min-width:100%"):
                    with ui.column().classes("w-[160px] sm:w-[288px] shrink-0 gap-0"):
                        ui.element("div").style(f"height:{plan_logic.HEADER_HEIGHT}px")
                        for row in shown:
                            line = ui.row().classes(
                                "items-center px-2 cursor-pointer border-b border-grey-3 "
                                "w-full no-wrap gap-2"
                            ).style(f"height:{ROW_HEIGHT}px")
                            line.on("click", lambda e, pid=row["planting_id"]: open_dialog(pid))
                            with line:
                                color = row.get("crop_color") or plan_logic.DEFAULT_CROP_COLOR
                                ui.element("span").style(
                                    f"width:10px;height:10px;border-radius:50%;background:{color};flex:none")
                                if image_by_variety[(row.get("crop") or "", row.get("variety") or "")]:
                                    ui.element("div").classes("w-8 h-8 shrink-0")   # place de l'image flottante
                                else:
                                    ui.icon("image_not_supported").classes(
                                        "w-8 h-8 shrink-0 text-grey-5")
                                ui.label(f"{row.get('crop') or '—'} — {row.get('variety') or '—'}").classes(
                                    "min-w-0 flex-1 truncate")
                                ui.label(fr_num(row.get("length") or 0, 1) + " m").classes(
                                    "hidden sm:block text-grey-7 text-xs ml-auto")
                    ui.html(svg, sanitize=False)
                    with ui.element("div").style(
                            f"position:absolute;left:0;top:{plan_logic.HEADER_HEIGHT}px;width:100%;"
                            "pointer-events:none;z-index:3"):
                        for row in shown:
                            image = image_by_variety[(row.get("crop") or "", row.get("variety") or "")]
                            slot = ui.element("div").style(
                                f"height:{ROW_HEIGHT}px;display:flex;align-items:center")
                            if image:
                                with slot:
                                    # 8 (marge) + 10 (pastille) + 8 (espace) = 26 px : même place que dans le libellé
                                    with ui.element("div").style(
                                            "position:sticky;left:4px;margin-left:26px;width:32px;"
                                            "height:32px;border-radius:6px;background:rgba(255,255,255,.85)"
                                    ).mark("plan-floating-image"):
                                        ui.image(f"/illustrations_potager/{quote(image)}").classes(
                                            "w-8 h-8 object-contain")

        def set_year(delta: int) -> None:
            view["year"] += delta
            view["copy_mode"] = False
            view["copy_selected_ids"] = []
            save_filters()
            year_label.set_text(str(view["year"]))
            content.refresh()

        def on_search(e) -> None:
            view["search"] = e.value or ""
            view["copy_mode"] = False
            view["copy_selected_ids"] = []
            content.refresh()

        with ui.row().classes("w-full items-center gap-2 no-print"):
            ui.label("Plan de culture").classes("text-2xl font-bold")
            ui.space()
            ui.button(icon="chevron_left", on_click=lambda: set_year(-1)).props("flat round dense")
            year_label = ui.label(str(view["year"])).classes("text-lg w-14 text-center")
            ui.button(icon="chevron_right", on_click=lambda: set_year(1)).props(
                "flat round dense").mark("plan-year-next")
            ui.input(placeholder="Rechercher…", on_change=on_search).props(
                "dense outlined clearable").classes("w-56")
            family_options = {"": "Toutes les familles", **{str(k): v for k, v in family_refs.items()}}
            family_select = ui.select(
                family_options, value=str(view["family"]) if view["family"] is not None else "",
                label="Famille").props("dense outlined").classes("w-44")

            def on_family(e) -> None:
                view["family"] = int(e.value) if e.value not in ("", None) else None
                view["copy_mode"] = False
                view["copy_selected_ids"] = []
                save_filters()
                content.refresh()

            family_select.on_value_change(on_family)
            finished_cb = ui.checkbox("Afficher les séries terminées")

            def on_finished(e) -> None:
                view["finished"] = bool(e.value)
                view["copy_mode"] = False
                view["copy_selected_ids"] = []
                content.refresh()

            finished_cb.on_value_change(on_finished)
            weeks_cb = ui.checkbox("Afficher les semaines", value=view["show_weeks"])

            def on_weeks(e) -> None:
                view["show_weeks"] = bool(e.value)
                save_filters()
                content.refresh()

            weeks_cb.on_value_change(on_weeks)
            weeks_cb.set_visibility(view["tab"] == "calendrier")
            sort_select = ui.select(
                sort_options, value=view["sort"],
                label="Trier par").props("dense outlined").classes("w-44")

            def on_sort(e) -> None:
                view["sort"] = e.value
                save_filters()
                content.refresh()

            sort_select.on_value_change(on_sort)
            ui.button(icon="print", on_click=lambda: ui.run_javascript("window.print()")).props(
                "flat round").tooltip("Imprimer")
            new_btn = ui.button("Nouvelle série", icon="add",
                                on_click=lambda: open_dialog(None)).props("color=primary")
        if not store.writable:
            new_btn.disable()

        def on_columns(e) -> None:
            if not e.value:                       # jamais un tableau sans colonne
                columns_select.set_value(view["columns"])
                return
            selected = set(e.value)
            ordered = [key for key in view["columns"] if key in selected]
            ordered.extend(key for key in plan_sheet.LABELS
                           if key in selected and key not in ordered)
            view["columns"] = plan_sheet.sanitize_columns(ordered)
            sync_order_control()
            app.storage.user["plan_sheet_columns"] = view["columns"]
            app.storage.user["plan_sheet_columns_version"] = plan_sheet.COLUMNS_VERSION
            content.refresh()

        def sync_order_control() -> None:
            order_select.options = {
                key: plan_sheet.LABELS[key] for key in view["columns"]}
            if view["order_column"] not in view["columns"]:
                view["order_column"] = view["columns"][0]
            order_select.value = view["order_column"]
            order_select.update()

        def move_column(delta: int) -> None:
            key = view["order_column"]
            if key not in view["columns"]:
                return
            index = view["columns"].index(key)
            target = index + delta
            if not 0 <= target < len(view["columns"]):
                return
            columns = view["columns"]
            columns[index], columns[target] = columns[target], columns[index]
            app.storage.user["plan_sheet_columns"] = columns
            app.storage.user["plan_sheet_columns_version"] = plan_sheet.COLUMNS_VERSION
            columns_select.set_value(columns)
            sync_order_control()
            content.refresh()

        def toggle_column_settings() -> None:
            view["column_settings_open"] = not view["column_settings_open"]
            visible = view["tab"] == "tableur" and view["column_settings_open"]
            columns_select.set_visibility(visible)
            order_controls.set_visibility(visible)

        def on_order_column(e) -> None:
            view["order_column"] = e.value

        with ui.row().classes("w-full items-center gap-2 no-print"):
            ui.space()
            settings_button = ui.button(
                icon="settings", on_click=toggle_column_settings
            ).props("flat round dense").tooltip(
                "Afficher ou masquer les réglages des colonnes"
            ).mark("plan-sheet-column-settings-toggle")
            settings_button.set_visibility(view["tab"] == "tableur")
            columns_select = ui.select(
                plan_sheet.LABELS, value=view["columns"], multiple=True, label="Colonnes",
                on_change=on_columns).props("dense outlined use-chips").classes("w-96 max-w-full")
            columns_select.set_visibility(False)
            with ui.row().classes("items-center gap-1") as order_controls:
                order_select = ui.select(
                    {key: plan_sheet.LABELS[key] for key in view["columns"]},
                    value=view["order_column"], label="Ordre").props(
                    "dense outlined").classes("w-48")
                order_select.on_value_change(on_order_column)
                ui.button(icon="arrow_upward",
                          on_click=lambda: move_column(-1)).props("flat round dense").tooltip(
                    "Déplacer vers le début")
                ui.button(icon="arrow_downward",
                          on_click=lambda: move_column(1)).props("flat round dense").tooltip(
                    "Déplacer vers la fin")
            order_controls.set_visibility(False)
        content()

        def open_dialog(planting_id: int | None) -> None:
            open_series_dialog(store, planting_id, content.refresh)
