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

from nicegui import app, ui

import appstate
import config
import views_analyses
import views_parametres
import views_recoltes
import views_plan
import views_parcellaire
from ui_kit import PASSWORD, page_frame, placeholder, require_db, secured

from variety_images import IMAGE_DIR

appstate.init()
app.add_static_files("/illustrations_potager", str(IMAGE_DIR))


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


@ui.page("/plan")
@secured
def plan() -> None:
    views_plan.render()


@ui.page("/parcellaire")
@secured
def parcellaire() -> None:
    views_parcellaire.render()


PLACEHOLDERS = {
    "taches": ("Calendrier des tâches", "phase 4", [
        "Vue par semaine : à faire / faites / en retard",
        "Itinéraires (groupes de tâches) applicables à plusieurs séries"]),
    "semences": ("Semences et plants", "phase 5", [
        "Listes à commander générées depuis le plan de culture, impression"]),
}


def _placeholder_page(key: str) -> None:
    title, phase, items = PLACEHOLDERS[key]
    with page_frame(key):
        if require_db():
            placeholder(title, phase, items)


for _key, _route in (("taches", "/taches"),
                     ("semences", "/semences")):
    ui.page(_route)(secured(lambda k=_key: _placeholder_page(k)))


@ui.page("/analyses")
@secured
def analyses() -> None:
    views_analyses.render()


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
    ui.run(title="MonBeauJardin", language="fr", host="0.0.0.0" if args.lan else "127.0.0.1",
           port=args.port, reload=False, show=not args.no_browser, native=args.native,
           storage_secret=cfg["secret"], favicon="🥕")


if __name__ in {"__main__", "__mp_main__"}:
    main()
