"""Module Paramètres : base de données, réglages d'affichage, listes de référence, sauvegardes."""
from __future__ import annotations

import shutil
from collections.abc import Callable
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import quote

from nicegui import app, run, ui

from monbeaujardin.core import appstate, archive
from monbeaujardin.core import store as store_module
from monbeaujardin.views import views_plan_parcelles
from monbeaujardin.core import auth
from monbeaujardin.core.store import BACKUP_DIR, DATABASE_IMPORT_DIR, REFS, DBGardenError, Store
from monbeaujardin.views import views_analyses
from monbeaujardin.views import views_referentiel
from monbeaujardin.views.ui_kit import confirm, notify_error, page_frame
from monbeaujardin.logic import dates, hortaplan
from monbeaujardin.logic.plan_sheet import PLANTING_TYPES
from monbeaujardin.logic.variety_images import ImageCatalog, ImageMappingError
from monbeaujardin.paths import DATA_DIR, PROJECT_ROOT

APP_ROOT = PROJECT_ROOT
DEFAULT_DATABASE_PATH = DATA_DIR / "dbgarden.db"


class RefPanel:
    """Liste éditable d'un référentiel ; peut piloter un panneau enfant (famille → espèce…)."""

    def __init__(self, name: str, child: "RefPanel | None" = None, parent_hint: str = "",
                 on_select: Callable[[int | None], None] | None = None,
                 keep: Callable[[str], set[int] | None] | None = None):
        self.name, self.child, self.parent_hint = name, child, parent_hint
        self.on_select = on_select
        self.keep = keep            # rend les identifiants à afficher (None : tout afficher)
        self.ref = REFS[name]
        self.parent_id: int | None = None
        self.selected: int | None = None
        self.box = ui.column().classes("w-full gap-1")
        self.render()

    # ---- affichage ------------------------------------------------------
    def describe(self, item: dict) -> str:
        n = self.name
        if n == "family":
            return f"rotation {item['interval']} an(s)" if item["interval"] else "pas de rotation"
        if n == "variety":
            return "★ par défaut" if item["is_default"] else ""
        if n == "unit":
            rate = f" · 1 = {item['conversion_rate']:g} kg" if item["conversion_rate"] else ""
            return item["abbreviation"] + rate
        return ""

    def render(self) -> None:
        store = appstate.STORE
        self.box.clear()
        with self.box:
            with ui.row().classes("w-full items-center"):
                ui.label(self.ref.title).classes("text-lg font-medium")
                ui.space()
                add = ui.button(icon="add", on_click=lambda: self.open_form(None)).props(
                    "round dense color=primary").tooltip("Ajouter")
                if not store.writable or (self.ref.parent and self.parent_id is None):
                    add.disable()
            if self.ref.parent and self.parent_id is None:
                ui.label(self.parent_hint or "Sélectionne un élément à gauche.").classes(
                    "text-grey-7 text-sm")
                return
            items = store.ref_list(self.name, self.parent_id)
            kept = self.keep(self.name) if self.keep else None
            if kept is not None:
                items = [it for it in items if it[self.ref.pk] in kept]
            crop_name = (store.ref_options("crop").get(self.parent_id)
                         if self.name == "variety" and self.parent_id is not None else None)
            image_catalog = ImageCatalog() if crop_name else None
            if not items:
                ui.label("Aucun élément utilisé dans une série." if kept is not None
                         else "Aucun élément.").classes("text-grey-7 text-sm")
            with ui.list().props("dense separator").classes("w-full"):
                for it in items:
                    iid = it[self.ref.pk]
                    row = ui.item(on_click=lambda i=iid: self.select(i)).classes(
                        "rounded" + (" bg-green-1" if iid == self.selected else ""))
                    with row:
                        if self.name == "variety" and crop_name and image_catalog:
                            try:
                                image = image_catalog.display_image(crop_name, it["variety"])
                            except ImageMappingError as exc:
                                notify_error(exc)
                                image = None
                            if image:
                                with ui.item_section().props("avatar"):
                                    ui.image(f"/illustrations_potager/{quote(image)}").classes(
                                        "w-10 h-10 object-contain")
                        if "color" in it and it["color"] not in (None, "#000000"):
                            with ui.item_section().props("avatar"):
                                ui.element("span").style(
                                    f"width:16px;height:16px;border-radius:50%;background:{it['color']}")
                        with ui.item_section():
                            ui.item_label(it[self.ref.fields[0].key])
                            if sub := self.describe(it):
                                ui.item_label(sub).props("caption")
                        with ui.item_section().props("side"):
                            with ui.row().classes("gap-0 no-wrap"):
                                edit = ui.button(icon="edit").props("flat round dense").mark(
                                    f"ref-edit-{self.name}-{iid}")
                                edit.on("click.stop", lambda i=it: self.open_form(i))
                                if self.name == "variety" and len(store.ref_list(
                                        "variety", self.parent_id)) > 1:
                                    ui.button(icon="merge").props("flat round dense").tooltip(
                                        "Fusionner dans une autre variété").mark(
                                        f"ref-merge-{iid}").on(
                                        "click.stop", lambda i=it: self.ask_merge(i))
                                ui.button(icon="delete").props("flat round dense color=negative").on(
                                    "click.stop", lambda i=it: self.ask_delete(i))

    def select(self, item_id: int) -> None:
        self.selected = item_id
        self.render()
        if self.child:
            self.child.set_parent(item_id)
        if self.on_select:
            self.on_select(item_id)

    def reset(self) -> None:
        """Réaffiche la liste après un changement de filtre : la sélection est abandonnée."""
        self.set_parent(self.parent_id)

    def set_parent(self, parent_id: int | None) -> None:
        had_selection = self.selected is not None
        self.parent_id, self.selected = parent_id, None
        self.render()
        if self.child:
            self.child.set_parent(None)
        if had_selection and self.on_select:
            self.on_select(None)            # les panneaux qui dépendent de cette sélection se vident

    # ---- formulaire -----------------------------------------------------
    def open_form(self, item: dict | None) -> None:
        store = appstate.STORE
        widgets: dict = {}
        with ui.dialog() as dlg, ui.card().classes("w-96"):
            ui.label(f"{'Modifier' if item else 'Ajouter'} — {self.ref.title.lower()}").classes(
                "text-lg font-bold")
            if self.name == "variety" and item and self.parent_id is not None:
                crop_name = store.ref_options("crop").get(self.parent_id)
                try:
                    image = (ImageCatalog().display_image(crop_name, item["variety"])
                             if crop_name else None)
                except ImageMappingError as exc:
                    notify_error(exc)
                    image = None
                if image:
                    ui.image(f"/illustrations_potager/{quote(image)}").classes(
                        "w-24 h-24 object-contain self-center")
            for f in self.ref.fields:
                if self.name == "variety" and f.key == "seed_company_id":
                    continue
                v = item.get(f.key) if item else None
                if f.kind == "text":
                    w = ui.input(f.label, value=v or "").props("outlined dense autofocus" if f is
                                                               self.ref.fields[0] else "outlined dense")
                    w.on("keydown.enter", lambda: save())
                elif f.kind == "int":
                    w = ui.number(f.label, value=v if v is not None else 0, min=0, precision=0
                                  ).props("outlined dense")
                elif f.kind == "float":
                    w = ui.number(f.label, value=v, min=0, step=0.001).props("outlined dense")
                elif f.kind == "color":
                    w = ui.color_input(f.label, value=v or "#000000").props("outlined dense")
                elif f.kind == "bool":
                    w = ui.checkbox(f.label, value=bool(v))
                else:  # select
                    w = ui.select(store.ref_options(f.options), label=f.label, value=v,
                                  clearable=not f.required).props("outlined dense")
                    w.classes("w-full")
                widgets[f.key] = w
            with ui.row().classes("w-full justify-end"):
                ui.button("Annuler", on_click=dlg.close).props("flat")
                ui.button("Enregistrer", on_click=lambda: save()).props("color=primary")
        dlg.on("hide", dlg.delete)

        def save() -> None:
            values = {k: w.value for k, w in widgets.items()}
            if self.name == "variety" and item:
                values["seed_company_id"] = item.get("seed_company_id")
            try:
                new_id = store.ref_save(self.name, values,
                                        item[self.ref.pk] if item else None, self.parent_id)
            except DBGardenError as e:
                notify_error(e)
                return
            dlg.close()
            ui.notify("Enregistré.", type="positive")
            if not item:
                self.selected = new_id
            self.render()
            if self.child:
                self.child.set_parent(self.selected)

        dlg.open()

    # ---- fusion ---------------------------------------------------------
    def ask_merge(self, item: dict) -> None:
        store = appstate.STORE
        iid = item["variety_id"]
        companies = store.ref_options("seed_company")
        options = {}
        for r in store.ref_list("variety", self.parent_id):
            if r["variety_id"] != iid:
                company = companies.get(r["seed_company_id"])
                options[r["variety_id"]] = r["variety"] + (f" ({company})" if company else "")
        count = sum(n for _, n, _ in store.ref_usage("variety", iid))
        with ui.dialog() as dlg, ui.card().classes("w-96"):
            ui.label(f"Fusionner « {item['variety']} »").classes("text-lg font-bold")
            ui.label(f"{count} série(s) seront rattachées à la variété choisie, puis "
                     f"« {item['variety']} » sera supprimée.").classes("text-grey-7")
            target = ui.select(options, label="Variété à conserver").props(
                "outlined dense").classes("w-full")

            def merge() -> None:
                if target.value is None:
                    ui.notify("Choisis la variété à conserver.", type="warning")
                    return
                try:
                    moved = store.merge_varieties(iid, target.value)
                except DBGardenError as e:
                    notify_error(e)
                    return
                dlg.close()
                ui.notify(f"Fusion faite : {moved} série(s) déplacée(s).", type="positive")
                if self.selected == iid:
                    self.selected = None
                self.render()

            with ui.row().classes("w-full justify-end"):
                ui.button("Annuler", on_click=dlg.close).props("flat")
                ui.button("Fusionner", on_click=merge).props("color=negative")
        dlg.on("hide", dlg.delete)
        dlg.open()

    # ---- suppression ----------------------------------------------------
    def ask_delete(self, item: dict) -> None:
        store = appstate.STORE
        iid, label = item[self.ref.pk], item[self.ref.fields[0].key]
        usage = store.ref_usage(self.name, iid)
        blocking = [(lab, n) for lab, n, b in usage if b]
        if blocking:
            with ui.dialog() as dlg, ui.card():
                ui.label(f"« {label} » ne peut pas être supprimé").classes("text-lg font-bold")
                for lab, n in blocking:
                    ui.label(f"• {n} {lab} l'utilisent encore")
                ui.label("Supprime ou réaffecte-les d'abord.").classes("text-grey-7")
                ui.button("Compris", on_click=dlg.close)
            dlg.on("hide", dlg.delete)
            dlg.open()
            return
        lines = [f"Supprimer « {label} » ?"] + [f"• {n} {lab}" for lab, n, _ in usage]
        confirm("\n".join(lines), lambda: self.do_delete(iid))

    def do_delete(self, iid: int) -> None:
        try:
            appstate.STORE.ref_delete(self.name, iid)
        except DBGardenError as e:
            notify_error(e)
            return
        ui.notify("Supprimé.", type="positive")
        if self.selected == iid:
            self.selected = None
            if self.child:
                self.child.set_parent(None)
        self.render()


def _hierarchy(names: list[str], hints: list[str],
               keep: Callable[[str], set[int] | None] | None = None) -> list[RefPanel]:
    """Trois colonnes liées : le choix d'un élément alimente la colonne suivante."""
    panels: list[RefPanel] = []
    with ui.row().classes("w-full gap-4 items-start no-wrap"):
        for name, hint in zip(names, hints):
            with ui.card().classes("grow basis-0 min-w-0 p-3"):
                panels.append(RefPanel(name, parent_hint=hint, keep=keep))
    for parent, child in zip(panels, panels[1:]):
        parent.child = child
    return panels


def render() -> None:
    store = appstate.STORE
    with page_frame("parametres"):
        ui.label("Paramètres").classes("text-2xl font-bold")
        tab_values = ("Général", "Familles, espèces, variétés", "Tâches",
                      "Unités", "Plan des parcelles", "Prix du marché", "Sauvegardes", "User")
        selected_tab = app.storage.user.get("settings_tab", "Général")
        if selected_tab not in tab_values:
            selected_tab = "Général"

        market = {"box": None, "built": False}
        plan = {"refresh": None}

        def build_market() -> None:                 # construit à la première ouverture (lecture du cache RNM)
            if not market["built"] and market["box"] is not None:
                market["built"] = True
                with market["box"]:
                    views_analyses.render_market_prices()

        def save_tab(event) -> None:
            app.storage.user["settings_tab"] = event.value
            if event.value == "Prix du marché":
                build_market()
            if event.value == "Plan des parcelles" and plan["refresh"]:
                plan["refresh"]()           # relu à chaque ouverture : positions à jour

        with ui.tabs(value=selected_tab, on_change=save_tab).classes(
                "w-full").props("align=left") as tabs:
            t_gen = ui.tab("Général", icon="tune")
            t_plant = ui.tab("Familles, espèces, variétés", icon="eco")
            t_task = ui.tab("Tâches", icon="task_alt")
            t_unit = ui.tab("Unités", icon="straighten")
            t_plan = ui.tab("Plan des parcelles", icon="map")
            t_market = ui.tab("Prix du marché", icon="storefront")
            t_bak = ui.tab("Sauvegardes", icon="backup")
            t_user = ui.tab("User", icon="person")
        tab_objects = {
            "Général": t_gen,
            "Familles, espèces, variétés": t_plant,
            "Tâches": t_task,
            "Unités": t_unit,
            "Plan des parcelles": t_plan,
            "Prix du marché": t_market,
            "Sauvegardes": t_bak,
            "User": t_user,
        }
        with ui.tab_panels(tabs, value=tab_objects[selected_tab]).classes("w-full bg-transparent"):
            with ui.tab_panel(t_gen):
                general_tab()
            with ui.tab_panel(t_plant):
                if store.available:
                    only_used = ui.checkbox(
                        "Seulement les familles, espèces et variétés utilisées dans mes séries",
                        value=bool(app.storage.user.get("refs_only_used", False))).mark("refs-only-used")

                    def keep(name: str) -> set[int] | None:       # relu à chaque affichage : séries à jour
                        return store.used_refs()[name] if only_used.value else None

                    # Bouton d'export Excel des familles, espèces et variétés
                    def export_refs_excel() -> None:
                        """Exporte toutes les familles, espèces (cultures) et variétés vers un fichier Excel (feuille unique)."""
                        import json
                        import sqlite3
                        from openpyxl import Workbook
                        from openpyxl.styles import Font, PatternFill
                        from openpyxl.utils import get_column_letter
                        from io import BytesIO

                        # Connexion à la base de données (utiliser le store déjà disponible)
                        from monbeaujardin.core import appstate
                        db_path = appstate.STORE.path or str(DATA_DIR / "dbgarden.db")
                        conn = sqlite3.connect(db_path)
                        cursor = conn.cursor()

                        # Récupérer toutes les familles (colonnes : family_id, family, interval, color)
                        cursor.execute('SELECT family_id, family, interval, color FROM family ORDER BY family_id')
                        families = cursor.fetchall()

                        # Récupérer toutes les cultures (espèces) (colonnes : crop_id, crop, color, family_id)
                        cursor.execute('SELECT crop_id, crop, color, family_id FROM crop ORDER BY crop')
                        crops = cursor.fetchall()

                        # Récupérer toutes les variétés (colonnes : variety_id, variety, is_default, crop_id)
                        cursor.execute('''
                            SELECT v.variety_id, v.variety, v.is_default, v.crop_id
                            FROM variety v
                            ORDER BY v.crop_id, v.variety
                        ''')
                        varieties = cursor.fetchall()

                        conn.close()

                        # Charger les données du calendrier de référence
                        calendrier_path = str(DATA_DIR / "calendrier_hortaplan.json")
                        calendrier_data = {}
                        try:
                            with open(calendrier_path, 'r', encoding='utf-8') as cf:
                                cal = json.load(cf)
                            calendrier_data = cal.get('cultures', {}) or {}
                        except (FileNotFoundError, json.JSONDecodeError):
                            calendrier_data = {}

                        # Créer le classeur Excel avec une seule feuille
                        wb = Workbook()
                        ws = wb.active
                        ws.title = "Referentiels"

                        # En-têtes : Famille | Espèce | Variété | Étape | Variante | dates étape | dates récolte
                        headers = ["Famille", "Espèce", "Variété", "Étape", "Variante",
                                   "Étape début", "Étape fin", "Récolte début", "Récolte fin"]
                        ws.append(headers)
                        for cell in ws[1]:
                            cell.font = Font(bold=True)
                            cell.fill = PatternFill("solid", fgColor="C9DDB8")

                        # Libellés lisibles des étapes (semis_sous_abri → « Semis sous abri »…)
                        step_labels = {"semis_sous_abri": "Semis sous abri",
                                       "semis_en_pleine_terre": "Semis en pleine terre",
                                       "mise_en_place_des_plants": "Mise en place des plants",
                                       "plantation": "Plantation"}
                        step_order = {name: i for i, name in enumerate(step_labels)}

                        # Mappings rapides : family_id → nom, crop_id → (nom, family_id)
                        family_map = {f[0]: f[1] for f in families}
                        crop_map = {c[0]: (c[1], c[3]) for c in crops}

                        def entry_dates(window: dict | None) -> tuple[str, str]:
                            """(début, fin) d'une fenêtre du calendrier ; vide si absente/None."""
                            window = window or {}
                            debut = window.get('debut') or {}
                            fin = window.get('fin') or {}
                            return debut.get('jour_mois', ''), fin.get('jour_mois', '')

                        # Une ligne par (variété × étape du calendrier) : les espèces avec
                        # plusieurs étapes (Chou Kale, Laitue…) occupent plusieurs lignes.
                        for v in varieties:
                            variety_name = v[1] if len(v) > 1 else ""
                            crop_id = v[3] if len(v) > 3 else None
                            crop_info = crop_map.get(crop_id) if crop_id is not None else None
                            species_name = crop_info[0] if crop_info else ""
                            family_name = family_map.get(crop_info[1], "") if crop_info else ""

                            # Entrées de calendrier pour cette espèce, triées par ordre d'étape
                            cal_entries = calendrier_data.get(species_name) if species_name else None
                            if isinstance(cal_entries, list) and cal_entries:
                                rows = sorted(
                                    cal_entries,
                                    key=lambda e: (step_order.get(e.get("etape"), 99), e.get("id") or 0))
                            else:
                                rows = [None]          # pas de calendrier : une seule ligne, dates vides

                            for entry in rows:
                                step_name = variant = step_start = step_end = ""
                                harvest_start = harvest_end = ""
                                if entry is not None:
                                    step_name = step_labels.get(entry.get("etape"), entry.get("etape", ""))
                                    variant = entry.get("variante") or ""
                                    step_start, step_end = entry_dates(entry.get("fenetre_etape"))
                                    harvest_start, harvest_end = entry_dates(entry.get("fenetre_recolte"))
                                ws.append([family_name, species_name, variety_name, step_name, variant,
                                           step_start, step_end, harvest_start, harvest_end])

                        # AjusterLargeurs colonnes
                        for i, col in enumerate(ws.columns, start=1):
                            w = max(len(str(c.value)) if c.value is not None else 0 for c in col)
                            ws.column_dimensions[get_column_letter(i)].width = min(max(w + 2, 10), 50)

                        # Enregistrer le fichier temporairement dans le workspace (ui.download nécessite un chemin de fichier)
                        import os
                        from pathlib import Path
                        # Utiliser un chemin dans le dossier des données du projet, pas /tmp/
                        # Cela évite les problèmes de permissions et de suppression prématurée
                        tmp_path = str(DATA_DIR / "export_refs_temp.xlsx")
                        wb.save(tmp_path)

                        # Télécharger le fichier
                        # Note: ui.download va envoyer le fichier au navigateur.
                        # On ne supprime pas le fichier immédiatement pour éviter les erreurs
                        # Le fichier sera nettoyé au prochain redémarrage de l'application
                        fname = "referentiels_dbgarden.xlsx"
                        ui.download(tmp_path, fname, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

                    ui.button(
                        "Exporter vers Excel (toutes familles, espèces, variétés)",
                        icon="download",
                        on_click=export_refs_excel
                    ).props("color=primary").tooltip("Génère un fichier Excel feuille unique : Referentiels")

                    views_referentiel.panel(only_used, hortaplan_tab, variety_images_tab, RefPanel,
                                            species_filter=app.storage.user.pop("refs_filter_espece", None))
                else:
                    ui.label("Choisis d'abord une base (onglet Général).")
            with ui.tab_panel(t_task):
                if store.available:
                    _hierarchy(["task_type", "task_method"],
                               ["", "Sélectionne un type de tâche."])
            with ui.tab_panel(t_unit):
                if store.available:
                    with ui.card().classes("max-w-xl p-3"):
                        RefPanel("unit")
                        ui.label("Les analyses reconnaissent les unités « g » et « kg ».").classes(
                            "text-xs text-grey-7")
            with ui.tab_panel(t_plan):
                plan["refresh"] = views_plan_parcelles.panel()
                if selected_tab == "Plan des parcelles":
                    plan["refresh"]()
            with ui.tab_panel(t_market):
                market["box"] = ui.column().classes("w-full gap-2")
                if selected_tab == "Prix du marché":
                    build_market()
            with ui.tab_panel(t_bak):
                backups_tab()
            with ui.tab_panel(t_user):
                user_tab()



def user_tab() -> None:
    """Mot de passe de l'application (mono-utilisateur : pas de nom d'utilisateur)."""
    with ui.column().classes("w-full max-w-xl gap-3"):
        ui.label("L'application est mono-utilisateur : il n'y a pas de nom d'utilisateur, "
                 "seulement un mot de passe.").classes("text-grey-8")

        with ui.card().classes("w-full gap-2"):
            ui.label("Protection").classes("text-subtitle1 font-medium")
            protect_cb = ui.checkbox("Protéger l'application par un mot de passe",
                                     value=auth.enabled())
            warning = ui.label("Mot de passe désactivé : l'application démarre directement, sans "
                               "page de connexion.").classes("text-warning")
            warning.set_visibility(not protect_cb.value)
            if not auth.has_password():
                ui.label("Aucun mot de passe n'est encore défini : choisis-en un ci-dessous pour "
                         "activer la protection.").classes("text-xs text-grey-7")

            reverting = {"on": False}

            def on_protect(event) -> None:
                if reverting["on"]:
                    return
                try:
                    auth.set_enabled(bool(event.value))
                except ValueError as exc:
                    reverting["on"] = True
                    protect_cb.set_value(False)
                    reverting["on"] = False
                    ui.notify(str(exc), type="warning")
                    return
                if event.value:
                    app.storage.user["auth"] = auth.fingerprint()    # cette session reste ouverte
                warning.set_visibility(not event.value)
                ui.notify("Mot de passe activé." if event.value
                          else "Mot de passe désactivé : l'application démarrera directement.",
                          type="positive")

            protect_cb.on_value_change(on_protect)

        with ui.card().classes("w-full gap-2"):
            ui.label("Changer le mot de passe" if auth.has_password() else "Choisir un mot de passe"
                     ).classes("text-subtitle1 font-medium")
            fields = dict(password=True, password_toggle_button=True)
            current_in = None
            if auth.has_password():
                current_in = ui.input("Mot de passe actuel", **fields).props(
                    "outlined dense").classes("w-full")
            new_in = ui.input("Nouveau mot de passe", **fields).props("outlined dense").classes("w-full")
            confirm_in = ui.input("Confirmer le nouveau mot de passe", **fields).props(
                "outlined dense").classes("w-full")
            ui.label(f"{auth.MIN_LENGTH} caractères au minimum.").classes("text-xs text-grey-7")

            def save() -> None:
                if current_in is not None and not auth.check(current_in.value or ""):
                    ui.notify("Le mot de passe actuel est incorrect.", type="negative")
                    return
                if (new_in.value or "") != (confirm_in.value or ""):
                    ui.notify("Les deux mots de passe ne sont pas identiques.", type="negative")
                    return
                try:
                    auth.set_password(new_in.value or "")
                except ValueError as exc:
                    ui.notify(str(exc), type="negative")
                    return
                app.storage.user["auth"] = auth.fingerprint()       # cette session reste ouverte
                ui.notify("Mot de passe modifié.", type="positive")
                ui.navigate.reload()

            ui.button("Enregistrer", icon="check", on_click=save).props("color=primary")


def hortaplan_tab() -> Callable[[int | None], None] | None:
    """Carte « Calendrier de référence » de l'espèce sélectionnée : lignes de calendrier_hortaplan.json
    modifiables, puis (en consultation) les dates des séries existantes de cette espèce."""
    store = appstate.STORE
    crops = store.ref_options("crop")
    if not crops:
        return None
    state: dict = {"crop_id": None, "rows": [], "dirty": False}

    with ui.card().classes("w-full mt-4 p-4 gap-3"):
        box = ui.column().classes("w-full gap-3")

    def mark_dirty() -> None:
        if not state["dirty"]:
            state["dirty"] = True
            draw_status()

    status_holder: dict = {}

    def draw_status() -> None:
        label = status_holder.get("label")
        if label is not None:
            label.set_text("● modifications non enregistrées" if state["dirty"] else "")

    def load_rows() -> None:
        crop = crops[state["crop_id"]]
        state["rows"], state["dirty"] = hortaplan.editable_rows(crop), False

    def save() -> None:
        crop = crops[state["crop_id"]]
        try:
            count = hortaplan.save_crop(crop, state["rows"])
        except hortaplan.HortaplanError as exc:
            notify_error(exc)
            return
        except OSError as exc:
            notify_error(Exception(f"Impossible d'écrire {hortaplan.PATH.name} : {exc}"))
            return
        load_rows()
        ui.notify(f"Calendrier de « {crop} » enregistré ({count} ligne(s)).", type="positive")
        draw()

    def cancel() -> None:
        load_rows()
        draw()

    def add_row() -> None:
        state["rows"].append(hortaplan.blank_row())
        state["dirty"] = True
        draw()

    def delete_row(index: int) -> None:
        del state["rows"][index]
        state["dirty"] = True
        draw()

    def bind(widget, row: dict, key: str, editable: bool, after=None):
        """Recopie la saisie dans la ligne en cours d'édition (rien n'est écrit avant « Enregistrer »)."""
        def changed(event) -> None:
            row[key] = event.value
            mark_dirty()
            if after:
                after()
        widget.on_value_change(changed)
        if not editable:
            widget.disable()
        return widget

    def window_fields(row: dict, index: int, prefix: str, title: str, hint: str, editable: bool,
                      after) -> ui.label:
        """Début et fin d'une fenêtre ; rend la ligne de texte « durée en jours et semaines » mise à jour en direct."""
        with ui.column().classes("gap-0"):
            with ui.row().classes("items-center gap-2"):
                ui.label(title).classes("w-32 text-sm font-medium")
                for part, caption in (("start", "Début"), ("end", "Fin")):
                    key = f"{prefix}_{part}"
                    bind(ui.input(caption, value=row[key], placeholder="JJ-MM").props(
                        "outlined dense").classes("w-24").mark(f"hortaplan-{index}-{key}"), row, key, editable, after)
                    bind(ui.checkbox("année suivante", value=row[f"{key}_next"]).props("dense").mark(
                        f"hortaplan-{index}-{key}_next"), row, f"{key}_next", editable, after)
                ui.label(hint).classes("text-xs text-grey-7")
            return ui.label("").classes("text-xs").style("padding-left: 8.5rem").mark(
                f"hortaplan-{index}-{prefix}-summary")

    def period_text(row: dict, prefix: str) -> tuple[str, bool]:
        """Texte sous une fenêtre : période, semaines et durée ; (texte, est_un_avertissement)."""
        values = [row[f"{prefix}_{part}"] for part in ("start", "end")]
        summary = hortaplan.window_summary(values[0], row[f"{prefix}_start_next"], values[1],
                                           row[f"{prefix}_end_next"])
        if summary:
            return "Période " + summary, False
        if not any(str(v or "").strip() for v in values):
            return ("Pas de récolte pour cette ligne" if prefix == "harvest" else ""), False
        return "Période incomplète ou invalide (la fin ne doit pas précéder le début)", True

    def draw() -> None:
        box.clear()
        crop_id = state["crop_id"]
        with box:
            if crop_id is None:
                ui.label("Calendrier de référence").classes("text-lg font-medium")
                ui.label("Sélectionne une espèce pour voir et modifier son calendrier de référence.").classes(
                    "text-grey-7 text-sm")
                return
            crop = crops[crop_id]
            editable = store.writable
            with ui.row().classes("w-full items-center gap-2"):
                ui.label(f"Calendrier de référence — {crop}").classes("text-lg font-medium")
                status_holder["label"] = ui.label("").classes("text-sm text-orange-8")
                ui.space()
                add = ui.button("Ajouter une ligne", icon="add", on_click=add_row).props(
                    "flat dense color=primary").mark("hortaplan-add")
                undo = ui.button("Annuler", on_click=cancel).props("flat dense").mark("hortaplan-cancel")
                ok = ui.button("Enregistrer", icon="save", on_click=save).props(
                    "dense color=primary").mark("hortaplan-save")
                if not editable:
                    for button in (add, undo, ok):
                        button.disable()
            draw_status()
            ui.label(hortaplan.source_note() + " Les dates sont au format JJ-MM (jour-mois), sans année : "
                     "« année suivante » reporte la date sur l'année d'après. Durées en jours (bornes comprises) ; "
                     "les numéros de semaine (S) sont ceux de l'année en cours.").classes("text-xs text-grey-7")
            if not editable:
                ui.label("Lecture seule : la base est ouverte en lecture seule.").classes("text-sm text-orange-8")
            if not state["rows"]:
                ui.label("Pas de calendrier de référence pour cette espèce : « Ajouter une ligne » en crée un."
                         ).classes("text-grey-7 text-sm")
            for index, row in enumerate(state["rows"]):
                with ui.card().props("flat bordered").classes("w-full p-2 gap-1"):
                    with ui.row().classes("w-full items-end gap-2"):
                        bind(ui.input("Variante", value=row["variante"]).props("outlined dense").classes(
                            "w-40").mark(f"hortaplan-{index}-variante"), row, "variante", editable)
                        bind(ui.select(hortaplan.STEP_LABELS, value=row["etape"], label="Étape").props(
                            "outlined dense").classes("w-56").mark(f"hortaplan-{index}-etape"),
                            row, "etape", editable)
                        bind(ui.checkbox("Récolte tardive possible", value=row["indicateur_final"]).props(
                            "dense").mark(f"hortaplan-{index}-indicateur_final"), row, "indicateur_final",
                            editable)
                        ui.space()
                        delete = ui.button(icon="delete", on_click=lambda i=index: delete_row(i)).props(
                            "flat round dense color=negative").tooltip("Supprimer cette ligne").mark(
                            f"hortaplan-{index}-delete")
                        if not editable:
                            delete.disable()
                    line_ui: dict = {"infos": {}, "bar": None}

                    def refresh_line(row=row, line_ui=line_ui) -> None:
                        for prefix, label in line_ui["infos"].items():
                            text, warning = period_text(row, prefix)
                            label.set_text(text)
                            label.classes(replace="text-xs " + ("text-orange-8" if warning else "text-grey-7"))
                        if line_ui["bar"] is not None:
                            line_ui["bar"].set_content(hortaplan.row_bar_svg(row))

                    line_ui["infos"]["step"] = window_fields(row, index, "step", "Fenêtre de l'étape", "",
                                                             editable, refresh_line)
                    line_ui["infos"]["harvest"] = window_fields(row, index, "harvest", "Fenêtre de récolte",
                                                                "vides : pas de récolte pour cette ligne",
                                                                editable, refresh_line)
                    line_ui["bar"] = ui.html("", sanitize=False).classes("mt-1").mark(f"hortaplan-{index}-bar")
                    refresh_line()
            ui.separator()
            draw_series(crop_id, crop)

    def draw_series(crop_id: int, crop: str) -> None:
        series = store.list_crop_series(crop_id)
        ui.label(f"Séries existantes — {crop}").classes("text-lg font-medium")
        ui.label("Consultation : dates réelles des séries de cette espèce (à modifier depuis le plan de culture).",
                 ).classes("text-xs text-grey-7")
        if not series:
            ui.label("Aucune série pour cette espèce.").classes("text-grey-7 text-sm")
            return
        columns = [{"name": key, "label": label, "field": key, "align": "left", "sortable": True}
                   for key, label in (("variety", "Variété"), ("type", "Type"), ("sowing", "Semis"),
                                      ("repot", "Repiquage"), ("planting", "Plantation"),
                                      ("harvest_start", "Début récolte"), ("harvest_end", "Fin récolte"))]
        rows = [{
            "planting_id": r["planting_id"], "variety": r["variety"],
            "type": PLANTING_TYPES.get(r["planting_type"], ""),
            "sowing": dates.to_display(r["sowing_date"]), "repot": dates.to_display(r["repot_date"]),
            "planting": dates.to_display(r["planting_date"]),
            "harvest_start": dates.to_display(r["beg_harvest_date"]),
            "harvest_end": dates.to_display(r["end_harvest_date"]),
        } for r in series]
        ui.table(columns=columns, rows=rows, row_key="planting_id").props("dense flat").classes(
            "w-full").mark("hortaplan-series")

    def select_crop(crop_id: int | None) -> None:
        crop_id = crop_id if crop_id in crops else None
        if state["dirty"] and crop_id != state["crop_id"]:
            ui.notify("Modifications non enregistrées du calendrier abandonnées.", type="warning")
        state["crop_id"] = crop_id
        if crop_id is None:
            state["rows"], state["dirty"] = [], False
        else:
            load_rows()
        draw()

    draw()
    return select_crop


def variety_images_tab() -> Callable[[int], None] | None:
    store = appstate.STORE
    catalog = ImageCatalog()
    crops = store.ref_options("crop")
    if not crops:
        return None

    with ui.card().classes("w-full mt-4 p-4 gap-3"):
        ui.label("Images des variétés").classes("text-lg font-medium")
        ui.label("Les associations manuelles sont enregistrées dans variety_images.json, "
                 "sans modifier la base DBGarden.").classes("text-sm text-grey-7")
        crop_select = ui.select(crops, label="Espèce pour les images",
                                value=next(iter(crops))).props("outlined dense").classes("w-80")
        box = ui.column().classes("w-full gap-2")

    def draw() -> None:
        box.clear()
        try:
            with box:
                varieties = store.ref_list("variety", crop_select.value)
                if not varieties:
                    ui.label("Aucune variété pour cette espèce.").classes("text-grey-7")
                    return
                for item in varieties:
                    crop = crops[crop_select.value]
                    variety = item["variety"]
                    selected_image = catalog.display_image(crop, variety)
                    with ui.row().classes("w-full items-center gap-3 border rounded p-2 no-wrap"):
                        if selected_image:
                            ui.image(
                                f"/illustrations_potager/{quote(selected_image)}"
                            ).classes("w-20 h-20 object-contain")
                        else:
                            ui.icon("image_not_supported").classes(
                                "w-20 h-20 text-grey-5 text-3xl")
                        with ui.column().classes("grow gap-0"):
                            ui.label(variety).classes("font-medium")
                            if selected_image:
                                ui.label(selected_image).classes("text-xs text-grey-7")
                                if catalog.source_for(crop, variety) == "automatique":
                                    ui.label("Proposition automatique").classes(
                                        "text-xs text-green-8")
                            else:
                                ui.label("Aucune image trouvée").classes("text-xs text-grey-7")
                        ui.button("Choisir l’image", icon="edit",
                                  on_click=lambda c=crop, v=variety: edit_image(c, v)).props(
                            "outline dense")
        except ImageMappingError as exc:
            with box:
                ui.label(str(exc)).classes("text-negative")

    def edit_image(crop: str, variety: str) -> None:
        try:
            local_images = catalog.images()
            forced = catalog.image_for(crop, variety)
        except ImageMappingError as exc:
            notify_error(exc)
            return
        initial = forced if forced in local_images else (catalog.best_match(crop, variety) or "")
        with ui.dialog() as dialog, ui.card().classes("w-[32rem] max-w-full gap-3"):
            ui.label(f"Image — {crop} · {variety}").classes("text-lg font-bold")
            image_select = ui.select(
                {"": "Automatique", **{name: name for name in local_images}},
                label="Image locale", value=initial, clearable=False,
            ).props("outlined dense").classes("w-full")
            ui.label("Ou télécharge une image depuis une URL HTTPS publique :").classes(
                "text-sm")
            url_input = ui.input("URL de l’image").props("outlined dense").classes("w-full")
            ui.button("Télécharger et utiliser", icon="download",
                      on_click=lambda: download(crop, variety, url_input.value, dialog)
                      ).props("outline")
            ui.separator()
            ui.label("Ou importe une image depuis ton appareil (10 Mo maximum).").classes(
                "text-sm")
            ui.upload(
                label="Importer une image",
                max_file_size=10 * 1024 * 1024,
                on_upload=lambda event: upload(crop, variety, event, dialog),
            ).props("accept=.png,.jpg,.jpeg,.webp,.gif").classes("w-full")
            with ui.row().classes("w-full justify-between"):
                ui.button("Enregistrer ce choix", icon="save",
                          on_click=lambda: assign(crop, variety, image_select.value, dialog)
                          ).props("color=primary")
                ui.button("Annuler", on_click=dialog.close).props("flat")
        dialog.on("hide", dialog.delete)
        dialog.open()

    def assign(crop: str, variety: str, image: str | None, dialog) -> None:
        try:
            catalog.set_image(crop, variety, image or None)
        except ImageMappingError as exc:
            notify_error(exc)
            return
        dialog.close()
        draw()
        ui.notify("Association enregistrée dans variety_images.json.", type="positive")

    def download(crop: str, variety: str, url: str, dialog) -> None:
        try:
            catalog.download_image(crop, variety, url)
        except ImageMappingError as exc:
            notify_error(exc)
            return
        dialog.close()
        draw()
        ui.notify("Image téléchargée et associée.", type="positive")

    async def upload(crop: str, variety: str, event, dialog) -> None:
        try:
            catalog.save_image(crop, variety, await event.file.read())
        except ImageMappingError as exc:
            notify_error(exc)
            return
        dialog.close()
        draw()
        ui.notify("Image importée et associée.", type="positive")

    crop_select.on_value_change(lambda _: draw())
    draw()

    def select_species(crop_id: int) -> None:
        if crop_id in crops:
            crop_select.value = crop_id
            draw()

    return select_species


def general_tab() -> None:
    store = appstate.STORE
    cfg = appstate.CFG
    database_suffixes = {".db", ".sqlite", ".sqlite3"}

    def display_database_path(path: Path) -> str:
        resolved = path.resolve()
        try:
            relative = resolved.relative_to(APP_ROOT)
        except ValueError:
            return resolved.as_posix()
        return f"./{relative.as_posix()}"

    def database_paths() -> list[Path]:
        paths = [DEFAULT_DATABASE_PATH]
        if store.path and store.path.is_file():
            paths.append(store.path)
        if DATABASE_IMPORT_DIR.is_dir():
            paths.extend(sorted(
                (path for path in DATABASE_IMPORT_DIR.iterdir()
                 if path.is_file() and path.suffix.lower() in database_suffixes),
                key=lambda path: path.name.lower(),
            ))
        valid = []
        seen: set[Path] = set()
        for path in paths:
            resolved = path.resolve()
            if resolved not in seen and not Store.check_file(path):
                seen.add(resolved)
                valid.append(path)
        return valid

    def database_options() -> dict[str, Path]:
        return {display_database_path(path): path for path in database_paths()}

    options = database_options()
    current_name = next(
        (name for name, path in options.items()
         if store.path and path.resolve() == store.path.resolve()),
        None,
    )

    def copy_selected_to_default() -> None:
        """Copie la base sélectionnée par-dessus DATA_DIR/dbgarden.db (écrasement)."""
        path = database_options().get(database_select.value)
        if path is None:
            ui.notify("Sélectionne une base disponible.", type="negative")
            return
        if err := Store.check_file(path):
            ui.notify(err, type="negative")
            return
        destination = DEFAULT_DATABASE_PATH
        try:
            shutil.copy2(path, destination)
        except OSError as exc:
            notify_error(exc)
            return
        ui.notify(f"Base copiée dans {destination}.", type="positive")

    async def import_database(event) -> None:
        filename = event.file.name.replace("\\", "/").rsplit("/", 1)[-1]
        suffix = Path(filename).suffix.lower()
        if suffix not in database_suffixes:
            ui.notify("Choisis un fichier .db, .sqlite ou .sqlite3.", type="negative")
            return

        temp_path: Path | None = None
        try:
            DATABASE_IMPORT_DIR.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(
                mode="wb", prefix=".upload-", suffix=".tmp",
                dir=DATABASE_IMPORT_DIR, delete=False,
            ) as temp:
                temp_path = Path(temp.name)
                temp.write(await event.file.read())
            if err := Store.check_file(temp_path):
                ui.notify(err, type="negative")
                return

            existing_names = {path.name for path in DATABASE_IMPORT_DIR.iterdir()}
            if store.path:
                existing_names.add(store.path.name)
            stem, suffix = Path(filename).stem, Path(filename).suffix
            imported_name = filename
            index = 2
            while imported_name in existing_names:
                imported_name = f"{stem}-{index}{suffix}"
                index += 1
            destination = DATABASE_IMPORT_DIR / imported_name
            temp_path.replace(destination)
            temp_path = None
        except OSError as exc:
            notify_error(exc)
            return
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)

        database_select.options = {
            name: name for name in database_options()
        }
        database_select.update()
        ui.notify(f"Base importée : {destination.name}. Sélectionne-la pour l'utiliser.",
                  type="positive")

    def switch_database() -> None:
        """Passe sur la base choisie dans la liste et la rend courante."""
        name = database_select.value
        path = database_options().get(name)
        if path is None:
            return
        if err := Store.check_file(path):
            ui.notify(err, type="negative")
            return
        appstate.use_database(str(path))
        ui.notify(f"Base sélectionnée : {path.name}.", type="positive")
        ui.navigate.reload()

    with ui.card().classes("w-full max-w-3xl p-4 gap-3"):
        ui.label("Base de données DBGarden").classes("text-lg font-medium")
        current_path = display_database_path(store.path) if store.path else "— aucune —"
        ui.label(f"Base actuelle : {current_path}")
        database_select = ui.select(
            {name: name for name in options},
            label="Base à utiliser",
            value=current_name,
        ).props("outlined dense").classes("w-full").on_value_change(lambda _: switch_database())
        with ui.row().classes("w-full items-center gap-3"):
            ui.button(
                "copier la selection dans /data/dbgarden.db (faire la copie en ecrasant)",
                icon="save",
                on_click=copy_selected_to_default,
            ).set_enabled(bool(options))
            ui.upload(
                label="Importer une base (.db / .sqlite)",
                max_file_size=100 * 1024 * 1024,
                on_upload=import_database,
            ).props("accept=.db,.sqlite,.sqlite3").classes("grow")
        if store.available:
            ver = store.schema_version
            ui.label(f"Version du schéma : {ver}" + ("  ✓" if ver == 19 else "  ⚠ (19 attendu)"
                                                    )).classes("text-sm text-grey-8")
        ui.switch("Verrou lecture seule (aucune écriture)", value=bool(cfg["read_only"]),
                  on_change=lambda e: (appstate.set_option(read_only=e.value),
                                       ui.notify("Verrou " + ("activé" if e.value else "désactivé"))))
    with ui.card().classes("w-full max-w-3xl p-4 gap-3"):
        ui.label("Affichage").classes("text-lg font-medium")
        ui.select({"week": "Semaine (S41)", "full": "Complète (31-12-2026)"}, label="Format des dates",
                  value=cfg["date_display"],
                  on_change=lambda e: appstate.set_option(date_display=e.value)).props(
            "outlined dense").classes("w-64")


def full_backup_cards() -> None:
    """Sauvegarde complète (base + tout ce qui est hors base) et restauration depuis un zip."""
    store = appstate.STORE
    locked = bool(appstate.CFG.get("read_only"))

    with ui.card().classes("w-full max-w-3xl p-4 gap-3"):
        ui.label("Sauvegarde complète").classes("text-lg font-medium")
        ui.label("Un seul fichier zip avec la base de données et tout ce qui est en dehors : calendrier de référence, "
                 "correspondances (images des variétés, prix du marché), illustrations et réglages d'affichage. "
                 "Le mot de passe et le chemin de la base ne sont jamais inclus.").classes("text-grey-8 text-sm")
        include_db = ui.checkbox("Inclure la base de données", value=store.available).mark("backup-full-include-db")
        include_db.set_enabled(store.available)
        if store.available:
            ui.label(f"Base qui serait incluse : {store.path}").classes("text-xs text-grey-7")
        table_box = ui.column().classes("w-full gap-1")

        async def create() -> None:
            try:
                summary = await run.io_bound(archive.create_full_backup, store.path if store.available else None,
                                             bool(include_db.value))
            except (archive.ArchiveError, OSError) as exc:
                notify_error(exc)
                return
            ui.notify(f"Sauvegarde créée : {summary['path'].name} ({summary['files']} fichiers, "
                      f"{summary['size'] / 1024 / 1024:.1f} Mo)".replace(".", ","), type="positive")
            ui.download(summary["path"], summary["path"].name, "application/zip")
            draw_list()

        ui.button("Créer et télécharger la sauvegarde", icon="archive", on_click=create).props(
            "color=primary").mark("backup-full-create")

        def draw_list() -> None:
            table_box.clear()
            items = archive.list_full_backups()
            with table_box:
                if not items:
                    ui.label("Aucune sauvegarde complète pour l'instant.").classes("text-grey-7 text-sm")
                    return
                table = ui.table(
                    columns=[{"name": k, "label": k.capitalize(), "field": k, "align": "left"}
                             for k in ("date", "nom", "taille")] + [{"name": "actions", "label": "", "field": "nom"}],
                    rows=items, row_key="nom").props("flat bordered dense").classes("w-full").mark("backup-full-table")
                table.add_slot("body-cell-actions", """
                    <q-td :props="props">
                      <q-btn flat dense round icon="download" @click="$parent.$emit('download', props.row.nom)">
                        <q-tooltip>Télécharger</q-tooltip></q-btn>
                      <q-btn flat dense round icon="settings_backup_restore"
                             @click="$parent.$emit('restore', props.row.nom)">
                        <q-tooltip>Restaurer…</q-tooltip></q-btn>
                    </q-td>""")
                table.on("download", lambda e: ui.download(store_module.BACKUP_DIR / e.args, e.args, "application/zip")
                         if any(i["nom"] == e.args for i in archive.list_full_backups())
                         else ui.notify("Cette sauvegarde n'est plus disponible.", type="negative"))
                table.on("restore", lambda e: open_restore(store_module.BACKUP_DIR / e.args))

        draw_list()

    with ui.card().classes("w-full max-w-3xl p-4 gap-3"):
        ui.label("Restaurer une sauvegarde complète").classes("text-lg font-medium")
        if locked:
            ui.label("Le verrou lecture seule est activé : la restauration est désactivée.").classes(
                "text-sm text-orange-8")
        ui.label("Choisis un zip créé par « Créer et télécharger la sauvegarde » (ou, dans la liste ci-dessus, l'icône "
                 "de restauration). Tu pourras ne restaurer qu'une partie : par exemple seulement le calendrier de "
                 "référence et les illustrations, sans toucher à la base.").classes("text-grey-8 text-sm")

        async def uploaded(event) -> None:
            folder = store_module.BACKUP_DIR
            temp: Path | None = None
            try:
                folder.mkdir(parents=True, exist_ok=True)
                archive.purge_stale_uploads(folder)
                with NamedTemporaryFile(mode="wb", prefix=".upload-", suffix=".zip", dir=folder, delete=False) as out:
                    temp = Path(out.name)
                    out.write(await event.file.read())
            except OSError as exc:
                notify_error(exc)
                if temp:
                    temp.unlink(missing_ok=True)
                return
            open_restore(temp, delete_after=True)

        upload = ui.upload(label="Choisir la sauvegarde (.zip)", max_file_size=archive.MAX_UNCOMPRESSED,
                           on_upload=uploaded, auto_upload=True).props("accept=.zip").classes("w-full").mark(
            "restore-upload")
        if locked:
            upload.disable()

    def open_restore(path: Path, delete_after: bool = False) -> None:
        """Vérifie le zip puis demande quoi restaurer."""
        def cleanup() -> None:
            if delete_after:
                path.unlink(missing_ok=True)

        if locked:
            ui.notify("Le verrou lecture seule est activé.", type="negative")
            cleanup()
            return
        inspection = archive.inspect_archive(path)
        if not inspection.ok:
            ui.notify(inspection.error, type="negative", close_button=True)
            cleanup()
            return
        checks: dict[str, ui.checkbox] = {}
        with ui.dialog() as dialog, ui.card().classes("w-[min(640px,96vw)] gap-2"):
            ui.label("Restaurer une sauvegarde").classes("text-lg font-bold")
            created = inspection.created
            ui.label("Créée le " + (dates.to_display(created[:10]) + created[10:16].replace("T", " à ")
                                    if created else "—")).classes("text-sm text-grey-7")
            ui.label("Que veux-tu restaurer ?").classes("font-medium mt-2")
            for key, label in archive.CATEGORIES.items():
                if key in inspection.categories:
                    info = inspection.categories[key]
                    size = f"{info['size'] / 1024 / 1024:.1f} Mo" if info["size"] >= 1024 * 1024 \
                        else f"{max(1, round(info['size'] / 1024))} Ko"
                    default = key != "database" or not store.available       # la base : uniquement si on le demande
                    checks[key] = ui.checkbox(f"{label} — {info['count']} fichier(s), {size}",
                                              value=default).mark(f"restore-cat-{key}")
            ui.label("• Avant de restaurer, l'état actuel est sauvegardé automatiquement (avant-restauration-….zip).\n"
                     "• Calendrier de référence et correspondances : les fichiers sont remplacés.\n"
                     "• Illustrations : ajoutées ou remplacées, aucune n'est supprimée.\n"
                     "• Base de données : la copie restaurée devient la base active ; la base actuelle reste sur le "
                     "disque, intacte.").classes("text-xs text-grey-7 whitespace-pre-line mt-2")
            with ui.row().classes("w-full justify-end"):
                def close() -> None:
                    dialog.close()
                    cleanup()

                async def confirm_restore() -> None:
                    wanted = [key for key, box in checks.items() if box.value]
                    if not wanted:
                        ui.notify("Coche au moins une catégorie.", type="warning")
                        return
                    dialog.close()
                    try:
                        report = await run.io_bound(archive.restore_archive, path, wanted,
                                                    current_db=store.path if store.available else None)
                    except (archive.ArchiveError, OSError) as exc:
                        notify_error(exc)
                        cleanup()
                        return
                    cleanup()
                    if report.settings:
                        appstate.set_option(**report.settings)
                    if report.database is not None:
                        appstate.use_database(str(report.database))
                    done = ", ".join(f"{archive.CATEGORIES[k].lower()} ({n})" for k, n in report.restored.items())
                    ui.notify(f"Restauré : {done or 'rien'}." + (f" {len(report.skipped)} élément(s) ignoré(s)."
                                                                 if report.skipped else ""),
                              type="warning" if report.skipped else "positive", close_button=True)
                    if report.skipped:
                        ui.notify("Ignoré : " + " ; ".join(report.skipped[:5]), type="warning", close_button=True)
                    ui.navigate.reload()

                ui.button("Annuler", on_click=close).props("flat")
                ui.button("Restaurer", icon="settings_backup_restore", on_click=confirm_restore).props(
                    "color=primary").mark("restore-confirm")
        dialog.props("persistent")                 # seuls les boutons ferment : le zip téléversé est toujours nettoyé
        dialog.open()


def backups_tab() -> None:
    store = appstate.STORE
    full_backup_cards()
    ui.label("Sauvegardes de la base seule").classes("text-lg font-medium mt-2")
    box = ui.column().classes("w-full max-w-3xl gap-3")

    def draw() -> None:
        box.clear()
        with box:
            ui.label("Une copie est faite automatiquement avant la première écriture de chaque "
                     "session (les 15 plus récentes sont conservées).").classes("text-grey-8")
            ui.button("Sauvegarder maintenant", icon="backup", on_click=now).props(
                "color=primary").set_enabled(store.available)
            items = store.list_backups()
            if items:
                table = ui.table(
                    columns=[{"name": k, "label": k.capitalize(), "field": k, "align": "left"}
                             for k in ("date", "nom", "taille")]
                    + [{"name": "download", "label": "", "field": "nom"}],
                    rows=items, row_key="nom",
                ).props("flat bordered dense").classes("w-full")
                table.add_slot("body-cell-download", """
                    <q-td :props="props">
                      <q-btn flat dense round icon="download"
                             @click="$parent.$emit('download', props.row.nom)">
                        <q-tooltip>Télécharger cette sauvegarde</q-tooltip>
                      </q-btn>
                    </q-td>
                """)
                table.on("download", lambda e: download_backup(e.args))
            else:
                ui.label("Aucune sauvegarde pour l'instant.").classes("text-grey-7")

    def download_backup(name: str) -> None:
        backup = next((item for item in store.list_backups() if item["nom"] == name), None)
        if backup is None:
            ui.notify("Cette sauvegarde n'est plus disponible.", type="negative")
            return
        ui.download(BACKUP_DIR / backup["nom"], backup["nom"], "application/octet-stream")

    def now() -> None:
        try:
            dest = store.backup("manuelle")
        except DBGardenError as e:
            notify_error(e)
            return
        ui.notify(f"Sauvegarde créée : {dest.name}", type="positive")
        draw()

    draw()
