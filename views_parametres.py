"""Module Paramètres : base de données, réglages d'affichage, listes de référence, sauvegardes."""
from __future__ import annotations

from nicegui import ui

import appstate
from store import REFS, QropError, Store
from ui_kit import confirm, notify_error, page_frame


class RefPanel:
    """Liste éditable d'un référentiel ; peut piloter un panneau enfant (famille → espèce…)."""

    def __init__(self, name: str, child: "RefPanel | None" = None, parent_hint: str = ""):
        self.name, self.child, self.parent_hint = name, child, parent_hint
        self.ref = REFS[name]
        self.parent_id: int | None = None
        self.selected: int | None = None
        self.box = ui.column().classes("w-full gap-1")
        self.render()

    # ---- affichage ------------------------------------------------------
    def describe(self, item: dict, options: dict) -> str:
        n = self.name
        if n == "family":
            return f"rotation {item['interval']} an(s)" if item["interval"] else "pas de rotation"
        if n == "variety":
            parts = [options.get(item["seed_company_id"], "")] + (["★ par défaut"] if item["is_default"] else [])
            return " · ".join(p for p in parts if p)
        if n == "seed_company":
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
            options = store.ref_options("seed_company") if self.name == "variety" else {}
            if not items:
                ui.label("Aucun élément.").classes("text-grey-7 text-sm")
            with ui.list().props("dense separator").classes("w-full"):
                for it in items:
                    iid = it[self.ref.pk]
                    row = ui.item(on_click=lambda i=iid: self.select(i)).classes(
                        "rounded" + (" bg-green-1" if iid == self.selected else ""))
                    with row:
                        if "color" in it and it["color"] not in (None, "#000000"):
                            with ui.item_section().props("avatar"):
                                ui.element("span").style(
                                    f"width:16px;height:16px;border-radius:50%;background:{it['color']}")
                        with ui.item_section():
                            ui.item_label(it[self.ref.fields[0].key])
                            if sub := self.describe(it, options):
                                ui.item_label(sub).props("caption")
                        with ui.item_section().props("side"):
                            with ui.row().classes("gap-0 no-wrap"):
                                ui.button(icon="edit").props("flat round dense").on(
                                    "click.stop", lambda i=it: self.open_form(i))
                                ui.button(icon="delete").props("flat round dense color=negative").on(
                                    "click.stop", lambda i=it: self.ask_delete(i))

    def select(self, item_id: int) -> None:
        self.selected = item_id
        self.render()
        if self.child:
            self.child.set_parent(item_id)

    def set_parent(self, parent_id: int | None) -> None:
        self.parent_id, self.selected = parent_id, None
        self.render()
        if self.child:
            self.child.set_parent(None)

    # ---- formulaire -----------------------------------------------------
    def open_form(self, item: dict | None) -> None:
        store = appstate.STORE
        widgets: dict = {}
        with ui.dialog() as dlg, ui.card().classes("w-96"):
            ui.label(f"{'Modifier' if item else 'Ajouter'} — {self.ref.title.lower()}").classes(
                "text-lg font-bold")
            for f in self.ref.fields:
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
            try:
                new_id = store.ref_save(self.name, {k: w.value for k, w in widgets.items()},
                                        item[self.ref.pk] if item else None, self.parent_id)
            except QropError as e:
                notify_error(e)
                return
            dlg.close()
            if not item:
                self.selected = new_id
            self.render()
            if self.child:
                self.child.set_parent(self.selected)
            ui.notify("Enregistré.", type="positive")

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
        except QropError as e:
            notify_error(e)
            return
        if self.selected == iid:
            self.selected = None
            if self.child:
                self.child.set_parent(None)
        self.render()
        ui.notify("Supprimé.", type="positive")


def _hierarchy(names: list[str], hints: list[str]) -> None:
    """Trois colonnes liées : le choix d'un élément alimente la colonne suivante."""
    panels: list[RefPanel] = []
    with ui.row().classes("w-full gap-4 items-start no-wrap"):
        for name, hint in zip(names, hints):
            with ui.card().classes("grow basis-0 min-w-0 p-3"):
                panels.append(RefPanel(name, parent_hint=hint))
    for parent, child in zip(panels, panels[1:]):
        parent.child = child


def render() -> None:
    store = appstate.STORE
    with page_frame("parametres"):
        ui.label("Paramètres").classes("text-2xl font-bold")
        with ui.tabs().classes("w-full").props("align=left") as tabs:
            t_gen = ui.tab("Général", icon="tune")
            t_plant = ui.tab("Familles, espèces, variétés", icon="eco")
            t_task = ui.tab("Tâches", icon="task_alt")
            t_sup = ui.tab("Fournisseurs", icon="local_shipping")
            t_unit = ui.tab("Unités", icon="straighten")
            t_kw = ui.tab("Mots-clés", icon="sell")
            t_bak = ui.tab("Sauvegardes", icon="backup")
        with ui.tab_panels(tabs, value=t_gen).classes("w-full bg-transparent"):
            with ui.tab_panel(t_gen):
                general_tab()
            with ui.tab_panel(t_plant):
                if store.available:
                    _hierarchy(["family", "crop", "variety"],
                               ["", "Sélectionne une famille.", "Sélectionne une espèce."])
                else:
                    ui.label("Choisis d'abord une base (onglet Général).")
            with ui.tab_panel(t_task):
                if store.available:
                    _hierarchy(["task_type", "task_method", "task_implement"],
                               ["", "Sélectionne un type de tâche.", "Sélectionne une méthode."])
            for tab, name in ((t_sup, "seed_company"), (t_unit, "unit"), (t_kw, "keyword")):
                with ui.tab_panel(tab):
                    if store.available:
                        with ui.card().classes("max-w-xl p-3"):
                            RefPanel(name)
                            if name == "unit":
                                ui.label("Les analyses reconnaissent les unités « g » et « kg ».").classes(
                                    "text-xs text-grey-7")
            with ui.tab_panel(t_bak):
                backups_tab()


def general_tab() -> None:
    store = appstate.STORE
    cfg = appstate.CFG

    def apply_path() -> None:
        p = path_in.value.strip().strip('"')
        if err := Store.check_file(p):
            ui.notify(err, type="negative")
            return
        appstate.use_database(p)
        ui.notify("Base sélectionnée.", type="positive")
        ui.navigate.reload()

    with ui.card().classes("w-full max-w-3xl p-4 gap-3"):
        ui.label("Base de données Qrop").classes("text-lg font-medium")
        path_in = ui.input("Chemin du fichier (.db / .sqlite)", value=str(store.path or "")
                           ).props("outlined dense").classes("w-full")
        path_in.on("keydown.enter", apply_path)
        ui.button("Utiliser cette base", icon="check", on_click=apply_path)
        if store.available:
            ver = store.schema_version
            ui.label(f"Version du schéma : {ver}" + ("  ✓" if ver == 19 else "  ⚠ (19 attendu)"
                                                    )).classes("text-sm text-grey-8")
        ui.switch("Verrou lecture seule (aucune écriture)", value=bool(cfg["read_only"]),
                  on_change=lambda e: (appstate.set_option(read_only=e.value),
                                       ui.notify("Verrou " + ("activé" if e.value else "désactivé"))))
    with ui.card().classes("w-full max-w-3xl p-4 gap-3"):
        ui.label("Affichage").classes("text-lg font-medium")
        ui.select({"week": "Semaine (S41)", "full": "Complète (12/10)"}, label="Format des dates",
                  value=cfg["date_display"],
                  on_change=lambda e: appstate.set_option(date_display=e.value)).props(
            "outlined dense").classes("w-64")
        ui.switch("Afficher le fournisseur à côté de la variété", value=bool(cfg["show_supplier"]),
                  on_change=lambda e: appstate.set_option(show_supplier=e.value))


def backups_tab() -> None:
    store = appstate.STORE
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
                ui.table(columns=[{"name": k, "label": k.capitalize(), "field": k, "align": "left"}
                                  for k in ("date", "nom", "taille")], rows=items, row_key="nom"
                         ).props("flat bordered dense").classes("w-full")
            else:
                ui.label("Aucune sauvegarde pour l'instant.").classes("text-grey-7")

    def now() -> None:
        try:
            dest = store.backup("manuelle")
        except QropError as e:
            notify_error(e)
            return
        ui.notify(f"Sauvegarde créée : {dest.name}", type="positive")
        draw()

    draw()
