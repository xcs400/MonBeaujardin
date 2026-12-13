"""Éléments d'interface partagés : cadre de page, navigation, raccourcis, formats."""
from __future__ import annotations

import hmac
import os
from contextlib import contextmanager
from datetime import date, datetime

from nicegui import app, events, ui

import appstate

NAV = [  # clé, libellé, icône, route, raccourci
    ("plan", "Plan de culture", "view_timeline", "/plan", "1"),
    ("taches", "Calendrier des tâches", "task_alt", "/taches", "2"),
    ("parcellaire", "Parcellaire", "grid_view", "/parcellaire", "3"),
    ("recoltes", "Récoltes", "shopping_basket", "/recoltes", "4"),
    ("analyses", "Analyses", "insights", "/analyses", "5"),
]
NAV_TABS = {
    "plan": ("plan_filters", "tab", "calendrier",
             (("calendrier", "Série", "calendar_month"),
              ("tableur", "Tableur", "table_chart"))),
    "taches": ("tasks_tab", None, "liste",
               (("liste", "Liste", "view_list"),
                ("calendrier", "Calendrier", "calendar_month"))),
    "parcellaire": ("parcellaire_tab", None, "Parcellaire",
                    (("Parcellaire", "Parcellaire", "grid_view"),
                     ("Assolement", "Assolement", "yard"))),
    "recoltes": ("harvest_tab", None, "saisie",
                 (("saisie", "Saisie", "edit_note"),)),
    "analyses": ("analysis_tab", None, "prix",
                 (("prix", "Prix du marché", "storefront"),
                  ("cumul", "Cumul", "functions"))),
}
NAV_SUBTABS = {
    "analyses": ("analysis_cumul_subtab", (
        ("cumul", "Cumul", "summarize"),
        ("financier", "Financier", "payments"),
        ("rendement", "Rendement au m²", "square_foot"),
        ("evolution", "Évolution", "trending_up"),
    )),
}
PASSWORD = os.environ.get("QROP_UI_PASSWORD", "")

CSS = """
.q-table tbody tr { cursor: pointer; }
.cumul tbody tr { cursor: default; }
.cumul-total td { font-weight: 700; background: #c9ddb8 !important; color: #1b2a12; }
.cumul-sub td { font-weight: 700; background: #e8f0e3 !important; color: #1b2a12; }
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
    """Selon les réglages : « S41 » (avec < ou > si autre année) ou « 12/10 »."""
    if not iso:
        return ""
    d = datetime.strptime(iso[:10], "%Y-%m-%d").date()
    today = today or date.today()
    if appstate.CFG.get("date_display", "week") == "week":
        wk = f"S{d.isocalendar().week}"
        return ("<" if d.year < today.year else ">" if d.year > today.year else "") + wk
    return d.strftime("%d/%m") + (f"/{d.year}" if d.year != today.year else "")


def serie_label(r: dict) -> str:
    base = f"{r['crop']} — {r['variety']}"
    if appstate.CFG.get("show_supplier") and r.get("seed_company"):
        base += f" ({r['seed_company']})"
    return base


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


# ---------------------------------------------------------------- sécurité
def secured(fn):
    """Protège une page par mot de passe si QROP_UI_PASSWORD est défini."""
    def wrapper():
        if PASSWORD and not app.storage.user.get("auth"):
            return login_page()
        return fn()
    wrapper.__name__ = fn.__name__
    return wrapper


def login_page() -> None:
    def attempt():
        if hmac.compare_digest(pwd.value, PASSWORD):
            app.storage.user["auth"] = True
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
    """En-tête, panneau latéral (comme Qrop) et raccourcis ; rend la zone de contenu."""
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

    def navigate_to_subtab(page: str, tab: str, route: str) -> None:
        storage_key, _, _, _ = NAV_TABS[page]
        app.storage.user[storage_key] = "cumul"
        sub_storage_key, _ = NAV_SUBTABS[page]
        app.storage.user[sub_storage_key] = tab
        if page == active:
            ui.navigate.reload()
        else:
            ui.navigate.to(route)

    with ui.left_drawer(value=True, bordered=True).props("width=250 breakpoint=800").classes(
            "no-print p-2") as drawer:
        with ui.column().classes("w-full gap-1"):
            for key, label, icon, route, _ in NAV:
                b = ui.button(label, icon=icon, on_click=lambda r=route: ui.navigate.to(r))
                b.props("flat no-caps align=left").classes("w-full")
                if key == active:
                    b.classes("bg-green-1 text-green-9")
                if key in NAV_TABS:
                    current_tab = selected_tab(key)
                    for tab, tab_label, tab_icon in NAV_TABS[key][3]:
                        child = ui.button(
                            tab_label, icon=tab_icon,
                            on_click=lambda page=key, value=tab, target=route:
                            navigate_to_tab(page, value, target))
                        child.props("flat no-caps align=left dense").classes(
                            "w-full pl-8 text-sm text-black")
                        if key == "taches":
                            child.mark(f"tasks-tab-{tab}")
                        elif key == "plan":
                            child.mark(f"plan-tab-{tab}")
                        elif key == "recoltes":
                            child.mark(f"harvest-tab-{tab}")
                        elif key == "analyses":
                            child.mark(f"analysis-tab-{tab}")
                        if key == active and tab == current_tab:
                            child.classes("bg-green-1")
                    if key in NAV_SUBTABS and current_tab == "cumul":
                        sub_storage_key, subtabs = NAV_SUBTABS[key]
                        selected_subtab = app.storage.user.get(sub_storage_key, "cumul")
                        if selected_subtab not in {value for value, _, _ in subtabs}:
                            selected_subtab = "cumul"
                        for subtab, sub_label, sub_icon in subtabs:
                            child = ui.button(
                                sub_label, icon=sub_icon,
                                on_click=lambda page=key, value=subtab, target=route:
                                navigate_to_subtab(page, value, target))
                            child.props("flat no-caps align=left dense").classes(
                                "w-full pl-12 text-xs text-black")
                            child.mark(f"{key}-cumul-subtab-{subtab}")
                            if key == active and subtab == selected_subtab:
                                child.classes("bg-green-1")
        ui.space()
        ui.separator()
        with ui.column().classes("w-full gap-1 pt-2"):
            ui.label("Base de données").classes("text-xs text-grey-7")
            name = store.path.name if store.path else "— aucune —"
            with ui.row().classes("items-center gap-1"):
                ui.icon("storage", size="sm")
                ui.label(name).classes("font-medium break-all")
            if store.status:
                ui.badge("lecture seule" if store.available else "non sélectionnée",
                         color="orange" if store.available else "red")
            b = ui.button("Paramètres", icon="settings", on_click=lambda: ui.navigate.to("/parametres"))
            b.props("flat no-caps align=left").classes("w-full")
            if active == "parametres":
                b.classes("bg-green-1 text-green-9")
            ui.button("À propos", icon="info", on_click=about).props(
                "flat no-caps align=left").classes("w-full")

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
        ui.markdown(
            "Interface compatible avec les bases du logiciel libre "
            "portage et adaptation de [Qrop](https://qrop.frama.io/) (André Hoarau).\n\n"
            "Lit et écrit directement le fichier Qrop, sans modifier son schéma. "
            "Une sauvegarde est faite avant la première écriture de chaque session.\n\n"
            "Raccourcis : **Ctrl** ou **Alt** + 1 à 5 (vues), + 0 (paramètres).")
        ui.button("Fermer", on_click=dlg.close).props("flat")
    dlg.on("hide", dlg.delete)
    dlg.open()


def require_db() -> bool:
    """Affiche un message d'accueil et retourne False si aucune base n'est utilisable."""
    if appstate.STORE.available:
        return True
    with ui.card().classes("p-6 items-start"):
        ui.label("Aucune base Qrop sélectionnée").classes("text-xl font-bold")
        ui.label("Indique l'emplacement de ton fichier Qrop dans les paramètres.")
        ui.button("Ouvrir les paramètres", icon="settings",
                  on_click=lambda: ui.navigate.to("/parametres"))
    return False
