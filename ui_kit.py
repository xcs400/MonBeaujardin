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
    ("semences", "Semences et plants", "spa", "/semences", "5"),
    ("analyses", "Analyses", "insights", "/analyses", "6"),
]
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

    with ui.left_drawer(value=True, bordered=True).props("width=250 breakpoint=800").classes(
            "no-print p-2") as drawer:
        with ui.column().classes("w-full gap-1"):
            for key, label, icon, route, _ in NAV:
                b = ui.button(label, icon=icon, on_click=lambda r=route: ui.navigate.to(r))
                b.props("flat no-caps align=left").classes("w-full")
                if key == active:
                    b.classes("bg-green-1 text-green-9")
        ui.space()
        ui.separator()
        with ui.column().classes("w-full gap-1 pt-2"):
            ui.label("Base de données").classes("text-xs text-grey-7")
            name = store.path.name if store.path else "— aucune —"
            with ui.row().classes("items-center gap-1"):
                ui.icon("storage", size="sm")
                ui.label(name).classes("font-medium break-all").tooltip(str(store.path or ""))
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
            "Raccourcis : **Ctrl** ou **Alt** + 1 à 6 (vues), + 0 (paramètres).")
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


def placeholder(title: str, phase: str, items: list[str]) -> None:
    ui.label(title).classes("text-2xl font-bold")
    with ui.card().classes("p-4 max-w-2xl"):
        ui.label(f"Module prévu en {phase}").classes("text-lg")
        for it in items:
            ui.label("• " + it)
