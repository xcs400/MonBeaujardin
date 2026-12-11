"""Qrop – saisie et suivi : point d'entrée.

    python main.py                 # navigateur local, http://localhost:8080
    python main.py --native        # fenêtre dédiée (nécessite pywebview)
    python main.py --lan           # accessible depuis une tablette du réseau local
                                   # (exige QROP_UI_PASSWORD)
"""
from __future__ import annotations

import argparse
import os
import secrets
import sys

from nicegui import ui

import appstate
import config
import views_parametres
import views_recoltes
from ui_kit import PASSWORD, page_frame, placeholder, require_db, secured

appstate.init()


@ui.page("/")
def index() -> None:
    ui.navigate.to("/recoltes")


@ui.page("/recoltes")
@secured
def recoltes() -> None:
    views_recoltes.render()


@ui.page("/parametres")
@secured
def parametres() -> None:
    views_parametres.render()


PLACEHOLDERS = {
    "plan": ("Plan de culture", "phase 2", [
        "Tableau des séries avec diagramme semis → plantation → récolte",
        "Dialogue d'ajout et d'édition de séries (successions, durées, semences, rendement, prix)",
        "Notes et photos, import/export CSV, duplication vers une autre année"]),
    "taches": ("Calendrier des tâches", "phase 4", [
        "Vue par semaine : à faire / faites / en retard",
        "Itinéraires (groupes de tâches) applicables à plusieurs séries"]),
    "parcellaire": ("Parcellaire et assolement", "phase 3", [
        "Hiérarchie libre d'emplacements, affectation des séries",
        "Alertes de rotation selon l'intervalle de la famille"]),
    "semences": ("Semences et plants", "phase 5", [
        "Listes à commander générées depuis le plan de culture, impression"]),
}


def _placeholder_page(key: str) -> None:
    title, phase, items = PLACEHOLDERS[key]
    with page_frame(key):
        if require_db():
            placeholder(title, phase, items)


for _key, _route in (("plan", "/plan"), ("taches", "/taches"),
                     ("parcellaire", "/parcellaire"), ("semences", "/semences")):
    ui.page(_route)(secured(lambda k=_key: _placeholder_page(k)))


@ui.page("/analyses")
@secured
def analyses() -> None:
    with page_frame("analyses"):
        ui.label("Analyses").classes("text-2xl font-bold")
        with ui.card().classes("p-4 max-w-2xl"):
            ui.label("Récoltes par catégorie, financier, rendement au m² et prix du marché bio.")
            ui.label("Pour l'instant, ces tableaux de bord se lancent à part :")
            ui.code("streamlit run app.py", language="bash")
            ui.label("Intégration dans cette interface prévue en phase 5.").classes("text-grey-7")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--lan", action="store_true", help="écouter sur le réseau local")
    ap.add_argument("--native", action="store_true", help="fenêtre dédiée (pywebview)")
    ap.add_argument("--no-browser", action="store_true")
    args, _ = ap.parse_known_args()
    if args.lan and not PASSWORD:
        sys.exit("Refus : --lan donne accès en écriture à ta base. Définis d'abord un mot de passe :\n"
                 "  Linux/macOS :  QROP_UI_PASSWORD=monmotdepasse python main.py --lan\n"
                 "  Windows     :  set QROP_UI_PASSWORD=monmotdepasse  puis  python main.py --lan")
    cfg = config.load()
    if not cfg["secret"]:
        cfg = config.update(secret=secrets.token_hex(24))
    ui.run(title="Qrop", language="fr", host="0.0.0.0" if args.lan else "127.0.0.1",
           port=args.port, reload=False, show=not args.no_browser, native=args.native,
           storage_secret=cfg["secret"], favicon="🥕")


if __name__ in {"__main__", "__mp_main__"}:
    main()
