"""Module Plan de culture : calendrier des séries et formulaire d'édition."""
from __future__ import annotations

from collections.abc import Callable
from datetime import date, timedelta
from urllib.parse import quote

from nicegui import app, ui

from monbeaujardin.core import appstate
from monbeaujardin.logic import parcel_logic
from monbeaujardin.logic import plan_logic
from monbeaujardin.logic import plan_sheet
from monbeaujardin.core.store import DBGardenError, name_key
from monbeaujardin.logic import dates as datefmt
from monbeaujardin.logic import marche, plants_reference, rnm
from monbeaujardin.views import views_achat
from monbeaujardin.views.ui_kit import (DateInput, confirm, fmt_date, fr_num, notes_panel, notify_error, page_frame,
                    require_db)
from monbeaujardin.logic.variety_images import ImageCatalog, ImageMappingError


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

# Glisser une barre de série sur le calendrier : feedback date/semaine + émission d'événement.
_PLAN_SERIES_DRAG_JS = r"""
(() => {
  if (window.__planSeriesDragBound) return;
  window.__planSeriesDragBound = true;

  const tip = document.createElement('div');
  tip.id = 'plan-series-drag-tip';
  tip.style.cssText = [
    'position:fixed', 'z-index:10000', 'pointer-events:none', 'display:none',
    'background:#1b5e20', 'color:#fff', 'padding:6px 10px', 'border-radius:8px',
    'font:600 13px/1.3 system-ui,sans-serif', 'box-shadow:0 4px 14px rgba(0,0,0,.25)',
    'white-space:nowrap'
  ].join(';');
  document.body.appendChild(tip);

  function daysInYear(y) {
    return ((y % 4 === 0 && y % 100 !== 0) || y % 400 === 0) ? 366 : 365;
  }

  function addDaysISO(iso, days) {
    const d = new Date(iso + 'T12:00:00');
    d.setDate(d.getDate() + days);
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, '0');
    const day = String(d.getDate()).padStart(2, '0');
    return `${y}-${m}-${day}`;
  }

  function isoWeek(iso) {
    const d = new Date(iso + 'T12:00:00');
    // ISO week: Thursday of current week
    d.setHours(0, 0, 0, 0);
    d.setDate(d.getDate() + 3 - ((d.getDay() + 6) % 7));
    const week1 = new Date(d.getFullYear(), 0, 4);
    return 1 + Math.round(((d - week1) / 86400000 - 3 + ((week1.getDay() + 6) % 7)) / 7);
  }

  function formatFR(iso) {
    const [y, m, d] = iso.split('-');
    return `${d}/${m}/${y}`;
  }

  let state = null;

  function onPointerDown(e) {
    // Tactile / stylet : pas de glissement (le défilement latéral décalerait les séries).
    if (e.pointerType && e.pointerType !== 'mouse') return;
    const g = e.target.closest && e.target.closest('g.plan-series-bar');
    if (!g || e.button !== 0) return;
    const pid = g.getAttribute('data-planting-id');
    const plantingDate = g.getAttribute('data-planting-date');
    const year = parseInt(g.getAttribute('data-year') || '0', 10);
    const chartWidth = parseFloat(g.getAttribute('data-chart-width') || '900');
    if (!pid || !plantingDate || !year || !chartWidth) return;

    state = {
      g, pid, plantingDate, year, chartWidth,
      startX: e.clientX,
      lastDays: 0,
      pointerId: e.pointerId,
      moved: false,
    };
    try { g.setPointerCapture(e.pointerId); } catch (_) {}
    g.style.cursor = 'grabbing';
    e.preventDefault();
  }

  function onPointerMove(e) {
    if (!state) return;
    const dx = e.clientX - state.startX;
    if (!state.moved && Math.abs(dx) < 3) return;
    state.moved = true;
    const daysYear = daysInYear(state.year);
    const days = Math.round((dx / state.chartWidth) * daysYear);
    state.lastDays = days;
    state.g.setAttribute('transform', `translate(${dx}, 0)`);
    const target = addDaysISO(state.plantingDate, days);
    const week = isoWeek(target);
    tip.textContent = `${formatFR(target)}  ·  S${week}` + (days ? `  (${days > 0 ? '+' : ''}${days} j)` : '');
    tip.style.display = 'block';
    tip.style.left = Math.min(window.innerWidth - 160, Math.max(8, e.clientX + 14)) + 'px';
    tip.style.top = Math.max(8, e.clientY - 36) + 'px';
  }

  function onPointerUp(e) {
    if (!state) return;
    const { g, pid, lastDays, moved, pointerId } = state;
    try { g.releasePointerCapture(pointerId); } catch (_) {}
    g.style.cursor = 'grab';
    g.removeAttribute('transform');
    tip.style.display = 'none';
    state = null;
    if (moved && lastDays !== 0) {
      emitEvent('plan_series_shift', { planting_id: parseInt(pid, 10), days: lastDays });
    }
  }

  document.addEventListener('pointerdown', onPointerDown, true);
  document.addEventListener('pointermove', onPointerMove, true);
  function onPointerCancel(e) {
    if (!state) return;
    const { g, pointerId } = state;
    try { g.releasePointerCapture(pointerId); } catch (_) {}
    g.style.cursor = 'grab';
    g.removeAttribute('transform');
    tip.style.display = 'none';
    state = null;  // geste annulé : aucun décalage n'est envoyé
  }

  document.addEventListener('pointerup', onPointerUp, true);
  document.addEventListener('pointercancel', onPointerCancel, true);
})();
"""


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
                 on_copy: Callable[[], object], delete_mode: bool,
                 on_start_delete: Callable[[], object],
                 on_delete: Callable[[], object]) -> None:
    """Onglet « Tableur » : les séries filtrées en tableau triable, exportable, éditable au clic."""
    rows = plan_sheet.sheet_rows(shown)
    with ui.row().classes("items-center gap-2 no-print"):
        ui.button("Excel (.xlsx)", icon="download", on_click=lambda: ui.download(
            plan_sheet.to_xlsx(rows, keys), f"plan_de_culture_{year}.xlsx", XLSX)
        ).props("flat no-caps dense")
        ui.button("CSV", icon="download", on_click=lambda: ui.download(
            plan_sheet.to_csv(rows, keys), f"plan_de_culture_{year}.csv", "text/csv")
        ).props("flat no-caps dense")
        if delete_mode:
            ui.button("Supprimer la sélection", icon="delete",
                      on_click=on_delete).props("color=negative no-caps dense")
            ui.button("Annuler", on_click=on_cancel_copy).props("flat dense")
            ui.label("Sélectionne les séries à supprimer.").classes("text-xs text-grey-7")
        elif copy_mode:
            ui.button(f"Valider la copie vers {year + 1}", icon="content_copy",
                      on_click=on_copy).props("color=primary dense")
            ui.button("Annuler", on_click=on_cancel_copy).props("flat dense")
            ui.label("Sélectionne les séries à copier.").classes("text-xs text-grey-7")
        else:
            ui.button("Dupliquer vers année n+1", icon="content_copy",
                      on_click=on_start_copy).props("flat no-caps dense")
            ui.button("Supprimer par lot", icon="delete",
                      on_click=on_start_delete).props("flat no-caps dense color=negative")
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


def show_calendar(crop: str, on_use: Callable[[dict, str], object] | None = None,
                  variety: str = "") -> None:
    """Fenêtre d'aide : fiche de la culture — calendrier de référence, données de semis et de germination,
    prix de référence du marché.

    Avec ``on_use``, chaque ligne du calendrier a un bouton « Utiliser » : la fenêtre se ferme et
    ``on_use(ligne, libellé)`` est appelé pour appliquer cette ligne à la série en cours de saisie."""
    from monbeaujardin.logic import plants_reference
    with ui.dialog() as dialog, ui.card().classes("w-[min(1100px,96vw)] max-w-none gap-2"):
        # --- En-tête de fiche : illustration + culture · variété ----------------
        image = None
        try:
            found = ImageCatalog().display_image(crop, variety)
            image = f"/illustrations_potager/{quote(found)}" if found else None
        except ImageMappingError:
            image = None
        with ui.row().classes("w-full items-center gap-3 no-wrap"):
            if image:
                ui.image(image).classes("w-16 h-16 object-contain shrink-0")
            with ui.column().classes("gap-0"):
                ui.label(f"Calendrier de référence — {crop}").classes("text-lg font-bold")
                if variety:
                    ui.label(f"Variété : {variety}").classes("text-sm text-grey-7")
            ui.space()

            def edit_reference(crop=crop) -> None:
                """Ouvre Paramètres → Familles, espèces, variétés (filtré sur l'espèce) dans un nouvel onglet."""
                app.storage.user["settings_tab"] = "Familles, espèces, variétés"
                app.storage.user["refs_filter_espece"] = crop
                ui.run_javascript('window.open("/parametres", "_blank")')

            ui.button("modifier les données de réference dans nouvel onglet",
                      icon="open_in_new", on_click=edit_reference).props(
                "flat no-caps dense color=primary").classes("text-caption").tooltip(
                "Ouvre Paramètres → Familles, espèces, variétés, tableau filtré sur cette espèce"
            ).mark("calendar-edit-reference")
        ui.separator().props("flat")
        groups = plants_reference.decode(crop)
        if not groups:
            ui.label("Aucun calendrier de référence pour cette culture.").classes("text-grey-7")
        for index, group in enumerate(groups):
            if len(groups) > 1:
                ui.label(group["name"]).classes("font-bold mt-2")
            columns = [{"name": n, "label": l, "field": n, "align": "left"} for n, l in (
                ("step", "Étape"), ("window", "Période de l'étape"), ("harvest", "Récolte"),
                ("bar", "Calendrier"), ("note", ""))]
            if on_use:
                columns.append({"name": "use", "label": "", "field": "key", "align": "right"})
            table = ui.table(
                columns=columns,
                rows=[{"key": str(i), "step": f"{'🏠 ' if line['under_cover'] else ''}{line['step']}",
                       "window": f"{line['window']}\n{line['window_extra']}",
                       "harvest": f"{line['harvest']}\n{line['harvest_extra']}",
                       "bar": line["bar"],
                       "note": "récolte tardive possible" if line["starred"] else ""}
                      for i, line in enumerate(group["lines"])],
                row_key="key",
            ).props("dense flat bordered hide-pagination :rows-per-page-options=[0]").classes(
                "w-full pre-line-cells").mark(f"calendar-table-{index}")
            table.add_slot("body-cell-bar", '<q-td :props="props"><div v-html="props.row.bar"></div></q-td>')
            if on_use:
                table.add_slot("body-cell-use", """
                    <q-td :props="props">
                      <q-btn dense unelevated no-caps color="primary" icon="check" label="Utiliser"
                             @click="$parent.$emit('use', props.row.key)">
                        <q-tooltip>Appliquer cette ligne à la série</q-tooltip></q-btn>
                    </q-td>""")

                def use(event, group=group) -> None:
                    line = group["lines"][int(event.args)]
                    dialog.close()
                    on_use(line["row"], f"{group['name']} · {line['step']}")
                table.on("use", use)

        # --- Données de semis (bloc « semis » du JSON) --------------------------
        fiches = plants_reference.semis_data(crop)
        if fiches:
            ui.label("Données de semis").classes("text-lg font-bold mt-2")

            def rng(fiche: dict, key: str) -> str:
                """« 0,8 » ou « 0,2–0,25 » pour une plage {min, max} (vide si absente)."""
                value = fiche.get(key)
                if not isinstance(value, dict):
                    return ""
                low, high = value.get("min"), value.get("max")
                if low is None and high is None:
                    return ""
                if low == high:
                    return f"{low:g}".replace(".", ",")
                return f"{low:g}–{high:g}".replace(".", ",")

            labels = (("catalogue", "Nom catalogue"), ("variante", "Variante"),
                      ("pmg", "PMG (g)"), ("plants_g", "Plants par g"),
                      ("direct", "Semis direct (g/m²)"), ("precision", "Précision (graines/m²)"),
                      ("pepiniere", "Pépinière (g/m²)"), ("plants_m2", "Plants/m²"),
                      ("distances", "Distances (cm)"), ("remarques", "Remarques"))
            semis_rows = [{
                "catalogue": f.get("nom_catalogue", ""), "variante": f.get("variante", ""),
                "pmg": f.get("pmg_g", ""), "plants_g": f.get("plants_par_g", ""),
                "direct": rng(f, "semis_direct_g_m2"), "precision": rng(f, "semis_precision_graines_m2"),
                "pepiniere": rng(f, "pepiniere_g_m2"), "plants_m2": rng(f, "plants_m2"),
                "distances": f.get("distances_cm", ""), "remarques": f.get("remarques", ""),
            } for f in fiches]
            # colonnes toutes vides retirées : fiche compacte
            labels = tuple(pair for pair in labels
                           if any(row[pair[0]] for row in semis_rows))
            columns = [{"name": n, "label": l, "field": n, "align": "left"} for n, l in labels]
            ui.table(columns=columns, rows=semis_rows, row_key="catalogue").props(
                "dense flat bordered hide-pagination :rows-per-page-options=[0]").classes(
                "w-full").mark("calendar-semis-table")

        # --- Données de germination (bloc « germination » du JSON) ----------------
        fiches_germ = plants_reference.germination_data(crop)
        if fiches_germ:
            ui.label("Données de germination").classes("text-lg font-bold mt-2")

            def germ_rng(fiche: dict, key: str) -> str:
                """« 10 » ou « 10–14 » pour une plage {min, max} (vide si absente)."""
                value = fiche.get(key)
                if not isinstance(value, dict):
                    return ""
                low, high = value.get("min"), value.get("max")
                if low is None and high is None:
                    return ""
                if low == high:
                    return f"{low:g}".replace(".", ",")
                return f"{low:g}–{high:g}".replace(".", ",")

            def germ_temp(fiche: dict) -> str:
                """« 10 / 24 / 35 » pour {minimum, optimum, maximum} (vide si absente)."""
                temps = fiche.get("temperature_germination_c")
                if not isinstance(temps, dict):
                    return ""
                parts = []
                for key in ("minimum", "optimum", "maximum"):
                    value = temps.get(key)
                    parts.append(f"{value:g}".replace(".", ",") if value is not None else "—")
                return " / ".join(parts) if any(p != "—" for p in parts) else ""

            germ_labels = (("source_nom", "Nom dans la source"), ("variante", "Variante"),
                           ("germ_min", "Germination min. (%)"), ("temp", "Température (min/opt/max °C)"),
                           ("jours", "Jours de germination"), ("longevite", "Longévité graines (ans)"),
                           ("graines_g", "Graines par g"))
            germ_rows = [{
                "source_nom": f.get("nom_source", ""), "variante": f.get("variante", ""),
                "germ_min": f.get("germination_minimale_pct", ""),
                "temp": germ_temp(f), "jours": germ_rng(f, "jours_germination"),
                "longevite": f.get("longevite_graines_annees", ""),
                "graines_g": germ_rng(f, "graines_par_g"),
            } for f in fiches_germ]
            # colonnes toutes vides retirées : fiche compacte
            germ_labels = tuple(pair for pair in germ_labels
                                if any(row[pair[0]] for row in germ_rows))
            columns = [{"name": n, "label": l, "field": n, "align": "left"} for n, l in germ_labels]
            ui.table(columns=columns, rows=germ_rows, row_key="source_nom").props(
                "dense flat bordered hide-pagination :rows-per-page-options=[0]").classes(
                "w-full").mark("calendar-germination-table")

        # --- Prix de référence (dernière recherche enregistrée dans Paramètres → Prix du marché) -------
        ui.label("Prix de référence").classes("text-lg font-bold mt-2")
        reference = marche.reference_for_crop(crop) if crop else None
        if reference:
            entry = reference["entry"]
            when = f" du {entry.when:%d-%m-%Y}" if entry.when else ""
            ui.label(f"Cotations bio du RNM FranceAgriMer (prix au kg), relevé{when} : médiane des variantes "
                     "vendues au kg pour chaque stade.").classes("text-caption text-grey-7")
            columns = [{"name": n, "label": l, "field": n, "align": a} for n, l, a in (
                ("stade", "Stade", "left"), ("prix", "Prix moyen (€/kg)", "right"),
                ("minmax", "Min – max (€/kg)", "right"), ("n", "Variantes", "right"),
                ("date", "Cotation du", "left"))]
            rows = [{"stade": line["stade"], "prix": fr_num(line["prix"], 2),
                     "minmax": f"{fr_num(line['mini'], 2)} – {fr_num(line['maxi'], 2)}", "n": line["n"],
                     "date": f"{line['date']:%d-%m-%Y}" if line["date"] else ""}
                    for line in reference["lines"]]
            ui.table(columns=columns, rows=rows, row_key="stade").props(
                "dense flat bordered hide-pagination :rows-per-page-options=[0]").classes(
                "w-full").mark("calendar-prices-table")
            with ui.row().classes("items-center gap-3"):
                for code, url in zip(rnm.split_codes(entry.code), entry.urls):
                    ui.link(f"Page RNM {code}" if len(entry.urls) > 1 else "Page RNM", url, new_tab=True
                            ).classes("text-caption")
        else:
            ui.label("Aucun prix de référence enregistré pour cette culture : associer un produit RNM puis "
                     "actualiser les prix dans Paramètres → Prix du marché."
                     ).classes("text-caption text-grey-7").mark("calendar-prices-empty")
        ui.button("Fermer", on_click=dialog.close).props("flat").classes("self-end")
    dialog.open()


def open_series_dialog(store, planting_id: int | None,
                       refresh_page: Callable[[], object],
                       default_location_id: int | None = None) -> None:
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
    loss_value = int(planting["estimated_gh_loss"] or 0) if planting else 0
    crop_options = store.ref_options("crop")
    unit_options = store.ref_options("unit")
    selected_location_ids = {r["location_id"] for r in planting["emplacements"]} if planting else set()
    if default_location_id is not None:
        selected_location_ids.add(default_location_id)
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

    with ui.dialog() as dlg, ui.card().classes(
            "w-[min(1180px,98vw)] max-w-none max-h-[88vh] overflow-y-auto gap-2 p-4"):
        with ui.row().classes("w-full items-center justify-between no-wrap"):
            ui.label("Modifier la série" if editing else "Nouvelle série").classes(
                "text-xl font-bold")
            with ui.row().classes("items-center gap-3"):
                with ui.row().classes("items-center gap-1"):
                    if editing:
                        ui.button("Dupliquer", icon="content_copy",
                                  on_click=lambda: duplicate_it()).props("dense")
                        ui.button("Supprimer", icon="delete",
                                  on_click=lambda: delete_it()).props("flat color=negative dense")
                with ui.row().classes("items-center gap-1 pl-2 border-l border-grey-3"):
                    ui.button("Annuler", on_click=dlg.close).props("flat dense")
                    ui.button("Enregistrer", icon="check",
                              on_click=lambda: save()).props("color=primary dense")

        # --- Culture + type -------------------------------------------------
        section("eco", "Culture")
        with ui.row().classes("w-full gap-3 items-end flex-wrap"):
            crop_select = with_icon(ui.select(crop_options, value=crop_id,
                                    label="Espèce").props("outlined dense").classes("w-44"), "eco")
            with ui.row().classes("items-center gap-1"):
                variety_select = with_icon(ui.select(variety_options, value=variety_id,
                                       label="Variété").props("outlined dense").classes("w-44"), "spa")
                variety_edit = ui.button(icon="edit", on_click=lambda: edit_variety()).props(
                    "flat round dense").tooltip("Renommer la variété sélectionnée")
                variety_add = ui.button(icon="add", on_click=lambda: edit_variety(new=True)).props(
                    "flat round dense color=positive").tooltip("Ajouter une nouvelle variété pour cette espèce")
            type_select = ui.radio(
                {1: "Semis direct", 2: "Mes plants", 3: "Plant acheté"},
                value=planting["planting_type"] if planting else 1
            ).props("dense inline")
        culture_note = ui.label().classes("text-caption text-primary")

        def edit_variety(new: bool = False) -> None:
            """Ouvre une boîte pour créer ou renommer la variété de l'espèce sélectionnée.

            Si ``new`` est vrai, force la création d'une nouvelle variété (champ vide).
            """
            cid = crop_select.value
            if cid in (None, ""):
                ui.notify("Choisis d'abord une espèce.", type="warning")
                return
            if new:
                current_id = None
                current_name = ""
            else:
                current_id = variety_select.value
                current_name = (variety_select.options or {}).get(current_id, "") if current_id is not None else ""
            opts = variety_select.options or {}
            with ui.dialog() as dlg2, ui.card().classes("w-64 p-4 gap-2"):
                ui.label("Nom de la variété").classes("text-subtitle1")
                name_in = ui.input(value=current_name).props("outlined dense").classes("w-full")
                with ui.row().classes("justify-end gap-2"):
                    ui.button("Annuler", on_click=dlg2.close).props("flat")

                    def do_save() -> None:
                        nom = (name_in.value or "").strip()
                        if not nom:
                            ui.notify("Le nom est obligatoire.", type="warning")
                            return
                        # une variété avec ce nom existe-t-elle déjà pour ce crop ?
                        existing_id = store.find_variety(int(cid), nom)
                        # changer seulement la casse ou les accents reste un renommage
                        same_name = current_id is not None and name_key(nom) == name_key(current_name)
                        if existing_id is not None and existing_id != current_id and not same_name:
                            # on sélectionne l'existante plutôt que d'en créer une deuxième
                            variety_select.set_value(existing_id)
                            variety_select.update()
                            ui.notify(f"Variété « {nom} » sélectionnée.", type="positive")
                        elif current_id is not None:
                            # renomme la variété sélectionnée (visible aussi dans Paramètres)
                            store.ref_save("variety", {"variety": nom}, item_id=int(current_id))
                            ui.notify(f"Variété renommée « {nom} ».", type="positive")
                            refresh_varieties()
                            variety_select.set_value(current_id)
                            variety_select.update()
                        else:
                            # crée une nouvelle variété pour cette espèce
                            new_id = store.ref_save("variety", {"variety": nom}, parent_id=int(cid))
                            ui.notify(f"Variété « {nom} » créée.", type="positive")
                            refresh_varieties()
                            variety_select.set_value(new_id)
                            variety_select.update()
                        dlg2.close()

                    ui.button("Enregistrer", icon="save", on_click=do_save).props("color=primary")
            dlg2.open()

        variety_edit.bind_enabled_from(crop_select, "value", backward=lambda v: v not in (None, ""))
        variety_add.bind_enabled_from(crop_select, "value", backward=lambda v: v not in (None, ""))

        # --- Calendrier (saisie en ligne + résultats calculés) --------------
        with ui.row().classes("items-center gap-2 mt-1"):
            ui.icon("event", color="primary")
            ui.label("Calendrier").classes("text-subtitle1 font-medium text-primary")
            ui.button(icon="help_outline", on_click=lambda: show_calendar(
                crop_options.get(crop_select.value, ""), use_reference_line,
                variety=variety_options.get(variety_select.value, ""))).props(
                "flat round dense color=grey-7").tooltip("Calendrier de référence de la culture").mark(
                "series-calendar-help")
            ui.label("(voir données de réference)").classes("text-xs text-grey-7")
        # Chaque champ calculé (vert) est placé sous la saisie qui règle sa date, sur PC.
        # Sur mobile les cellules sont « transparentes » (contents) : saisies puis champs verts, comme avant.
        cell_cls = "contents md:flex md:flex-col md:gap-1"
        in_cls, out_cls = "order-1 md:order-none", "order-2 md:order-none md:w-full"
        with ui.row().classes("w-full gap-3 items-start flex-wrap"):
            with ui.element("div").classes(cell_cls):
                planting_date_in = with_icon(DateInput(
                    "Date de plantation", planting_date_value
                ).classes(f"w-48 {in_cls}"), "event")
                planting_date_in.tooltip("JJ-MM-AAAA, ou une semaine : S41")
                planting_week_out = ui.input("Semaine").props(
                    "outlined dense readonly").classes(f"w-24 bg-green-1 {out_cls}")
            with ui.element("div").classes(cell_cls) as nursery_cell:   # pépinière : mes plants seulement
                dtt_in = with_icon(ui.number("Jours pépinière",
                                    value=planting["dtt"] if planting else 0,
                                    min=0).props("outlined dense").classes(f"w-32 {in_cls}"), "grass")
                sowing_date_out = ui.input("Semis calculé").props(
                    "outlined dense readonly").classes(f"w-44 bg-green-1 {out_cls}")
            nursery_cell.bind_visibility_from(type_select, "value", backward=lambda v: v == 2)
            with ui.element("div").classes(cell_cls) as repot_cell:
                repot_in = with_icon(ui.number(
                    "Repiquage après (j)",
                    value=(planting.get("repot_days") or None) if planting else None,
                    min=0, placeholder="optionnel").props("outlined dense clearable").classes(
                        f"w-44 {in_cls}"), "swap_vert")
                repot_in.tooltip("Étape optionnelle de repiquage, X jours après le semis "
                                 "(doit précéder la plantation).")
                repot_date_out = ui.input("Repiquage calculé").props(
                    "outlined dense readonly").classes(f"w-44 bg-green-1 {out_cls}")
            repot_cell.bind_visibility_from(type_select, "value", backward=lambda v: v == 2)
            with ui.element("div").classes(cell_cls):
                dtm_in = with_icon(ui.number("Jours jusqu'à récolte",
                                   value=planting["dtm"] if planting else 0,
                                   min=0).props("outlined dense").classes(f"w-44 {in_cls}"), "schedule")
                harvest_start_out = ui.input("Début récolte").props(
                    "outlined dense readonly").classes(f"w-44 bg-green-1 {out_cls}")
            with ui.element("div").classes(cell_cls):
                window_in = with_icon(ui.number("Fenêtre récolte (j)",
                                      value=planting["harvest_window"] if planting else 0,
                                      min=0).props("outlined dense").classes(f"w-44 {in_cls}"), "date_range")
                harvest_end_out = ui.input("Fin récolte").props(
                    "outlined dense readonly").classes(f"w-44 bg-green-1 {out_cls}")

        with ui.row().classes("w-full items-center gap-4 mt-1"):
            calendar_chart = ui.html("", sanitize=False).classes("flex-shrink-0").mark("series-calendar-bar")
            perennial_in = ui.checkbox(
                "Plante pérenne", value=bool(planting and planting.get("perennial_end"))
            ).tooltip("Reste en place plusieurs années : la récolte revient aux mêmes dates "
                      "et la planche reste occupée jusqu'à la date de fin.")
            perennial_end_in = DateInput(
                "Date de fin", (planting or {}).get("perennial_end") or ""
            ).classes("w-44")
            perennial_end_in.bind_visibility_from(perennial_in, "value")

        # --- Implantation + Vente côte à côte -------------------------------
        with ui.row().classes("w-full gap-6 items-start flex-wrap"):
            with ui.column().classes("gap-1 min-w-[280px] grow"):
                section("straighten", "Implantation")
                with ui.row().classes("w-full gap-3 items-end flex-wrap"):
                    length_in = with_icon(ui.number("Longueur (m)",
                                          value=planting["length"] if planting else 0,
                                          min=0).props("outlined dense").classes("w-28"), "straighten")
                    rows_in = with_icon(ui.number("Rangs",
                                        value=planting["rows"] if planting else 1,
                                        min=1).props("outlined dense").classes("w-24"), "view_week")
                    spacing_in = with_icon(ui.number("Esp. rang (cm)",
                                           value=planting["spacing_plants"] if planting else 0,
                                           min=0).props("outlined dense").classes("w-28"), "swap_horiz")
                    spacing_rows_in = with_icon(ui.number("Esp. entre rangs (cm)",
                                                value=planting["spacing_rows"] if planting else 0,
                                                min=0).props("outlined dense").classes("w-36"), "swap_vert")
                    seeds_in = with_icon(ui.number("Graines / trou",
                                         value=planting["seeds_per_hole"] if planting else 1,
                                         min=1).props("outlined dense").classes("w-28"), "grain")
                    seeds_in.bind_visibility_from(type_select, "value", backward=lambda v: v != 3)
                plants_preview = ui.label().classes(
                    "whitespace-pre-line p-2 rounded bg-green-1 text-sm w-full")
            with ui.column().classes("gap-1 min-w-[260px] grow"):
                section("sell", "Vente")
                with ui.row().classes("w-full gap-3 items-end flex-wrap"):
                    unit_select = with_icon(ui.select(unit_options,
                                            value=planting["unit_id"] if planting else None,
                                            label="Unité").props("outlined dense").classes("w-36"), "scale")
                    yield_in = with_icon(ui.number("Rendement / m",
                                         value=planting["yield_per_bed_meter"] if planting else 0,
                                         min=0).props("outlined dense").classes("w-28"), "agriculture")
                    price_in = with_icon(ui.number("Prix moyen",
                                         value=planting["average_price"] if planting else 0,
                                         min=0).props("outlined dense").classes("w-28"), "euro")
                ui.label("Prix par unité choisie (€/kg si l'unité est le kg).").classes(
                    "text-caption text-grey-7")
                defaults_note = ui.label().classes("text-caption text-primary")

        # --- Emplacement (alertes / libre uniquement) ----------------------
        section("place", "Emplacement")
        default_values = [r["location_id"] for r in planting["emplacements"]] if planting else []
        if not planting and default_location_id is not None and default_location_id in location_options:
            default_values = [default_location_id]
        with ui.row().classes("w-full items-start gap-4"):
            location_select = with_icon(ui.select(
                location_options,
                value=default_values,
                label="Emplacements",
                multiple=True).props("outlined dense use-chips").classes("min-w-[360px] w-120"), "place")
            with ui.column().classes("gap-1 min-w-0"):
                alert_preview = ui.label().classes(
                    "whitespace-pre-line text-orange-9 text-sm")
                free_preview = ui.label().classes("text-sm text-grey-7")

        # --- Notes ----------------------------------------------------------
        if editing:
            ui.separator()
            notes_panel(lambda: store.get_planting(planting_id)["notes"],
                        lambda text: store.add_planting_note(planting_id, text),
                        lambda nid, text: store.update_planting_note(planting_id, nid, text),
                        lambda nid: store.delete_planting_note(planting_id, nid))

    def on_hide() -> None:
        if touched:
            confirm(
                "Des modifications n'ont pas été enregistrées.\n"
                "Voulez-vous les sauvegarder avant de fermer ?",
                lambda: save(),
                yes_label="Enregistrer",
                danger=False,
            )
        dlg.delete()

    dlg.on("hide", on_hide)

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
                ptype, planting_date_in.iso or "1970-01-01",
                int(dtt_in.value or 0), int(dtm_in.value or 0),
                int(window_in.value or 0))
            def date_with_week(iso: str | None) -> str:
                # date complète + semaine (fmt_date renvoie déjà « S6 » en affichage par semaines)
                return (f"{datefmt.to_display(iso)} · "
                        f"{plan_sheet.week_label(iso)}" if iso else "—")

            planting_week_out.set_value(plan_sheet.week_label(dates["planting"]))
            sowing_date_out.set_value(date_with_week(dates["sowing"]))
            repot_days = int(repot_in.value or 0)
            repot_date_out.set_visibility(ptype == 2 and repot_days > 0 and bool(dates["sowing"]))
            if repot_days > 0 and dates["sowing"]:             # repiquage = semis + X jours
                repot_date_out.set_value(date_with_week(
                    (date.fromisoformat(str(dates["sowing"])[:10])
                     + timedelta(days=repot_days)).isoformat()))
            harvest_start_out.set_value(date_with_week(dates["beg_harvest"]))
            harvest_end_out.set_value(date_with_week(dates["end_harvest"]))
            bars = ([{"label": "Pépinière", "start": dates["sowing"], "end": dates["planting"]}]
                    if ptype == 2 and dates["sowing"] else [])
            bars += [{"label": "Culture", "start": dates["planting"], "end": dates["beg_harvest"]},
                     {"label": "Récolte", "start": dates["beg_harvest"], "end": dates["end_harvest"]}]
            calendar_chart.set_content(plants_reference.dates_bar_svg(bars))        # mêmes colonnes de mois que le calendrier de référence
            quantities = plan_logic.compute_quantities(
                float(length_in.value or 0), int(rows_in.value or 0),
                int(spacing_in.value or 0), loss_value,
                int(seeds_in.value or 1), ptype)
            parts = [f"Plants nécessaires : {quantities['plants_needed']}"]
            if ptype == 2:                                   # pépinière : plants à démarrer
                parts.append(f"À démarrer : {quantities['plants_to_start']}")
            if ptype != 3:                                   # plant acheté : pas de graines
                parts.append(f"Graines : {quantities['seeds_number']}")
            plants_preview.set_text("  ·  ".join(parts))
            with store.read() as con:
                family_row = con.execute(
                    "SELECT family_id FROM crop WHERE crop_id=?",
                    (crop_select.value,)).fetchone()
            family_id = family_row["family_id"] if family_row else None
            alerts = store.alerts_for_planting({
                "location_ids": list(location_select.value or []),
                "planting_date": dates["planting"],
                "end_harvest_date": dates["end_harvest"],
                "perennial_end": (perennial_end_in.iso or None) if perennial_in.value else None,
                "length": length_in.value,
                "family_id": family_id,
            }, planting_id)
            alert_preview.set_text("\n".join(alerts))
            chosen = list(location_select.value or [])
            if len(chosen) == 1:
                location_id = int(chosen[0])
                rows = store.location_tree(
                    int(str(dates["planting"])[:4]) if dates["planting"] else None)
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
        except (DBGardenError, ValueError, TypeError):
            plants_preview.set_text("Renseigne une date et des valeurs valides.")
            planting_week_out.set_value("")
            sowing_date_out.set_value("")
            harvest_start_out.set_value("")
            harvest_end_out.set_value("")
            alert_preview.set_text("")
            free_preview.set_text("")
            calendar_chart.set_content("")

    def use_reference_line(row: dict, label: str) -> None:
        """« Utiliser » une ligne du calendrier de référence : type, date de plantation, délai et fenêtre de récolte
        de la série en cours de saisie (rien n'est enregistré avant « Enregistrer »)."""
        year = None
        if editing:                                   # on modifie une série : on garde son année
            try:
                year = date.fromisoformat(planting_date_in.iso).year
            except ValueError:
                year = None

        def compute() -> dict:
            return plants_reference.plan_from_line(row, current_type=int(type_select.value or 1),
                                            dtt=int(dtt_in.value or 0), year=year)
        try:
            plan = compute()
            if plan["planting_type"] != int(type_select.value or 1):
                type_select.set_value(plan["planting_type"])          # peut préremplir les jours de pépinière…
                plan = compute()                                      # …donc on recalcule avec les valeurs à jour
        except (plants_reference.PlantsReferenceError, ValueError, TypeError) as exc:
            notify_error(exc)
            return
        planting_date_in.set_iso(plan["planting_date"])
        # Variante de la ligne de référence (ex: « rave », « branche ») → variété de la série
        variante = (row.get("variante") or "").strip()
        if variante:
            cid = crop_select.value
            if cid not in (None, ""):
                opts = dict(variety_select.options or {})
                vid = store.find_variety(int(cid), variante)
                if vid is None:
                    # crée la variété (visible aussi dans Paramètres / famille espèces variétés)
                    vid = store.ref_save("variety", {"variety": variante}, parent_id=int(cid))
                    opts = {r["variety_id"]: r["variety"]
                            for r in store.ref_list("variety", int(cid))}
                    variety_select.options = opts
                variety_select.set_value(vid)
                variety_select.update()
        if plan["dtm"] is not None:
            dtm_in.set_value(plan["dtm"])
            window_in.set_value(plan["harvest_window"])
        refresh_preview()
        variety_msg = f" — variété « {variante} »" if variante else ""
        ui.notify(f"Calendrier de référence appliqué ({label}) : {plan['summary']}{variety_msg}"
                  + ("".join(f" — {note}" for note in plan["notes"])), close_button=True,
                  type="warning" if plan["notes"] else "positive")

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
            planting_date_in.set_iso(monday.isoformat())
            refresh_preview()
            return
        try:
            week_year[0] = date.fromisoformat(datefmt.to_iso(value)).year
        except ValueError:
            pass
        refresh_preview()

    known_lengths = ({r["location_id"]: r["length"] for r in planting["emplacements"]}
                     if planting else {})

    def locations_from_form() -> list[dict]:
        """Longueur de la série réservée sur chaque emplacement.

        - un seul emplacement : il prend toujours la longueur de la série (sinon la Vue et le Parcellaire
          gardent l'ancienne longueur quand on la modifie) ;
        - plusieurs emplacements déjà répartis : on garde la répartition, et si la longueur de la série a
          changé l'écart est pris sur la dernière planche (voir ``parcel_logic.resize_placements``) ;
        - un nouvel emplacement prend la longueur de la série.
        """
        order = {lid: i for i, lid in enumerate(known_lengths)}
        chosen = sorted((int(v) for v in (location_select.value or [])), key=lambda v: order.get(v, len(order)))
        total = float(length_in.value or 0)
        if len(chosen) == 1:
            return [{"location_id": chosen[0], "length": total}]
        items = [{"location_id": v,
                  "length": known_lengths[v] if known_lengths.get(v) is not None else total} for v in chosen]
        old_total = float(planting["length"] or 0) if planting else 0.0
        consistent = bool(planting) and all(known_lengths.get(v) is not None for v in chosen) \
            and abs(sum(known_lengths[v] for v in chosen) - old_total) < 1e-6
        if consistent and abs(total - old_total) > 1e-9:
            items = parcel_logic.resize_placements(items, total)
        return items

    def values_from_form() -> dict:
        return {
            "variety_id": variety_select.value,
            "crop_id": crop_select.value,
            "planting_type": type_select.value,
            "in_greenhouse": bool(planting["in_greenhouse"]) if planting else False,   # plus saisi : valeur conservée
            "planting_date": planting_date_in.iso,
            "dtt": dtt_in.value,
            "repot_days": repot_in.value if type_select.value == 2 else 0,
            "dtm": dtm_in.value,
            "harvest_window": window_in.value,
            "length": length_in.value,
            "rows": rows_in.value,
            "spacing_plants": spacing_in.value,
            "spacing_rows": spacing_rows_in.value,
            "estimated_gh_loss": loss_value,
            "seeds_per_hole": seeds_in.value,
            "unit_id": unit_select.value,
            "yield_per_bed_meter": yield_in.value,
            "average_price": price_in.value,
            "locations": locations_from_form(),
            "keyword_ids": list(planting.get("keyword_ids") or []) if editing else [],
            "finished": planting["finished"] if planting else None,
            "perennial_end": (perennial_end_in.iso or None) if perennial_in.value else None,
        }

    def save() -> None:
        try:
            pid = store.save_planting(values_from_form(),
                                      planting_id=planting_id)
        except DBGardenError as e:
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
            except DBGardenError as e:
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
            store.duplicate_planting(planting_id, 0)
        except DBGardenError as e:
            notify_error(e)
            return
        dlg.close()
        ui.notify("Série dupliquée.", type="positive")
        refresh_page()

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
        "type": (type_select, "planting_type", 1),
        "dtt": (dtt_in, "dtt", 0), "dtm": (dtm_in, "dtm", 0), "window": (window_in, "harvest_window", 0),
        "rows": (rows_in, "rows", 1), "spacing": (spacing_in, "spacing_plants", 0),
        "spacing_rows": (spacing_rows_in, "spacing_rows", 0), "seeds": (seeds_in, "seeds_per_hole", 1)}

    def apply_culture() -> None:
        nonlocal loss_value
        if editing:
            return
        found = store.last_culture_defaults(
            variety_select.value, crop_select.value,
            int(type_select.value) if "type" in touched else None)
        applying["on"] = True
        try:
            for key, (element, field, default) in culture_fields.items():
                if key not in touched:
                    element.set_value(found[field] if found else default)
            if "loss" not in touched:
                loss_value = int(found["estimated_gh_loss"] or 0) if found else 0
        finally:
            applying["on"] = False
        refresh_preview()
        culture_note.set_text(plan_logic.culture_defaults_note(found))

    def on_mode_change(name: str):
        def handler() -> None:
            if applying["on"]:
                return
            touched.add(name)
            apply_culture()
        return handler

    for key, (element, _, _) in culture_fields.items():
        if key == "type":
            element.on_value_change(on_mode_change(key))
        else:
            element.on_value_change(mark(key))
    unit_select.on_value_change(mark("unit"))
    yield_in.on_value_change(mark("yield"))
    price_in.on_value_change(mark("price"))
    variety_select.on_value_change(lambda: (apply_defaults(), apply_culture()))
    crop_select.on_value_change(lambda: refresh_varieties())
    planting_date_in.on_value_change(on_planting_date_change)
    for element in (type_select, dtt_in, repot_in, dtm_in, window_in,
                    length_in, rows_in, spacing_in, seeds_in,
                    location_select, crop_select, perennial_in, perennial_end_in):
        element.on_value_change(lambda: refresh_preview())
    refresh_preview()
    apply_defaults()
    apply_culture()
    dlg.open()
def render() -> None:
    store = appstate.STORE
    with page_frame("plan"):
        if not require_db():
            return
        sort_options = ["espèce", "date de plantation", "date de récolte", "parcelle"]
        saved_filters = app.storage.user.get("plan_filters", {})
        if not isinstance(saved_filters, dict):
            saved_filters = {}
        try:
            year = int(saved_filters.get("year", store.default_plan_year()))
            if not 1 <= year <= 9999:
                raise ValueError
        except (TypeError, ValueError):
            year = store.default_plan_year()
        sort = saved_filters.get("sort")
        if sort not in sort_options:
            sort = "espèce"
        tab = saved_filters.get("tab")
        if tab not in ("calendrier", "tableur", "achat"):
            tab = "calendrier"
        saved_show_weeks = saved_filters.get("show_weeks", True)
        show_weeks = saved_show_weeks if isinstance(saved_show_weeks, bool) else True

        if tab == "achat":
            views_achat.render()
            return

        columns = saved_sheet_columns()
        view = {
            "year": year,
            "search": "",
            "sort": sort,
            "tab": tab,
            "show_weeks": show_weeks,
            "column_settings_open": False,
            "columns": columns,
            "order_column": columns[0],
            "copy_mode": False,
            "copy_selected_ids": [],
            "delete_mode": False,
        }
        ui.add_css(SHEET_CSS)
        ui.add_css("""
            .q-tooltip { font-size: 1.05rem !important; }
        """)

        def save_filters() -> None:
            app.storage.user["plan_filters"] = {
                "year": view["year"],
                "sort": view["sort"],
                "tab": view["tab"],
                "show_weeks": view["show_weeks"],
            }

        def start_copy() -> None:
            view["copy_mode"] = True            # mode sélection
            view["delete_mode"] = False
            view["copy_selected_ids"] = []
            content.refresh()

        def start_delete() -> None:
            view["copy_mode"] = True
            view["delete_mode"] = True
            view["copy_selected_ids"] = []
            content.refresh()

        def delete_selected(visible: list[int]) -> None:
            # Jamais une série cochée puis masquée par la recherche.
            selected = sorted(set(view["copy_selected_ids"]) & set(visible))
            if not selected:
                ui.notify("Sélectionne au moins une série à supprimer.", type="warning")
                return

            def do_delete() -> None:
                try:
                    store.delete_plantings(selected)
                except DBGardenError as exc:
                    notify_error(exc)
                    return
                view["copy_mode"] = view["delete_mode"] = False
                view["copy_selected_ids"] = []
                ui.notify(f"{len(selected)} série(s) supprimée(s).", type="positive")
                content.refresh()

            confirm(f"Supprimer {len(selected)} série(s) ?\n{store.harvest_count(selected)} "
                    "récolte(s) liée(s) sera/seront supprimée(s).", do_delete)

        def cancel_copy() -> None:
            view["copy_mode"] = view["delete_mode"] = False
            view["copy_selected_ids"] = []
            content.refresh()

        def selection_changed(ids: list[int]) -> None:
            view["copy_selected_ids"] = sorted(set(ids))

        def on_series_shift(e) -> None:
            """Décale une série après glisser-déposer de sa barre colorée."""
            args = e.args if hasattr(e, "args") else e
            if not isinstance(args, dict):
                return
            try:
                planting_id = int(args.get("planting_id"))
                days = int(args.get("days") or 0)
            except (TypeError, ValueError):
                return
            if days == 0:
                return
            if not store.writable:
                ui.notify(store.status or "Écriture impossible.", type="warning")
                return
            try:
                new_date = store.shift_planting(planting_id, days)
            except DBGardenError as err:
                notify_error(err)
                return
            try:
                d = date.fromisoformat(str(new_date)[:10])
                week = d.isocalendar().week
                label = f"{fmt_date(new_date)} (S{week})"
            except (TypeError, ValueError):
                label = str(new_date)
            sign = f"+{days}" if days > 0 else str(days)
            ui.notify(f"Série décalée de {sign} j → plantation {label}", type="positive")
            content.refresh()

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
                copied = skipped = 0
                try:
                    for planting_id in selected:
                        source = store.get_planting(planting_id)
                        if source is None:
                            raise DBGardenError("Une série sélectionnée n'existe plus.")
                        if source.get("perennial_end"):     # déjà présente les années suivantes
                            skipped += 1
                            continue
                        try:
                            source_date = date.fromisoformat(
                                str(source["planting_date"])[:10])
                        except (TypeError, ValueError) as exc:
                            raise DBGardenError(
                                f"Date de plantation invalide pour la série {planting_id}.") from exc
                        try:
                            target_date = source_date.replace(year=target_year)
                        except ValueError:
                            target_date = date(target_year, source_date.month, 28)
                        shift_days = (target_date - source_date).days
                        store.duplicate_planting(planting_id, shift_days)
                        copied += 1
                except DBGardenError as exc:
                    view["copy_mode"] = view["delete_mode"] = False
                    view["copy_selected_ids"] = []
                    if copied:
                        ui.notify(f"{copied} série(s) copiée(s), puis erreur : {exc}",
                                  type="negative")
                    else:
                        notify_error(exc)
                    content.refresh()
                    return
                view["copy_mode"] = view["delete_mode"] = False
                view["copy_selected_ids"] = []
                ui.notify(f"{copied} série(s) copiée(s) vers {target_year}."
                          + (f" {skipped} pérenne(s) ignorée(s) : déjà présentes." if skipped else ""),
                          type="positive")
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
                if row.get("finished"):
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
            elif view["sort"] == "parcelle":
                shown = plan_logic.group_by_parcel(shown, store.planting_places())
            else:
                shown.sort(key=lambda r: ((r.get("crop") or "").lower(),
                                          r.get("planting_date") or ""))

            series = [r for r in shown if not r.get("separator")]
            ui.label(f"{len(series)} série(s)").classes("text-lg font-medium")
            if not shown:
                ui.label("Aucune série pour cette sélection.").classes("text-grey-7 p-4")
                return

            if view["tab"] == "tableur":
                render_sheet(
                    series, view["columns"], view["year"], lambda pid: open_dialog(pid),
                    view["copy_mode"], view["copy_selected_ids"], start_copy, cancel_copy,
                    selection_changed, duplicate_selected, view["delete_mode"], start_delete,
                    lambda: delete_selected([int(r["planting_id"]) for r in series]))
                return

            catalog = ImageCatalog()
            image_by_variety = {}
            for row in series:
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
                    with ui.column().classes("w-[232px] sm:w-[400px] shrink-0 gap-0"):
                        with ui.row().classes("w-full no-wrap items-end gap-2 px-2 pb-1 "
                                              "text-xs text-grey-7").style(
                                f"height:{plan_logic.HEADER_HEIGHT}px"):
                            ui.label("Culture").classes("flex-1")
                            ui.label("Planche").classes("w-[64px] sm:w-[104px] shrink-0")
                            ui.label("Comment").classes("w-[40px] sm:w-[48px] shrink-0")
                        for row in shown:
                            if row.get("separator"):
                                ui.label(row["separator"]).classes(
                                    "w-full px-2 font-bold truncate").style(
                                    f"height:{ROW_HEIGHT}px;line-height:{ROW_HEIGHT}px;"
                                    "background:#c9ddb8;color:#1b2a12")
                                continue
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
                                beds = row.get("emplacements") or "—"
                                ui.label(beds).classes(
                                    "w-[64px] sm:w-[104px] shrink-0 truncate text-xs text-grey-8"
                                ).tooltip(beds)
                                note_texts = row.get("note_texts") or ""
                                if note_texts:
                                    ui.icon("comment", color="primary").classes(     # bulle : la série a des notes
                                        "w-[40px] sm:w-[48px] shrink-0 text-base").tooltip(
                                        note_texts)
                                else:
                                    ui.element("div").classes("w-[40px] sm:w-[48px] shrink-0")
                    svg_host = ui.html(svg, sanitize=False).classes("plan-svg-host")
                    with ui.element("div").style(
                            f"position:absolute;left:0;top:{plan_logic.HEADER_HEIGHT}px;width:100%;"
                            "pointer-events:none;z-index:3"):
                        for row in shown:
                            image = image_by_variety.get(
                                (row.get("crop") or "", row.get("variety") or ""))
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
            # Interaction : glisser une barre de série pour la décaler (date + semaine en live)
            ui.run_javascript(_PLAN_SERIES_DRAG_JS)

        def set_year(delta: int) -> None:
            view["year"] += delta
            view["copy_mode"] = view["delete_mode"] = False
            view["copy_selected_ids"] = []
            save_filters()
            year_label.set_text(str(view["year"]))
            content.refresh()

        def on_search(e) -> None:
            view["search"] = e.value or ""
            view["copy_mode"] = view["delete_mode"] = False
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

        ui.on("plan_series_shift", on_series_shift)
        content()

        def open_dialog(planting_id: int | None) -> None:
            open_series_dialog(store, planting_id, content.refresh)
