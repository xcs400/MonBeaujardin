"""Familles, espèces, variétés : tableur (base + JSON) et éditeur."""
from __future__ import annotations

import json
import shutil
from pathlib import Path
from tempfile import NamedTemporaryFile

from nicegui import app, ui

from monbeaujardin.core import appstate
from monbeaujardin.logic import plants_reference
from monbeaujardin.views.ui_kit import notify_error

RANGES = (("semis_direct_g_m2", "Semis direct g/m²"), ("semis_precision_graines_m2", "Précision graines/m²"),
          ("pepiniere_g_m2", "Pépinière g/m²"), ("plants_m2", "Plants/m²"))
TEXTS = (("nom_catalogue", "Nom catalogue"), ("variante", "Variante"), ("pmg_g", "PMG (g)"),
         ("plants_par_g", "Plants par g"), ("distances_cm", "Distances (cm)"), ("remarques", "Remarques"))


# ---- JSON ---------------------------------------------------------------
def read_json() -> dict:
    path = Path(plants_reference.PATH)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def write_json(data: dict) -> None:
    """Écriture atomique, avec copie .bak de la version précédente."""
    path = Path(plants_reference.PATH)
    if path.exists():
        shutil.copy2(path, path.with_suffix(".json.bak"))
    with NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False, suffix=".tmp") as tmp:
        json.dump(data, tmp, ensure_ascii=False, indent=2)
    Path(tmp.name).replace(path)


def rename_crop(old: str, new: str) -> None:
    """Le JSON est indexé par nom d'espèce : il suit les renommages faits dans la base."""
    data = read_json()
    changed = False
    for block in ("cultures", "semis", "germination"):
        values = data.get(block, {})
        if old in values and new not in values:
            values[new] = values.pop(old)
            changed = True
    if changed:
        write_json(data)


def number(text):
    text = str(text or "").strip().replace(",", ".")
    return float(text) if text else None


# ---- vue ----------------------------------------------------------------
def panel(only_used, calendar_tab, images_tab, ref_panel, species_filter: str = "") -> None:
    root = ui.column().classes("w-full gap-3")
    state = {"row": None}
    pending = {"espece": species_filter}       # filtre initial : appliqué une seule fois, au premier affichage

    class Actions(ref_panel):
        """Formulaires, fusion et suppression de RefPanel, sans la liste."""
        def __init__(self, name: str, parent_id=None):
            self.name, self.ref = name, ref_panel.__init__.__globals__["REFS"][name]
            self.parent_id, self.selected, self.child, self.on_select = parent_id, None, None, None

        def render(self) -> None:               # appelé après enregistrement ou suppression
            build()

    def all_rows() -> list[dict]:
        store = appstate.STORE
        used = store.used_refs() if only_used.value else None
        data = read_json()
        refs = ref_panel.__init__.__globals__["REFS"]

        def items(name, parent=None):
            pk = refs[name].pk
            return [(i[pk], i) for i in store.ref_list(name, parent) if used is None or i[pk] in used[name]]

        rows = []
        for fid, family in items("family"):
            for cid, crop in items("crop", fid) or [(None, None)]:
                varieties = items("variety", cid) if cid is not None else []
                name = crop["crop"] if crop else ""
                semis = data.get("semis", {}).get(name, {}).get("donnees", [])
                for vid, variety in varieties or [(None, None)]:
                    first = semis[0] if semis else {}
                    plants = first.get("plants_m2") or {}
                    rows.append({
                        "key": f"{fid}-{cid}-{vid}", "fid": fid, "cid": cid, "vid": vid,
                        "family": family["family"], "crop": name,
                        "variety": variety["variety"] if variety else "",
                        "default": "★" if variety and variety["is_default"] else "",
                        "interval": family["interval"] or "",
                        "calendar": len(data.get("cultures", {}).get(name, [])) or "",
                        "semis": len(semis) or "", "distances": first.get("distances_cm", ""),
                        "pmg_g": first.get("pmg_g", ""),
                        "plants": " – ".join(f"{v:g}" for v in plants.values() if v is not None)})
        return rows

    def build() -> None:
        store = appstate.STORE
        old_names = state.get("names", {})
        state["names"] = dict(store.ref_options("crop"))
        for cid, old in old_names.items():
            new = state["names"].get(cid)
            if new and new != old:
                try:
                    rename_crop(old, new)
                except (OSError, ValueError) as exc:
                    notify_error(exc)
        root.clear()
        with root:
            rows = all_rows()
            columns = [{"headerName": label, "field": key, "width": width} for key, label, width in (
                ("family", "Famille", 160), ("crop", "Espèce", 160), ("variety", "Variété", 200),
                ("interval", "Rotation (ans)", 110),
                ("distances", "Distances (cm)", 160), ("plants", "Plants/m²", 120),
                ("pmg_g", "PMG(g)", 120))]
            options = {"columnDefs": columns, "rowData": rows,
                       "defaultColDef": {"sortable": True, "filter": True, "floatingFilter": True,
                                         "resizable": True}}
            espece = pending.pop("espece", "")
            if espece:
                options["initialState"] = {"filter": {"filterModel": {"crop": {
                    "filterType": "text", "type": "contains", "filter": espece}}}}
            # Mobile : la grille garde la largeur de ses colonnes ; le conteneur se fait glisser au doigt
            total_width = sum(c["width"] for c in columns)
            with ui.element("div").classes("w-full overflow-x-auto overscroll-x-contain"):
                grid = ui.aggrid(options).classes("w-full").style(
                    f"height: 45vh; min-width: {total_width}px")
            editor = ui.column().classes("w-full gap-2")

            def show(row) -> None:
                state["row"] = row
                editor.clear()
                with editor:
                    draw_editor(row)

            grid.on("cellClicked", lambda e: show(e.args["data"]))
            previous = state["row"] or {}
            show(next((r for r in rows if r["key"] == previous.get("key")), None))

    def draw_editor(row) -> None:
        store = appstate.STORE
        levels = (("family", "Famille", "fid", None), ("crop", "Espèce", "cid", "fid"),
                  ("variety", "Variété", "vid", "cid"))
        # Boutons compacts (icônes seules, titre au-dessus) : les trois groupes tiennent sur une ligne en mobile
        with ui.row().classes("w-full items-end gap-2 no-wrap overflow-x-auto"):
            for name, label, key, parent in levels:
                parent_id = row[parent] if row and parent else None
                actions = Actions(name, parent_id)
                item = None
                if row and row[key] is not None:
                    item = next((i for i in store.ref_list(name, parent_id)
                                 if i[actions.ref.pk] == row[key]), None)
                with ui.column().classes("gap-0 shrink-0"):
                    ui.label(label).classes("text-xs font-medium text-grey-8")
                    with ui.button_group().props("outline"):
                        add = ui.button(icon="add", on_click=lambda a=actions: a.open_form(None)).props(
                            "dense size=sm").tooltip(f"Ajouter une {label.lower()}").mark(f"ref-add-{name}")
                        edit = ui.button(icon="edit", on_click=lambda a=actions, i=item: a.open_form(i)).props(
                            "dense size=sm").tooltip("Modifier").mark(f"ref-edit-{name}")
                        delete = ui.button(icon="delete", on_click=lambda a=actions, i=item: a.ask_delete(i)).props(
                            "dense size=sm").tooltip("Supprimer").mark(f"ref-delete-{name}")
                        merge = (ui.button(icon="merge", on_click=lambda a=actions, i=item: a.ask_merge(i))
                                 .props("dense size=sm").tooltip("Fusionner").mark("ref-merge-variety")) if name == "variety" else None
                if not store.writable or (parent and parent_id is None):
                    add.disable()
                for button in (edit, delete, merge):
                    if button and (item is None or not store.writable):
                        button.disable()
        if not row or row["cid"] is None:
            ui.label("Clique sur une ligne du tableau pour modifier ses données.").classes("text-grey-7")
            return
        ui.label(f"{row['crop']} {('· ' + row['variety']) if row['variety'] else ''}").classes("text-lg font-medium")
        with ui.tabs().props("align=left") as tabs:
            t_cal, t_semis, t_germ, t_img = (ui.tab("Calendrier"), ui.tab("Semis"),
                                            ui.tab("Germination"), ui.tab("Image"))
        with ui.tab_panels(tabs, value=t_cal).classes("w-full bg-transparent"):
            with ui.tab_panel(t_cal):
                select = calendar_tab()
                if select:
                    select(row["cid"])
            with ui.tab_panel(t_semis):
                semis_editor(row["crop"])
            with ui.tab_panel(t_germ):
                germination_editor(row["crop"])
            with ui.tab_panel(t_img):
                select = images_tab()
                if select:
                    select(row["cid"])

    def semis_editor(crop: str) -> None:
        lines = [dict(x) for x in read_json().get("semis", {}).get(crop, {}).get("donnees", [])]
        box = ui.column().classes("w-full gap-2")
        forms: list[dict] = []

        def collect() -> list[dict]:
            result = []
            for original, form in zip(lines, forms):
                line = dict(original)
                for key, _ in TEXTS:
                    value = str(form[key].value or "").strip()
                    line[key] = value
                for key, _ in RANGES:
                    low, high = (number(w.value) for w in form[key])
                    line[key] = None if low is None and high is None else {"min": low, "max": high}
                result.append({k: v for k, v in line.items() if v not in (None, "")})
            return result

        def draw() -> None:
            box.clear()
            forms.clear()
            with box:
                for index, line in enumerate(lines):
                    form: dict = {}
                    forms.append(form)
                    with ui.card().props("flat bordered").classes("w-full p-2"):
                        with ui.row().classes("w-full gap-2"):
                            for key, label in TEXTS:
                                form[key] = ui.input(label, value=str(line.get(key, ""))).props("outlined dense")
                            for key, label in RANGES:
                                current = line.get(key) or {}
                                form[key] = [ui.input(f"{label} {end}", value="" if current.get(end) is None
                                                      else f"{current[end]:g}").props("outlined dense").classes("w-44")
                                             for end in ("min", "max")]
                            ui.button(icon="delete", on_click=lambda i=index: change(i)).props(
                                "flat round color=negative")

        def change(index=None) -> None:
            try:
                lines[:] = collect()
            except ValueError:
                ui.notify("Valeur numérique invalide.", type="warning")
                return
            if index is None:
                lines.append({})
            else:
                del lines[index]
            draw()

        def save() -> None:
            try:
                values = collect()
                data = read_json()
                block = data.setdefault("semis", {})
                if values:
                    block.setdefault(crop, {"correspondance": "directe"})["donnees"] = values
                else:
                    block.pop(crop, None)
                write_json(data)
            except (OSError, ValueError) as exc:
                notify_error(exc)
                return
            ui.notify("Données de semis enregistrées.", type="positive")
            build()

        draw()
        with ui.row():
            add = ui.button("Ajouter une fiche", icon="add", on_click=lambda: change()).props("flat")
            ok = ui.button("Enregistrer les semis", icon="save", on_click=save)
            if not appstate.STORE.writable:
                add.disable()
                ok.disable()

    def germination_editor(crop: str) -> None:
        """Fiches de germination d'une espèce (bloc « germination » de plants_de_reference.json) :
        germination minimale, températures (min/opt/max), jours, longévité, graines par g et par once."""
        data = read_json()
        block = data.get("germination", {}).get(crop, {})
        lines = [dict(x) for x in block.get("donnees", [])]
        source = data.get("source_germination", {})
        sans_donnees = source.get("cultures_sans_donnees") or []
        box = ui.column().classes("w-full gap-2")
        forms: list[dict] = []

        def collect() -> list[dict]:
            result = []
            for form in forms:
                line: dict = {}
                for key in ("variante", "nom_source"):
                    line[key] = str(form[key].value or "").strip()
                for key in ("germination_minimale_pct", "longevite_graines_annees"):
                    line[key] = form[key].value
                temps = {end: form[end].value for end in ("minimum", "optimum", "maximum")}
                line["temperature_germination_c"] = temps if any(v is not None for v in temps.values()) else None
                for key in ("jours_germination", "graines_par_g", "graines_par_once"):
                    low, high = (number(w.value) for w in form[key])
                    line[key] = None if low is None and high is None else {"min": low, "max": high}
                result.append({k: v for k, v in line.items() if v not in (None, "")})
            return result

        def draw() -> None:
            box.clear()
            forms.clear()
            with box:
                if not lines:
                    ui.label("La source ne donne pas de données de germination pour cette espèce."
                             if crop in sans_donnees
                             else "Pas de fiche de germination pour cette espèce.").classes("text-grey-7 text-sm")
                for index, line in enumerate(lines):
                    form: dict = {}
                    forms.append(form)
                    with ui.card().props("flat bordered").classes("w-full p-2 gap-1"):
                        with ui.row().classes("w-full items-end gap-2"):
                            for key, label in (("variante", "Variante"), ("nom_source", "Nom dans la source")):
                                form[key] = ui.input(label, value=str(line.get(key) or "")).props("outlined dense")
                            for key, label in (("germination_minimale_pct", "Germination min. (%)"),
                                               ("longevite_graines_annees", "Longévité graines (années)")):
                                form[key] = ui.number(label, value=line.get(key), min=0).props("outlined dense")
                            ui.space()
                            ui.button(icon="delete", on_click=lambda i=index: change(i)).props(
                                "flat round color=negative")
                        with ui.row().classes("w-full items-end gap-4"):
                            with ui.column().classes("gap-0"):
                                ui.label("Température de germination (°C)").classes("text-xs text-grey-7")
                                with ui.row().classes("gap-1"):
                                    temps = line.get("temperature_germination_c") or {}
                                    for end, caption in (("minimum", "min"), ("optimum", "opt."),
                                                         ("maximum", "max")):
                                        form[end] = ui.number(caption, value=temps.get(end)).props("outlined dense")
                            for key, label in (("jours_germination", "Jours de germination"),
                                               ("graines_par_g", "Graines par g"),
                                               ("graines_par_once", "Graines par once")):
                                current = line.get(key) or {}
                                with ui.column().classes("gap-0"):
                                    ui.label(label).classes("text-xs text-grey-7")
                                    with ui.row().classes("gap-1"):
                                        form[key] = [ui.input(end, value="" if current.get(end) is None
                                                              else f"{current[end]:g}").props("outlined dense").classes("w-24")
                                                     for end in ("min", "max")]
                for note in block.get("notes") or []:
                    ui.label(f"• {note}").classes("text-xs text-grey-7")

        def change(index=None) -> None:
            try:
                lines[:] = collect()
            except ValueError:
                ui.notify("Valeur numérique invalide.", type="warning")
                return
            if index is None:
                lines.append({})
            else:
                del lines[index]
            draw()

        def save() -> None:
            try:
                values = collect()
                data = read_json()
                germ = data.setdefault("germination", {})
                if values:
                    germ.setdefault(crop, {"correspondance": "directe"})["donnees"] = values
                else:
                    germ.pop(crop, None)
                write_json(data)
            except (OSError, ValueError) as exc:
                notify_error(exc)
                return
            ui.notify("Données de germination enregistrées.", type="positive")
            build()

        if source.get("source"):
            ui.label(f"Source : {source['source']}").classes("text-xs text-grey-7")
        draw()
        with ui.row():
            add = ui.button("Ajouter une fiche", icon="add", on_click=lambda: change()).props("flat")
            ok = ui.button("Enregistrer la germination", icon="save", on_click=save)
            if not appstate.STORE.writable:
                add.disable()
                ok.disable()

    def toggle(event) -> None:
        app.storage.user["refs_only_used"] = bool(event.value)
        build()

    only_used.on_value_change(toggle)
    build()
