"""Éléments d'interface partagés : cadre de page, navigation, raccourcis, formats."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import date, datetime

from nicegui import app, events, ui

from monbeaujardin.core import appstate
from monbeaujardin.core import auth
from monbeaujardin.logic import dates

APP_VERSION = "1.0"

NAV = [  # clé, libellé, icône, route, raccourci
    ("plan", "Plan de culture", "view_timeline", "/plan", "1"),
    ("taches", "Calendrier des tâches", "task_alt", "/taches", "2"),
    ("parcellaire", "Assolement", "grid_view", "/parcellaire", "3"),
    ("recoltes", "Récoltes", "shopping_basket", "/recoltes", "4"),
    ("analyses", "Analyses", "insights", "/analyses", "5"),
]
NAV_TABS = {
    "plan": ("plan_filters", "tab", "calendrier",
             (("calendrier", "Série", "calendar_month"),
              ("tableur", "Tableur", "table_chart"),
              ("achat", "Achat", "shopping_cart"))),
    "taches": ("tasks_tab", None, "liste",
               (("liste", "Liste", "view_list"),
                ("calendrier", "Calendrier", "calendar_month"))),
    "parcellaire": ("parcellaire_tab", None, "Parcellaire",
                    (("Parcellaire", "Parcellaire", "grid_view"),
                     ("Assolement", "Historique", "yard"),
                     ("Vue", "Vue", "map"))),
    # Cumul et ses sous-pages sont directement dépliés sous « Analyses » (Prix du marché : Paramètres)
    "analyses": ("analysis_cumul_subtab", None, "cumul",
                 (("cumul", "Cumul", "summarize"),
                  ("financier", "Financier", "payments"),
                  ("rendement", "Rendement au m²", "square_foot"),
                  ("evolution", "Évolution", "trending_up"))),
    # Récoltes : seule la liste figure au menu, l'ajout et la modification se font depuis la page
    "recoltes": ("recoltes_tab", None, "liste",
                 (("liste", "Liste", None),)),
}

CSS = """
.q-table tbody tr { cursor: pointer; }
.cumul tbody tr { cursor: default; }
.pre-line-cells td { white-space: pre-line; }
.cumul-total td { font-weight: 700; background: #c9ddb8 !important; color: #1b2a12; }
.cumul-sub td { font-weight: 700; background: #e8f0e3 !important; color: #1b2a12; }

/* ---- menu latéral : sobre, moderne, épuré ---- */
.nav-drawer { background: #F7F8F5 !important; border-right: 1px solid #DDE3DC; }
.nav-drawer .nav-item {
  position: relative; border-radius: 8px; padding: 4px 10px; color: #26332B !important;
}
.nav-drawer .nav-item .q-icon { font-size: 19px; opacity: .85; }
.nav-drawer .nav-sub {
  color: #58645C !important; font-size: 13px; font-weight: 400;
  padding: 2px 10px 2px 30px; min-height: 30px;
}
.nav-drawer .nav-separator { background: #DDE3DC; margin: 5px 6px; height: 1px; }
.nav-drawer .nav-item:hover { background: #E9EDE8; }
.nav-drawer .nav-item-active { color: #3F6444 !important; font-weight: 600; background: transparent; }
.nav-drawer .nav-item-active:hover { background: transparent; }
.nav-drawer .nav-item-active::before {
  content: ""; position: absolute; left: 0; top: 50%; transform: translateY(-50%);
  width: 3px; height: 20px; border-radius: 2px; background: #54865B;
}

@media print {
  .no-print, .q-header, .q-drawer, .q-drawer-container { display: none !important; }
  .q-page-container { padding: 0 !important; }
}
"""


# ---------------------------------------------------------------- formats
def fr_num(x: float, nd: int = 2) -> str:
    s = f"{x:,.{nd}f}".replace(",", "\u202f").replace(".", ",")
    return s.rstrip("0").rstrip(",") if "," in s else s


def fmt_date(iso: str | None, today: date | None = None) -> str:
    """Selon les réglages : « S41 » (avec < ou > si autre année) ou la date complète « 31-12-2026 »."""
    if not iso:
        return ""
    d = datetime.strptime(iso[:10], "%Y-%m-%d").date()
    today = today or date.today()
    if appstate.CFG.get("date_display", "week") == "week":
        wk = f"S{d.isocalendar().week}"
        return ("<" if d.year < today.year else ">" if d.year > today.year else "") + wk
    return dates.format_date(d)


class DateInput(ui.input):
    """Champ date unique de l'application : saisie ``JJ-MM-AAAA`` + calendrier flottant.

    ``.value`` est le texte affiché (``31-12-2026``) ; ``.iso`` est la date ISO à transmettre à la base
    (``""`` si le champ est vide, le texte tel quel s'il n'est pas une date, pour que la validation
    la refuse avec son message). ``set_iso`` remplit le champ depuis une date ISO.
    """

    def __init__(self, label: str, value=None, *, clearable: bool = False, on_change=None) -> None:
        super().__init__(label, value=dates.to_display(value), placeholder=dates.PLACEHOLDER,
                         on_change=on_change)
        self.props("outlined dense" + (" clearable" if clearable else ""))
        with self:
            with ui.menu().props("no-parent-event") as menu:
                with ui.date(mask=dates.DISPLAY_MASK).props("first-day-of-week=1").bind_value(self):
                    with ui.row().classes("justify-end"):
                        ui.button("OK", on_click=menu.close).props("flat")
        with self.add_slot("append"):
            ui.icon("edit_calendar").on("click", menu.open).classes("cursor-pointer")

    @property
    def iso(self) -> str:
        return dates.to_iso_lenient(self.value)

    def set_iso(self, iso) -> None:
        self.set_value(dates.to_display(iso))


def serie_label(r: dict) -> str:
    return f"{r['crop']} — {r['variety']}"


def notify_error(e: Exception) -> None:
    ui.notify(str(e), type="negative", close_button=True)


def confirm(message: str, on_yes, yes_label: str = "Supprimer", danger: bool = True) -> None:
    with ui.dialog() as dlg, ui.card():
        ui.label(message).classes("whitespace-pre-line")
        with ui.row().classes("w-full justify-end"):
            ui.button("Annuler", on_click=dlg.close).props("flat")
            ui.button(yes_label, on_click=lambda: (dlg.close(), on_yes())).props(
                f"color={'negative' if danger else 'primary'}")
    dlg.on("hide", dlg.delete)
    dlg.open()


def notes_panel(load, add, update, delete) -> None:
    """Liste de notes avec petits boutons ajouter / modifier / supprimer (à placer dans un conteneur).

    `load()` renvoie les notes (dicts note_id, content, date) ; `add(texte)`, `update(note_id, texte)`
    et `delete(note_id)` écrivent en base et peuvent lever DBGardenError."""
    from monbeaujardin.core.store import DBGardenError

    state = {"editing": None}

    def run(fn, *args, ok: str) -> bool:
        try:
            fn(*args)
        except DBGardenError as e:
            notify_error(e)
            return False
        ui.notify(ok, type="positive")
        return True

    def start_edit(nid: int) -> None:
        state["editing"] = nid
        render.refresh()

    def stop_edit() -> None:
        state["editing"] = None
        render.refresh()

    def save(nid: int, text: str) -> None:
        if run(update, nid, text, ok="Note modifiée."):
            state["editing"] = None
            render.refresh()

    def ask_delete(nid: int) -> None:
        def go() -> None:
            if run(delete, nid, ok="Note supprimée."):
                if state["editing"] == nid:
                    state["editing"] = None
                render.refresh()
        confirm("Supprimer cette note ?", go)

    def add_note() -> None:
        if run(add, new_input.value, ok="Note ajoutée."):
            new_input.value = ""
            render.refresh()

    with ui.column().classes("w-full gap-1"):
        with ui.row().classes("w-full items-center no-wrap gap-2"):
            ui.label("Notes").classes("text-subtitle1 font-medium")
            new_input = ui.input("Ajouter une note").props("outlined dense").classes("grow")
            new_input.on("keydown.enter", add_note)
            ui.button(icon="add", on_click=add_note).props("dense round color=primary").tooltip(
                "Ajouter la note")

        @ui.refreshable
        def render() -> None:
            notes = load()
            with ui.column().classes("gap-1 max-h-48 overflow-y-auto w-full"):
                if not notes:
                    ui.label("Aucune note").classes("text-grey-7 text-sm")
                for note in notes:
                    nid = note["note_id"]
                    with ui.row().classes("w-full items-center no-wrap gap-1"):
                        if state["editing"] == nid:
                            ui.label(fmt_date(note["date"]) + " —").classes("text-sm shrink-0")
                            field = ui.input(value=note["content"]).props(
                                "outlined dense autofocus").classes("grow")
                            field.on("keydown.enter", lambda _e, nid=nid, f=field: save(nid, f.value))
                            field.on("keydown.escape", lambda _e: stop_edit())
                            ui.button(icon="check", on_click=lambda nid=nid, f=field: save(nid, f.value)
                                      ).props("flat dense round size=sm color=primary").tooltip("Enregistrer")
                            ui.button(icon="close", on_click=stop_edit).props(
                                "flat dense round size=sm").tooltip("Annuler")
                        else:
                            ui.label(f"{fmt_date(note['date'])} — {note['content']}").classes(
                                "text-sm grow min-w-0 whitespace-pre-line")
                            ui.button(icon="edit", on_click=lambda nid=nid: start_edit(nid)).props(
                                "flat dense round size=sm").tooltip("Modifier la note")
                            ui.button(icon="delete", on_click=lambda nid=nid: ask_delete(nid)).props(
                                "flat dense round size=sm color=negative").tooltip("Supprimer la note")

        render()


# ---------------------------------------------------------------- sécurité
def secured(fn):
    """Protège une page par mot de passe (Paramètres → User ; désactivable)."""
    def wrapper():
        if auth.required() and app.storage.user.get("auth") != auth.fingerprint():
            return login_page()
        return fn()
    wrapper.__name__ = fn.__name__
    return wrapper


def login_page() -> None:
    def attempt():
        if auth.check(pwd.value or ""):
            app.storage.user["auth"] = auth.fingerprint()
            ui.navigate.reload()
        else:
            ui.notify("Mot de passe incorrect.", type="negative")

    with ui.card().classes("absolute-center w-80"):
        ui.label("🥕 MonBeauJardin").classes("text-2xl font-bold")
        pwd = ui.input("Mot de passe", password=True, password_toggle_button=True).props(
            "outlined autofocus").on("keydown.enter", attempt)
        ui.button("Entrer", on_click=attempt)


# ---------------------------------------------------------------- cadre de page
@contextmanager
def page_frame(active: str):
    """En-tête, panneau latéral (comme DBGarden) et raccourcis ; rend la zone de contenu."""
    store = appstate.STORE
    ui.add_css(CSS)
    ui.colors(primary="#2e7d32")

    def selected_tab(page: str) -> str:
        storage_key, field, default, tabs = NAV_TABS[page]
        saved = app.storage.user.get(storage_key)
        if field:
            saved = saved.get(field, default) if isinstance(saved, dict) else default
        valid_tabs = {value for value, _, _ in tabs}
        return saved if isinstance(saved, str) and saved in valid_tabs else default

    def navigate_to_tab(page: str, tab: str, route: str) -> None:
        storage_key, field, _, _ = NAV_TABS[page]
        if field:
            preferences = app.storage.user.get(storage_key, {})
            if not isinstance(preferences, dict):
                preferences = {}
            preferences = dict(preferences)
            preferences[field] = tab
            app.storage.user[storage_key] = preferences
        else:
            app.storage.user[storage_key] = tab
        if page == active:
            ui.navigate.reload()
        else:
            ui.navigate.to(route)

    with ui.left_drawer(value=True, bordered=False).props("width=230 breakpoint=800").classes(
            "no-print nav-drawer p-2") as drawer:
        with ui.column().classes("w-full gap-0"):
            for index, (key, label, icon, route, _) in enumerate(NAV):
                if index:
                    ui.separator().classes("nav-separator")
                b = ui.button(label, icon=icon, on_click=lambda r=route: ui.navigate.to(r))
                b.props("flat no-caps align=left").classes("w-full nav-item")
                b.style("color: #26332B !important")
                if key == active:
                    b.classes("nav-item-active").style("color: #3F6444 !important")
                if key in NAV_TABS:
                    current_tab = selected_tab(key)
                    for tab, tab_label, _icon in NAV_TABS[key][3]:
                        child = ui.button(
                            tab_label,
                            on_click=lambda page=key, value=tab, target=route:
                            navigate_to_tab(page, value, target))
                        child.props("flat no-caps align=left dense").classes(
                            "w-full nav-item nav-sub")
                        child.style("color: #58645C !important")
                        if key == "taches":
                            child.mark(f"tasks-tab-{tab}")
                        elif key == "plan":
                            child.mark(f"plan-tab-{tab}")
                        elif key == "analyses":
                            child.mark(f"analyses-cumul-subtab-{tab}")
                        if key == active and tab == current_tab:
                            child.classes("nav-item-active").style("color: #3F6444 !important")
        ui.space()
        with ui.column().classes("w-full gap-0"):
            if store.status:
                ui.badge("lecture seule" if store.available else "non sélectionnée",
                         color="orange" if store.available else "red")
            b = ui.button("Paramètres", icon="settings", on_click=lambda: ui.navigate.to("/parametres"))
            b.props("flat no-caps align=left").classes("w-full nav-item")
            b.style("color: #26332B !important")
            if active == "parametres":
                b.classes("nav-item-active").style("color: #3F6444 !important")
            about_btn = ui.button("À propos", icon="info", on_click=about)
            about_btn.props("flat no-caps align=left").classes("w-full nav-item")
            about_btn.style("color: #26332B !important")

    with ui.header().classes("items-center bg-green-9 no-print"):
        ui.button(icon="menu", on_click=drawer.toggle).props("flat round color=white")
        ui.label("🥕 MonBeauJardin").classes("text-lg font-bold")
        ui.label("saisie et suivi").classes("text-sm opacity-70")

    def on_key(e: events.KeyEventArguments) -> None:
        if not e.action.keydown or not (e.modifiers.ctrl or e.modifiers.alt):
            return
        n = e.key.number
        if n == 0:
            ui.navigate.to("/parametres")
        elif n and 1 <= n <= len(NAV):
            ui.navigate.to(NAV[n - 1][3])
    ui.keyboard(on_key=on_key, ignore=[])

    with ui.column().classes("w-full max-w-[1400px] mx-auto gap-3") as content:
        if store.available and store.status:
            ui.label(store.status).classes("w-full p-2 rounded bg-orange-1 text-orange-9 no-print")
        yield content


def about() -> None:
    with ui.dialog() as dlg, ui.card().classes("w-96"):
        ui.label("MonBeauJardin – saisie et suivi").classes("text-xl font-bold")
        ui.label(f"Version {APP_VERSION} · {datetime.now().year}").classes("text-sm text-grey-7")
        ui.markdown(
            "Application de gestion de potager : planifie les cultures, suis les tâches et "
            "les récoltes, et analyse tes résultats.\n\n"
            "- **Plan de culture** : séries, dates calculées, quantités\n"
            "- **Tâches** : liste et calendrier, avec notes\n"
            "- **Parcellaire et assolement** : plan des planches, rotations\n"
            "- **Récoltes** : saisie et suivi des quantités\n"
            "- **Analyses** : cumuls, financier, rendement au m², évolution\n"
            "- **Prix du marché** bio, comparés à tes prix de vente\n\n"
            "📚 [Documentation utilisateur](https://github.com/xcs400/MonBeauJardin/blob/main/docs/index.md)\n\n"
            "Logiciel libre sous licence "
            "[GPL-3.0](https://github.com/xcs400/MonBeauJardin/blob/main/LICENSE).")
        ui.button("Fermer", on_click=dlg.close).props("flat")
    dlg.on("hide", dlg.delete)
    dlg.open()


def require_db() -> bool:
    """Affiche un message d'accueil et retourne False si aucune base n'est utilisable."""
    if appstate.STORE.available:
        return True
    with ui.card().classes("p-6 items-start"):
        ui.label("Aucune base DBGarden sélectionnée").classes("text-xl font-bold")
        ui.label("Indique l'emplacement de ton fichier DBGarden dans les paramètres.")
        ui.button("Ouvrir les paramètres", icon="settings",
                  on_click=lambda: ui.navigate.to("/parametres"))
    return False
