
"""Plan interactif des parcelles MonBeauJardin.

Les données métier restent dans SQLite.
Les positions, orientations et allées sont enregistrées dans
plan_parcelles.json.

Aucune modification du schéma SQLite.
"""

from __future__ import annotations

import json
import math
import secrets
import sqlite3
from pathlib import Path
from typing import Any

from fastapi import Request
from nicegui import app, ui

from ui_kit import page_frame

import html
import json
import secrets
import sqlite3

DB_PATH = Path(__file__).resolve().with_name("dbgarden.db")
JSON_PATH = Path(__file__).resolve().with_name("plan_parcelles.json")
API_PATH = "/api/plan-parcelles/save"

_API_REGISTERED = False
_PAGE_TOKENS: set[str] = set()


# ============================================================
# SQLITE
# ============================================================

def connect_db():
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def get_locations():
    with connect_db() as db:
        return db.execute("""
            SELECT location_id, name, bed_length, bed_width,
                   path_width, surface, parent_id, greenhouse
            FROM location
            ORDER BY location_id
        """).fetchall()


def create_location(name, length, width, parent_id=None):
    with connect_db() as db:
        cursor = db.execute("""
            INSERT INTO location
                (name, bed_length, bed_width, parent_id)
            VALUES (?, ?, ?, ?)
        """, (name, length, width, parent_id))
        return cursor.lastrowid


def update_location(location_id, name, length, width):
    with connect_db() as db:
        db.execute("""
            UPDATE location
            SET name = ?, bed_length = ?, bed_width = ?
            WHERE location_id = ?
        """, (name, length, width, location_id))


def delete_location(location_id):
    with connect_db() as db:
        db.execute(
            "DELETE FROM location WHERE location_id = ?",
            (location_id,),
        )


# ============================================================
# JSON
# ============================================================

def empty_json():
    return {
        "version": 3,
        "parcelles": {},
    }


def load_json():
    if not JSON_PATH.exists():
        data = empty_json()
        save_json(data)
        return data

    try:
        data = json.loads(JSON_PATH.read_text(encoding="utf-8"))

        if not isinstance(data, dict):
            raise ValueError("Format JSON incorrect.")

        data.setdefault("version", 3)
        data.setdefault("parcelles", {})

        return data

    except (OSError, json.JSONDecodeError, ValueError) as exc:
        raise RuntimeError(
            f"Impossible de lire {JSON_PATH.name} : {exc}"
        ) from exc


def save_json(data):
    temporary = JSON_PATH.with_suffix(".tmp")

    temporary.write_text(
        json.dumps(data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    temporary.replace(JSON_PATH)


def get_plot_data(data, plot_id):
    plots = data.setdefault("parcelles", {})
    plot = plots.setdefault(str(plot_id), {})
    plot.setdefault("elements", [])
    return plot


def coordinate(value, default=0.0):
    """Position en mètres ; elle peut être négative (hors de la parcelle)."""
    try:
        result = float(value)
    except (TypeError, ValueError):
        return default
    return result if math.isfinite(result) else default


def positive_number(value, default=0.0):
    try:
        result = float(value)
        return result if result > 0 else default
    except (TypeError, ValueError):
        return default


# ============================================================
# GEOMETRIE
# ============================================================

def overlaps(a, b):
    epsilon = 0.001

    return not (
        a["x"] + a["w"] <= b["x"] + epsilon
        or b["x"] + b["w"] <= a["x"] + epsilon
        or a["y"] + a["h"] <= b["y"] + epsilon
        or b["y"] + b["h"] <= a["y"] + epsilon
    )


def find_free_position(w, h, placed, length, width):
    """Recherche une position libre avec une précision de 10 cm."""

    step = 0.1

    if w > length or h > width:
        return None

    y = 0.0

    while y + h <= width + 0.001:
        x = 0.0

        while x + w <= length + 0.001:
            candidate = {
                "x": round(x, 2),
                "y": round(y, 2),
                "w": round(w, 2),
                "h": round(h, 2),
            }

            if not any(overlaps(candidate, other) for other in placed):
                return candidate

            x = round(x + step, 2)

        y = round(y + step, 2)

    return None


# ============================================================
# PREPARATION DES PLANCHES ET ALLEES
# ============================================================

def prepare_elements(plot, children, plot_data):
    length = positive_number(plot["bed_length"])
    width = positive_number(plot["bed_width"])

    stored = plot_data.get("elements", [])

    existing = {
        str(item.get("id")): item
        for item in stored
        if isinstance(item, dict)
    }

    result = []
    placed = []

    # Les allées existantes sont conservées, même hors parcelle ou superposées.
    for old in stored:
        if not isinstance(old, dict):
            continue

        if old.get("type") != "aisle":
            continue

        try:
            aisle = {
                "id": str(old["id"]),
                "type": "aisle",
                "name": str(old.get("name", "Allée")),
                "x": float(old["x"]),
                "y": float(old["y"]),
                "w": float(old["w"]),
                "h": float(old["h"]),
                "orientation": "horizontal",
            }
        except (KeyError, TypeError, ValueError):
            continue

        if aisle["w"] > 0 and aisle["h"] > 0:
            placed.append(aisle)
            result.append(aisle)

    # Les planches sont ensuite placées.
    for child in children:
        element_id = str(child["location_id"])

        bed_length = positive_number(child["bed_length"])
        bed_width = positive_number(child["bed_width"])

        if not bed_length or not bed_width:
            continue

        old = existing.get(element_id, {})
        orientation = old.get("orientation", "horizontal")

        if orientation not in ("horizontal", "vertical"):
            orientation = "horizontal"

        if orientation == "horizontal":
            dimensions = [
                (bed_length, bed_width, "horizontal"),
                (bed_width, bed_length, "vertical"),
            ]
        else:
            dimensions = [
                (bed_width, bed_length, "vertical"),
                (bed_length, bed_width, "horizontal"),
            ]

        w, h, _ = dimensions[0]

        element = {
            "id": element_id,
            "type": "bed",
            "name": child["name"],
            "x": coordinate(old.get("x")),
            "y": coordinate(old.get("y")),
            "w": w,
            "h": h,
            "orientation": orientation,
        }

        # Une planche jamais placée prend le premier emplacement libre ;
        # à défaut elle reste en (0, 0) et sera signalée en rouge.
        if "x" not in old or "y" not in old:
            for w, h, new_orientation in dimensions:
                position = find_free_position(w, h, placed, length, width)

                if position is not None:
                    element.update(position)
                    element["orientation"] = new_orientation
                    break

        placed.append(element)
        result.append(element)

    return result


# ============================================================
# API DE SAUVEGARDE
# ============================================================

async def save_plan_api(request: Request):
    try:
        payload = await request.json()

        token = payload.get("token")

        if not isinstance(token, str) or token not in _PAGE_TOKENS:
            return {
                "ok": False,
                "error": "Session non autorisée.",
            }

        plot_id = int(payload["plot_id"])
        elements = payload["elements"]

        with connect_db() as db:
            plot = db.execute("""
                SELECT bed_length, bed_width
                FROM location
                WHERE location_id = ?
                  AND parent_id IS NULL
            """, (plot_id,)).fetchone()

            children = db.execute("""
                SELECT location_id
                FROM location
                WHERE parent_id = ?
            """, (plot_id,)).fetchall()

        if plot is None:
            return {
                "ok": False,
                "error": "Parcelle introuvable.",
            }

        length = positive_number(plot["bed_length"])
        width = positive_number(plot["bed_width"])

        if not length or not width:
            return {
                "ok": False,
                "error": "Dimensions de parcelle incorrectes.",
            }

        if not isinstance(elements, list):
            return {
                "ok": False,
                "error": "Liste d'éléments incorrecte.",
            }

        valid_bed_ids = {
            str(row["location_id"]) for row in children
        }

        clean = []

        for element in elements:
            if not isinstance(element, dict):
                return {
                    "ok": False,
                    "error": "Élément incorrect.",
                }

            kind = element.get("type")
            element_id = str(element.get("id", ""))

            if kind not in ("bed", "aisle"):
                return {
                    "ok": False,
                    "error": "Type d'élément invalide.",
                }

            if kind == "bed" and element_id not in valid_bed_ids:
                return {
                    "ok": False,
                    "error": "Sous-parcelle inconnue.",
                }

            try:
                item = {
                    "id": element_id,
                    "type": kind,
                    "name": str(element.get("name", ""))[:100],
                    "x": round(float(element["x"]), 2),
                    "y": round(float(element["y"]), 2),
                    "w": round(float(element["w"]), 2),
                    "h": round(float(element["h"]), 2),
                    "orientation": (
                        element.get("orientation", "horizontal")
                        if kind == "bed"
                        else "horizontal"
                    ),
                }
            except (KeyError, TypeError, ValueError):
                return {
                    "ok": False,
                    "error": "Dimensions invalides.",
                }

            if item["w"] <= 0 or item["h"] <= 0:
                return {
                    "ok": False,
                    "error": "Dimensions nulles ou négatives.",
                }

            if not all(math.isfinite(item[k]) for k in ("x", "y", "w", "h")):
                return {
                    "ok": False,
                    "error": "Dimensions invalides.",
                }

            clean.append(item)

        data = load_json()
        plot_data = get_plot_data(data, plot_id)
        plot_data["elements"] = clean

        save_json(data)

        return {"ok": True}

    except Exception as exc:
        return {
            "ok": False,
            "error": str(exc),
        }


def register_api():
    global _API_REGISTERED

    if _API_REGISTERED:
        return

    app.add_api_route(
        API_PATH,
        save_plan_api,
        methods=["POST"],
    )

    _API_REGISTERED = True


# ============================================================
# HTML DU PLAN
# ============================================================
def make_svg(plot, elements):
    length = positive_number(plot["bed_length"])
    width = positive_number(plot["bed_width"])
    plot_id = plot["location_id"]

    config = json.dumps(elements, ensure_ascii=False)

    # Les données JSON sont placées dans une div ordinaire.
    # html.escape protège le contenu sans introduire de balise script.
    config_html = html.escape(config)

    return f"""
<div class="garden-editor"
     data-plot-id="{plot_id}"
     data-length="{length}"
     data-width="{width}">

  <div class="garden-toolbar">
    <button class="garden-add">+ Ajouter une allée</button>
    <button class="garden-rotate" disabled>Tourner la planche</button>
    <button class="garden-delete" disabled>Supprimer l'allée</button>
    <span class="garden-status">Sélectionne un élément.</span>
  </div>

  <div class="garden-info">
    Parcelle : {length:g} × {width:g} m
    — Surface : {length * width:g} m²
  </div>

  <svg class="garden-svg"
       viewBox="0 0 {length} {width}"
       preserveAspectRatio="xMidYMid meet"
       xmlns="http://www.w3.org/2000/svg">

    <defs>
      <pattern id="grid-{plot_id}"
               width="0.5" height="0.5"
               patternUnits="userSpaceOnUse">
        <path d="M 0.5 0 L 0 0 0 0.5"
              fill="none"
              stroke="#b6c9aa"
              stroke-width="0.012"/>
      </pattern>
    </defs>

    <rect x="0" y="0" width="{length}" height="{width}"
          fill="#dcebd4"/>

    <rect x="0" y="0" width="{length}" height="{width}"
          fill="url(#grid-{plot_id})"/>

    <rect x="0" y="0" width="{length}" height="{width}"
          fill="none" stroke="#477b3d" stroke-width="3"
          vector-effect="non-scaling-stroke"/>

    <g class="garden-elements"></g>
  </svg>

  <div class="garden-legend">
    <span><i class="legend-bed"></i> Planche</span>
    <span><i class="legend-aisle"></i> Allée</span>
    <span><i class="legend-conflict"></i> Dépasse ou chevauche</span>
  </div>

  <div class="garden-data" hidden>{config_html}</div>
</div>
"""
# ============================================================
# JAVASCRIPT
# ============================================================

GARDEN_SCRIPT = r"""
<script>
(() => {
    const NS = 'http://www.w3.org/2000/svg';

    function svgElement(tag, attributes = {}) {
        const node = document.createElementNS(NS, tag);

        for (const [key, value] of Object.entries(attributes)) {
            node.setAttribute(key, value);
        }

        return node;
    }

    function overlap(a, b) {
        const e = 0.001;

        return !(
            a.x + a.w <= b.x + e ||
            b.x + b.w <= a.x + e ||
            a.y + a.h <= b.y + e ||
            b.y + b.h <= a.y + e
        );
    }

    
function initializeGardenEditors() {
    document.querySelectorAll('.garden-editor').forEach(editor => {

        if (editor.dataset.initialized === '1') return;
        editor.dataset.initialized = '1';

        const plotId = Number(editor.dataset.plotId);
        const length = Number(editor.dataset.length);
        const width = Number(editor.dataset.width);

        const svg = editor.querySelector('.garden-svg');
        const layer = editor.querySelector('.garden-elements');
        const status = editor.querySelector('.garden-status');

        const addButton = editor.querySelector('.garden-add');
        const rotateButton = editor.querySelector('.garden-rotate');
        const deleteButton = editor.querySelector('.garden-delete');

        const dataNode = editor.querySelector('.garden-data');
        let elements = JSON.parse(dataNode.textContent);

        let selectedId = null;
        let interaction = null;

        const token = window.__gardenPlanToken;

        function find(id) {
            return elements.find(
                item => String(item.id) === String(id)
            );
        }

        function point(event) {
            const p = svg.createSVGPoint();
            p.x = event.clientX;
            p.y = event.clientY;

            return p.matrixTransform(
                svg.getScreenCTM().inverse()
            );
        }

        function outside(item) {
            return item.x < -0.001 ||
                item.y < -0.001 ||
                item.x + item.w > length + 0.001 ||
                item.y + item.h > width + 0.001;
        }

        function conflicting(item) {
            return outside(item) || elements.some(other =>
                String(other.id) !== String(item.id) &&
                overlap(item, other)
            );
        }

        // Cadre la parcelle et tout ce qui en dépasse, pour que
        // rien ne devienne invisible ou impossible à rattraper.
        function fitView() {
            const margin = Math.max(length, width) * 0.05;
            const left = Math.min(0, ...elements.map(i => i.x)) - margin;
            const top = Math.min(0, ...elements.map(i => i.y)) - margin;
            const right = Math.max(
                length, ...elements.map(i => i.x + i.w)) + margin;
            const bottom = Math.max(
                width, ...elements.map(i => i.y + i.h)) + margin;

            svg.setAttribute(
                'viewBox',
                `${left} ${top} ${right - left} ${bottom - top}`
            );
        }

        function render() {
            layer.replaceChildren();

            // Pas de recadrage pendant un glissement.
            if (!interaction) fitView();

            // L'élément sélectionné est dessiné au-dessus des autres.
            const ordered = [...elements].sort((a, b) =>
                (String(a.id) === String(selectedId)) -
                (String(b.id) === String(selectedId))
            );

            ordered.forEach(item => {
                const selected =
                    String(item.id) === String(selectedId);

                const group = svgElement('g', {
                    class: 'garden-object',
                    'data-id': item.id,
                    transform: `translate(${item.x},${item.y})`
                });

                const isBed = item.type === 'bed';

                const rect = svgElement('rect', {
                    x: 0,
                    y: 0,
                    width: item.w,
                    height: item.h,
                    rx: 0.04,
                    fill: isBed
                        ? (item.orientation === 'vertical'
                            ? '#91c5e8' : '#a9d18e')
                        : '#c9c9c9',
                    stroke: selected ? '#172b4d' : '#53634d',
                    'stroke-width': selected ? 0.04 : 0.018
                });

                group.appendChild(rect);

                const label = svgElement('text', {
                    x: item.w / 2,
                    y: item.h / 2,
                    'text-anchor': 'middle',
                    'dominant-baseline': 'middle',
                    'font-size': Math.max(
                        0.12,
                        Math.min(item.w, item.h) * 0.17
                    ),
                    fill: '#203020'
                });

                label.textContent = item.name;
                group.appendChild(label);

                if (selected) {
                    group.appendChild(svgElement('rect', {
                        x: 0,
                        y: 0,
                        width: item.w,
                        height: item.h,
                        fill: 'none',
                        stroke: '#172b4d',
                        'stroke-width': 0.035,
                        'stroke-dasharray': '0.1 0.06'
                    }));

                    if (item.type === 'aisle') {
                        const size = Math.min(
                            0.25,
                            Math.min(item.w, item.h) * 0.25
                        );

                        group.appendChild(svgElement('rect', {
                            class: 'resize-handle',
                            x: item.w - size,
                            y: item.h - size,
                            width: size,
                            height: size
                        }));
                    }
                }

                layer.appendChild(group);
            });

            // Cadres rouges dessinés en dernier : ils restent visibles
            // même sous un autre élément.
            elements.filter(conflicting).forEach(item => {
                layer.appendChild(svgElement('rect', {
                    class: 'garden-conflict',
                    x: item.x,
                    y: item.y,
                    width: item.w,
                    height: item.h
                }));
            });

            const selected = find(selectedId);

            rotateButton.disabled =
                !selected || selected.type !== 'bed';

            deleteButton.disabled =
                !selected || selected.type !== 'aisle';
        }

        let saveTimer = null;

        function save() {
            clearTimeout(saveTimer);

            saveTimer = setTimeout(async () => {
                status.textContent = 'Enregistrement…';

                try {
                    const response = await fetch(
                        '/api/plan-parcelles/save',
                        {
                            method: 'POST',
                            headers: {
                                'Content-Type': 'application/json'
                            },
                            body: JSON.stringify({
                                token,
                                plot_id: plotId,
                                elements
                            })
                        }
                    );

                    const result = await response.json();

                    if (!result.ok) {
                        status.textContent =
                            'Erreur : ' + result.error;
                        return;
                    }

                    const count = elements.filter(conflicting).length;

                    status.textContent = count
                        ? `Plan enregistré. ${count} élément(s) encadré(s) en rouge.`
                        : 'Plan enregistré.';
                } catch (error) {
                    status.textContent =
                        'Erreur de sauvegarde : ' + error.message;
                }
            }, 300);
        }

        function select(id) {
            selectedId = id;
            const item = find(id);

            status.textContent = item
                ? item.name + ' sélectionné.'
                : 'Aucune sélection.';

            render();
        }

        svg.addEventListener('pointerdown', event => {
            const group = event.target.closest('.garden-object');

            if (!group) return;

            event.preventDefault();

            const id = group.dataset.id;
            const item = find(id);

            if (!item) return;

            select(id);

            const p = point(event);

            interaction = {
                id,
                mode: event.target.classList.contains(
                    'resize-handle'
                ) ? 'resize' : 'move',
                startX: p.x,
                startY: p.y,
                original: {...item},
                moved: false
            };

            svg.setPointerCapture(event.pointerId);
        });

        svg.addEventListener('pointermove', event => {
            if (!interaction) return;

            const p = point(event);
            const state = interaction;
            const item = find(state.id);

            if (!item) return;

            const dx = p.x - state.startX;
            const dy = p.y - state.startY;

            const candidate = {...state.original};

            if (state.mode === 'move') {
                candidate.x += dx;
                candidate.y += dy;
            } else {
                candidate.w += dx;
                candidate.h += dy;
            }

            if (state.mode === 'resize') {
                candidate.w = Math.max(0.1, candidate.w);
                candidate.h = Math.max(0.1, candidate.h);
            }

            Object.assign(item, candidate);
            state.moved = true;
            render();
        });

        function finishInteraction() {
            if (!interaction) return;

            const moved = interaction.moved;
            interaction = null;
            render();
            if (moved) save();
        }

        svg.addEventListener('pointerup', finishInteraction);
        svg.addEventListener('pointercancel', finishInteraction);

        rotateButton.addEventListener('click', () => {
            const item = find(selectedId);

            if (!item || item.type !== 'bed') return;

            const candidate = {
                ...item,
                w: item.h,
                h: item.w,
                orientation:
                    item.orientation === 'horizontal'
                    ? 'vertical' : 'horizontal'
            };

            Object.assign(item, candidate);
            render();
            save();
        });

        addButton.addEventListener('click', () => {
            const aisle = {
                // randomUUID n'existe pas en HTTP hors localhost.
                id: 'aisle-' + Date.now().toString(36) +
                    Math.random().toString(36).slice(2, 8),
                type: 'aisle',
                name: 'Allée',
                x: 0,
                y: 0,
                w: Math.min(1, length),
                h: Math.min(0.4, width),
                orientation: 'horizontal'
            };

            // Premier emplacement libre, sinon en (0, 0).
            let position = null;

            for (
                let y = 0;
                y + aisle.h <= width + 0.001 && !position;
                y = Math.round((y + 0.1) * 100) / 100
            ) {
                for (
                    let x = 0;
                    x + aisle.w <= length + 0.001;
                    x = Math.round((x + 0.1) * 100) / 100
                ) {
                    const candidate = {...aisle, x, y};

                    if (!elements.some(other => overlap(candidate, other))) {
                        position = {x, y};
                        break;
                    }
                }
            }

            if (position) Object.assign(aisle, position);
            elements.push(aisle);

            select(aisle.id);
            save();
        });

        deleteButton.addEventListener('click', () => {
            const item = find(selectedId);

            if (!item || item.type !== 'aisle') return;

            elements = elements.filter(
                element => String(element.id) !== String(selectedId)
            );

            selectedId = null;
            render();
            save();
        });

        render();
    });
}

// Initialise les éditeurs déjà présents.
initializeGardenEditors();

// Surveille les ajouts ultérieurs effectués par NiceGUI.
const gardenObserver = new MutationObserver(() => {
    initializeGardenEditors();
});

gardenObserver.observe(document.body, {
    childList: true,
    subtree: true
});
})();
</script>
"""
# ============================================================
# FORMULAIRES
# ============================================================

def location_dialog(refresh, location=None, parent_id=None):
    editing = location is not None

    with ui.dialog() as dialog, ui.card().classes("w-96"):
        ui.label(
            "Modifier une sous-parcelle"
            if editing else
            "Nouvelle sous-parcelle"
            if parent_id is not None else
            "Nouvelle parcelle"
        ).classes("text-h6")

        name = ui.input(
            "Nom",
            value=location["name"] if editing else "",
        ).classes("w-full")

        length = ui.number(
            "Longueur (m)",
            value=location["bed_length"] if editing else None,
            min=0,
        ).classes("w-full")

        width = ui.number(
            "Largeur (m)",
            value=location["bed_width"] if editing else None,
            min=0,
        ).classes("w-full")

        def save():
            title = (name.value or "").strip()

            if not title:
                ui.notify("Le nom est obligatoire.", type="warning")
                return

            try:
                l = float(length.value) if length.value else None
                w = float(width.value) if width.value else None

                if editing:
                    update_location(
                        location["location_id"], title, l, w
                    )
                else:
                    create_location(title, l, w, parent_id)

            except Exception as exc:
                ui.notify(str(exc), type="negative")
                return

            # Notification avant le rafraîchissement du conteneur.
            ui.notify("Enregistrement effectué.", type="positive")
            dialog.close()
            refresh()

        with ui.row().classes("w-full justify-end"):
            ui.button("Annuler", on_click=dialog.close).props("flat")
            ui.button("Enregistrer", on_click=save)

    dialog.open()


def confirm_delete(location, refresh, parent_id=None):
    with ui.dialog() as dialog, ui.card():
        ui.label(
            f"Supprimer « {location['name']} » ?"
        ).classes("text-h6")

        ui.label(
            "Cette opération supprime l'enregistrement SQLite."
        )

        def delete():
            try:
                delete_location(location["location_id"])

                data = load_json()

                if parent_id is None:
                    data.get("parcelles", {}).pop(
                        str(location["location_id"]), None
                    )
                else:
                    plot_data = get_plot_data(data, parent_id)

                    plot_data["elements"] = [
                        item
                        for item in plot_data["elements"]
                        if not (
                            item.get("type") == "bed"
                            and str(item.get("id"))
                            == str(location["location_id"])
                        )
                    ]

                save_json(data)

            except Exception as exc:
                ui.notify(str(exc), type="negative")
                return

            ui.notify("Suppression effectuée.", type="positive")
            dialog.close()
            refresh()

        with ui.row().classes("w-full justify-end"):
            ui.button("Annuler", on_click=dialog.close).props("flat")
            ui.button(
                "Supprimer",
                color="negative",
                on_click=delete,
            )

    dialog.open()


# ============================================================
# STYLE
# ============================================================

GARDEN_STYLE = """
<style>
.garden-editor {
    width: 100%;
    min-width: 0;
}

.garden-toolbar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
    margin: 10px 0;
}

.garden-toolbar button {
    border: 1px solid #888;
    border-radius: 5px;
    padding: 8px 12px;
    background: white;
    color: #222;
    cursor: pointer;
}

.garden-toolbar button:disabled {
    opacity: .4;
    cursor: not-allowed;
}

.garden-info {
    padding: 8px 0;
    font-weight: 600;
}

.garden-svg {
    display: block;
    width: 100%;
    height: auto;
    max-height: 75vh;
    background: #f3f3ee;
    border: 1px solid #ccc;
    touch-action: none;
    user-select: none;
}

.garden-object {
    cursor: grab;
}

.garden-object:active {
    cursor: grabbing;
}

.garden-conflict {
    fill: none;
    stroke: #d32f2f;
    stroke-width: 3px;
    vector-effect: non-scaling-stroke;
    pointer-events: none;
}

.legend-conflict {
    border: 2px solid #d32f2f !important;
}

.resize-handle {
    fill: #333;
    stroke: white;
    stroke-width: .025;
    cursor: nwse-resize;
}

.garden-svg text {
    pointer-events: none;
    font-family: Arial, sans-serif;
}

.garden-status {
    font-size: 13px;
}

.garden-legend {
    display: flex;
    gap: 18px;
    flex-wrap: wrap;
    padding: 12px 0;
    font-size: 13px;
}

.garden-legend i {
    display: inline-block;
    width: 15px;
    height: 12px;
    margin-right: 5px;
    border: 1px solid #53634d;
    vertical-align: middle;
}

.legend-bed {
    background: #a9d18e;
}

.legend-aisle {
    background: #c9c9c9;
}
</style>
"""


# ============================================================
# PAGE
# ============================================================

def render():
    global _PAGE_TOKENS

    register_api()

    try:
        load_json()
        get_locations()
    except Exception as exc:
        ui.label("Impossible de charger le plan.").classes(
            "text-h6 text-negative"
        )
        ui.label(str(exc))
        return

    token = secrets.token_urlsafe(32)
    _PAGE_TOKENS.add(token)

    # Évite une accumulation illimitée de jetons.
    if len(_PAGE_TOKENS) > 100:
        _PAGE_TOKENS = {token}

    with page_frame("parametres"):
        ui.button(
            "Retour aux paramètres",
            icon="arrow_back",
            on_click=lambda: ui.navigate.to("/parametres"),
        ).props("flat no-caps")
        root = ui.column().classes("w-full")

    def refresh():
        root.clear()

        try:
            locations = get_locations()
            data = load_json()
        except Exception as exc:
            with root:
                ui.label(str(exc)).classes("text-negative")
            return

        parents = [
            row for row in locations
            if row["parent_id"] is None
        ]

        children = [
            row for row in locations
            if row["parent_id"] is not None
        ]

        with root:
            with ui.row().classes(
                "w-full items-center justify-between"
            ):
                ui.label("Plan des parcelles").classes("text-h5")

                ui.button(
                    "Ajouter une parcelle",
                    icon="add",
                    on_click=lambda: location_dialog(refresh),
                )

            if not parents:
                ui.label("Aucune parcelle enregistrée.")
                return

            for plot in parents:
                plot_id = plot["location_id"]

                plot_children = [
                    child for child in children
                    if child["parent_id"] == plot_id
                ]

                plot_data = get_plot_data(data, plot_id)

                elements = prepare_elements(
                    plot,
                    plot_children,
                    plot_data,
                )

                # Enregistrement des positions calculées.
                plot_data["elements"] = elements
                save_json(data)

                with ui.card().classes("w-full"):
                    with ui.row().classes(
                        "w-full items-center justify-between"
                    ):
                        ui.label(plot["name"]).classes("text-h6")

                        with ui.row():
                            ui.button(
                                "Modifier",
                                icon="edit",
                                on_click=lambda p=plot:
                                    location_dialog(refresh, p),
                            ).props("outline")

                            ui.button(
                                "Ajouter une planche",
                                icon="add",
                                on_click=lambda p=plot:
                                    location_dialog(
                                        refresh,
                                        parent_id=p["location_id"],
                                    ),
                            ).props("outline")

                    plot_length = positive_number(plot["bed_length"])
                    plot_width = positive_number(plot["bed_width"])

                    if not plot_length or not plot_width:
                        ui.label(
                            "Renseigne la longueur et la largeur "
                            "de cette parcelle."
                        ).classes("text-warning")
                    else:
                        ui.html(
                            make_svg(plot, elements),
                            sanitize=False,
                        ).classes("w-full")

                    if plot_children:
                        with ui.expansion(
                            "Liste des sous-parcelles",
                            icon="list",
                        ).classes("w-full"):
                            for child in plot_children:
                                with ui.row().classes(
                                    "w-full items-center justify-between"
                                ):
                                    ui.label(
                                        f"{child['name']} — "
                                        f"{child['bed_length']} × "
                                        f"{child['bed_width']} m"
                                    )

                                    with ui.row():
                                        ui.button(
                                            icon="edit",
                                            on_click=lambda c=child:
                                                location_dialog(
                                                    refresh, c
                                                ),
                                        ).props("flat round")

                                        ui.button(
                                            icon="delete",
                                            color="negative",
                                            on_click=lambda c=child, p=plot_id:
                                                confirm_delete(
                                                    c, refresh, p
                                                ),
                                        ).props("flat round")

                    ui.button(
                        "Supprimer la parcelle",
                        icon="delete",
                        color="negative",
                        on_click=lambda p=plot:
                            confirm_delete(p, refresh),
                    ).props("outline")

    # Le style et le script sont ajoutés au document,
    # et non à l'intérieur d'un composant ui.html().
    ui.add_head_html(GARDEN_STYLE)

    refresh()

    ui.add_body_html(
        f"""
        <script>
        window.__gardenPlanToken = {json.dumps(token)};
        </script>
        """
    )

    ui.add_body_html(GARDEN_SCRIPT)


def register_api():
    global _API_REGISTERED

    if _API_REGISTERED:
        return

    app.add_api_route(
        API_PATH,
        save_plan_api,
        methods=["POST"],
    )

    _API_REGISTERED = True
