
"""Plan interactif des parcelles, par année (données dans la base principale : parcel_store)."""

from __future__ import annotations

import json
import math
import secrets
from datetime import date
from typing import Any

from fastapi import Request
from nicegui import app, ui

from monbeaujardin.core import appstate

import html
import json
import secrets

API_PATH = "/api/plan-parcelles/save"

_API_REGISTERED = False
_PAGE_TOKENS: set[str] = set()


# ============================================================
# SQLITE
# ============================================================

def get_locations(year):
    return appstate.STORE.location_rows(year)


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
# VUE D'ENSEMBLE
# ============================================================

def drawable(items):
    """Éléments qu'on peut dessiner : une largeur et une hauteur sont indispensables (``load_layout`` ne les donne
    pas pour les planches, qui viennent de leurs dimensions : voir ``prepare_elements``)."""
    return [i for i in items if isinstance(i, dict) and positive_number(i.get("w")) and positive_number(i.get("h"))]


def prepare_global(parents, data, elements_by_plot=None):
    """Parcelles de la vue d'ensemble ; les nouvelles sont alignées en dessous.

    ``elements_by_plot`` : {id de parcelle: éléments de ``prepare_elements``}, les mêmes planches et allées que
    dans l'éditeur de la parcelle. Sans eux, seuls les éléments déjà dimensionnés (les allées) sont dessinés.
    """
    result, new = [], []

    for plot in parents:
        length = positive_number(plot["bed_length"])
        width = positive_number(plot["bed_width"])

        if not length or not width:
            continue

        plot_data = get_plot_data(data, plot["location_id"])
        children = (elements_by_plot or {}).get(plot["location_id"])
        item = {
            "id": str(plot["location_id"]), "type": "plot", "name": plot["name"],
            "w": length, "h": width,
            "children": drawable(plot_data["elements"] if children is None else children),
        }
        position = plot_data.get("global")

        if position:
            item.update(x=coordinate(position.get("x")), y=coordinate(position.get("y")))
            result.append(item)
        else:
            new.append(item)

    x = 0.0
    y = max((i["y"] + i["h"] + 1 for i in result), default=0.0)

    for item in new:
        item.update(x=round(x, 2), y=round(y, 2))
        x += item["w"] + 1
        result.append(item)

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

        year = int(payload["year"])
        elements = payload["elements"]

        if payload.get("plot_id") == "global":
            appstate.STORE.save_layout(year, None, [
                {"id": int(e["id"]), "x": round(coordinate(e["x"]), 2),
                 "y": round(coordinate(e["y"]), 2)} for e in elements])
            return {"ok": True}

        plot_id = int(payload["plot_id"])
        locations = get_locations(year)
        plot = next((r for r in locations if r["location_id"] == plot_id
                     and r["parent_id"] is None), None)
        children = [r for r in locations if r["parent_id"] == plot_id]

        if plot is None:
            return {"ok": False, "error": "Parcelle introuvable."}

        if not positive_number(plot["bed_length"]) or not positive_number(plot["bed_width"]):
            return {"ok": False, "error": "Dimensions de parcelle incorrectes."}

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

        appstate.STORE.save_layout(year, plot_id, clean)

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
def make_svg(plot, elements, ref, mode="plot", year=0):
    """Plan d'une parcelle, ou vue d'ensemble (mode "global").

    `ref` est la longueur (m) qui occupe toute la largeur de l'écran :
    commune à toutes les parcelles, elle garantit une échelle unique.
    """
    length = positive_number(plot["bed_length"])
    width = positive_number(plot["bed_width"])
    plot_id = plot["location_id"]
    is_plot = mode == "plot"
    config_html = html.escape(json.dumps(elements, ensure_ascii=False))

    aisle_buttons = """
    <button class="garden-add">+ Ajouter une allée</button>
    <button class="garden-rotate" disabled>Tourner la planche</button>
    <button class="garden-copy" disabled>Copier l'allée</button>
    <button class="garden-paste" disabled>Coller</button>
    <button class="garden-delete" disabled>Supprimer l'allée</button>""" if is_plot else ""

    fields = "".join(
        f'<label>{label} <input type="number" step="0.05" data-field="{key}" disabled> m</label>'
        for key, label in (("x", "X"), ("y", "Y"), ("w", "Longueur"), ("h", "Largeur"))
    )
    title = (
        f"Parcelle : {length:g} × {width:g} m — Surface : {length * width:g} m²"
        if is_plot else "Glisse les parcelles pour les placer les unes par rapport aux autres."
    )
    border = f"""
    <rect width="{length}" height="{width}" fill="#dcebd4"/>
    <rect class="garden-fine" width="{length}" height="{width}" fill="url(#fine-{plot_id})"/>
    <rect width="{length}" height="{width}" fill="url(#grid-{plot_id})"/>
    <rect width="{length}" height="{width}" fill="none" stroke="#477b3d"
          stroke-width="3" vector-effect="non-scaling-stroke"/>""" if is_plot else ""

    return f"""
<div class="garden-editor" data-mode="{mode}" data-plot-id="{plot_id}" data-year="{year}"
     data-length="{length}" data-width="{width}" data-ref="{ref}">
  <div class="garden-toolbar">{aisle_buttons}
    <button class="garden-zoom" data-factor="0.8">Zoom −</button>
    <button class="garden-zoom" data-factor="1.25">Zoom +</button>
    <span class="garden-status">Sélectionne un élément.</span>
  </div>
  <div class="garden-fields">{fields}</div>
  <div class="garden-info">{title}</div>
  <div class="garden-scroll">
    <svg class="garden-svg" xmlns="http://www.w3.org/2000/svg">
      <defs>
        <pattern id="fine-{plot_id}" width="0.05" height="0.05" patternUnits="userSpaceOnUse">
          <path d="M 0.05 0 L 0 0 0 0.05" fill="none" stroke="#c8d8be"/>
        </pattern>
        <pattern id="grid-{plot_id}" width="0.5" height="0.5" patternUnits="userSpaceOnUse">
          <path d="M 0.5 0 L 0 0 0 0.5" fill="none" stroke="#9fb892"/>
        </pattern>
      </defs>{border}
      <g class="garden-elements"></g>
    </svg>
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
    const STEP = 0.05;
    const cm = v => Math.round(v * 100) / 100;
    const snap = v => cm(Math.round(v / STEP) * STEP);
    const overlap = (a, b) => !(a.x + a.w <= b.x + .001 || b.x + b.w <= a.x + .001 ||
        a.y + a.h <= b.y + .001 || b.y + b.h <= a.y + .001);
    let zoom = 1;
    let clipboard = null;
    let active = null;

    function make(tag, attributes) {
        const node = document.createElementNS(NS, tag);
        for (const [k, v] of Object.entries(attributes)) node.setAttribute(k, v);
        return node;
    }

    function init(editor) {
        editor.dataset.initialized = '1';
        const isPlot = editor.dataset.mode === 'plot';
        const plotId = editor.dataset.plotId;
        const length = Number(editor.dataset.length);
        const width = Number(editor.dataset.width);
        const ref = Number(editor.dataset.ref);
        const q = s => editor.querySelector(s);
        const svg = q('.garden-svg');
        const layer = q('.garden-elements');
        const scroll = q('.garden-scroll');
        const status = q('.garden-status');
        const inputs = [...editor.querySelectorAll('[data-field]')];
        let elements = JSON.parse(q('.garden-data').textContent);
        let selectedId = null;
        let drag = null;
        let timer = null;
        let box = null;

        const find = id => elements.find(i => String(i.id) === String(id));
        const conflicting = item =>
            (isPlot && (item.x < -.001 || item.y < -.001 ||
                item.x + item.w > length + .001 || item.y + item.h > width + .001)) ||
            elements.some(o => o !== item && overlap(item, o));

        function fit() {
            const m = isPlot ? ref * .03 : ref * .05;
            const left = Math.min(0, ...elements.map(i => i.x)) - m;
            const top = Math.min(0, ...elements.map(i => i.y)) - m;
            const right = Math.max(length, ...elements.map(i => i.x + i.w)) + m;
            const bottom = Math.max(width, ...elements.map(i => i.y + i.h)) + m;
            box = {left, top, w: right - left, h: bottom - top};
            svg.setAttribute('viewBox', `${left} ${top} ${box.w} ${box.h}`);
            size();
        }

        // Même nombre de pixels par mètre dans toutes les parcelles.
        function size() {
            if (!box || !scroll.clientWidth) return;
            const ppm = scroll.clientWidth / (isPlot ? ref : Math.max(box.w, ref * 2)) * zoom;
            svg.style.width = `${box.w * ppm}px`;
            svg.style.height = `${box.h * ppm}px`;
            editor.querySelectorAll('pattern path').forEach(
                p => p.setAttribute('stroke-width', 1 / ppm));
            const fine = q('.garden-fine');
            if (fine) fine.style.display = STEP * ppm >= 5 ? '' : 'none';
        }

        function label(parent, x, y, w, h, text) {
            const t = make('text', {x: x + w / 2, y: y + h / 2,
                'text-anchor': 'middle', 'dominant-baseline': 'middle',
                'font-size': Math.min(h * .5, w / Math.max(4, text.length) * 1.4,
                    ref * .025)});
            t.textContent = text;
            parent.appendChild(t);
        }

        function render() {
            layer.replaceChildren();
            if (!drag) fit();
            const selected = find(selectedId);
            [...elements].sort((a, b) => (a === selected) - (b === selected))
                .forEach(item => {
                    const g = make('g', {class: 'garden-object', 'data-id': item.id,
                        transform: `translate(${item.x},${item.y})`});
                    g.appendChild(make('rect', {width: item.w, height: item.h,
                        fill: item.type === 'aisle' ? '#c9c9c9'
                            : item.type === 'plot' ? '#dcebd4'
                            : item.orientation === 'vertical' ? '#91c5e8' : '#a9d18e',
                        stroke: '#53634d', 'stroke-width': 1,
                        'vector-effect': 'non-scaling-stroke'}));
                    (item.children || []).filter(c => c.w > 0 && c.h > 0).forEach(c => g.appendChild(make('rect', {
                        x: c.x, y: c.y, width: c.w, height: c.h,
                        fill: c.type === 'aisle' ? '#c9c9c9' : '#a9d18e'})));
                    label(g, 0, 0, item.w, item.h, item.name);
                    if (item === selected) {
                        g.appendChild(make('rect', {class: 'garden-selected',
                            width: item.w, height: item.h}));
                        if (item.type === 'aisle') {
                            const d = Math.min(.25, item.w / 3, item.h / 3);
                            g.appendChild(make('rect', {class: 'resize-handle',
                                x: item.w - d, y: item.h - d, width: d, height: d}));
                        }
                    }
                    layer.appendChild(g);
                });
            elements.filter(conflicting).forEach(i => layer.appendChild(make('rect',
                {class: 'garden-conflict', x: i.x, y: i.y, width: i.w, height: i.h})));

            inputs.forEach(input => {
                const key = input.dataset.field;
                input.disabled = !selected || (
                    (key === 'w' || key === 'h') && selected.type !== 'aisle');
                if (document.activeElement !== input || drag)
                    input.value = selected ? selected[key].toFixed(2) : '';
            });
            if (isPlot) {
                q('.garden-rotate').disabled = selected?.type !== 'bed';
                q('.garden-copy').disabled = selected?.type !== 'aisle';
                q('.garden-delete').disabled = selected?.type !== 'aisle';
                q('.garden-paste').disabled = !clipboard;
            }
        }

        function save() {
            clearTimeout(timer);
            if (isPlot) window.dispatchEvent(new CustomEvent('garden-changed',
                {detail: {plotId, elements}}));
            timer = setTimeout(async () => {
                try {
                    const response = await fetch('/api/plan-parcelles/save', {
                        method: 'POST',
                        headers: {'Content-Type': 'application/json'},
                        body: JSON.stringify({token: window.__gardenPlanToken,
                            year: Number(editor.dataset.year),
                            plot_id: isPlot ? Number(plotId) : 'global', elements})
                    });
                    const result = await response.json();
                    status.textContent = result.ok ? 'Plan enregistré.'
                        : 'Erreur : ' + result.error;
                } catch (error) {
                    status.textContent = 'Erreur de sauvegarde : ' + error.message;
                }
            }, 300);
        }

        function changed() { render(); save(); }

        function point(event) {
            const p = svg.createSVGPoint();
            p.x = event.clientX;
            p.y = event.clientY;
            return p.matrixTransform(svg.getScreenCTM().inverse());
        }

        svg.addEventListener('pointerdown', event => {
            active = api;
            const g = event.target.closest('.garden-object');
            if (!g) return;
            event.preventDefault();
            document.activeElement?.blur();
            selectedId = g.dataset.id;
            const p = point(event);
            drag = {p, original: {...find(selectedId)}, moved: false,
                resize: event.target.classList.contains('resize-handle')};
            svg.setPointerCapture(event.pointerId);
            status.textContent = drag.original.name + ' sélectionné.';
            render();
        });

        svg.addEventListener('pointermove', event => {
            if (!drag) return;
            const p = point(event);
            const dx = p.x - drag.p.x, dy = p.y - drag.p.y;
            if (!drag.moved && Math.hypot(dx, dy) < STEP / 2) return;
            drag.moved = true;
            const item = find(selectedId), o = drag.original;
            if (drag.resize) {
                item.w = Math.max(STEP, snap(o.w + dx));
                item.h = Math.max(STEP, snap(o.h + dy));
            } else {
                item.x = snap(o.x + dx);
                item.y = snap(o.y + dy);
            }
            status.textContent = `${item.name} : X ${item.x.toFixed(2)} m, `
                + `Y ${item.y.toFixed(2)} m`;
            render();
        });

        function finish() {
            if (!drag) return;
            const moved = drag.moved;
            drag = null;
            render();
            if (moved) save();
        }
        svg.addEventListener('pointerup', finish);
        svg.addEventListener('pointercancel', finish);

        inputs.forEach(input => input.addEventListener('change', () => {
            const item = find(selectedId), key = input.dataset.field;
            let value = cm(Number(input.value.replace(',', '.')));
            if (!item || input.value === '' || !Number.isFinite(value)) return;
            if (key === 'w' || key === 'h') value = Math.max(.01, value);
            item[key] = value;
            changed();
        }));

        function addAisle(source) {
            const aisle = {...source, type: 'aisle', orientation: 'horizontal',
                id: 'aisle-' + Date.now().toString(36) +
                    Math.random().toString(36).slice(2, 8)};
            elements.push(aisle);
            selectedId = aisle.id;
            changed();
        }

        const api = {
            editor,
            copy() {
                const item = find(selectedId);
                if (item?.type !== 'aisle') return false;
                clipboard = {...item};
                status.textContent = 'Allée copiée.';
                window.dispatchEvent(new Event('garden-copied'));
                return true;
            },
            paste() {
                if (!isPlot || !clipboard) return false;
                let {x, y} = clipboard;
                while (elements.some(e => e.x === x && e.y === y)) {
                    x = cm(x + .2);
                    y = cm(y + .2);
                }
                addAisle({...clipboard, x, y});
                return true;
            }
        };

        editor.querySelectorAll('.garden-zoom').forEach(b =>
            b.addEventListener('click', () => {
                zoom = Math.min(8, Math.max(.4, zoom * Number(b.dataset.factor)));
                window.dispatchEvent(new Event('garden-zoom'));
            }));
        window.addEventListener('garden-zoom', size);
        new ResizeObserver(size).observe(scroll);

        if (isPlot) {
            window.addEventListener('garden-copied', render);
            q('.garden-add').addEventListener('click', () => addAisle({
                name: 'Allée', x: 0, y: 0,
                w: Math.min(1, length), h: Math.min(.4, width)}));
            q('.garden-copy').addEventListener('click', api.copy);
            q('.garden-paste').addEventListener('click', api.paste);
            q('.garden-delete').addEventListener('click', () => {
                elements = elements.filter(e => String(e.id) !== String(selectedId));
                selectedId = null;
                changed();
            });
            q('.garden-rotate').addEventListener('click', () => {
                const item = find(selectedId);
                if (item?.type !== 'bed') return;
                [item.w, item.h] = [item.h, item.w];
                item.orientation = item.orientation === 'horizontal'
                    ? 'vertical' : 'horizontal';
                changed();
            });
        } else {
            window.addEventListener('garden-changed', event => {
                const item = find(event.detail.plotId);
                if (item) item.children = event.detail.elements.map(e => ({...e}));
                render();
            });
        }
        render();
    }

    document.addEventListener('keydown', event => {
        if (!(event.ctrlKey || event.metaKey) || !active?.editor.isConnected ||
                event.target.matches('input, textarea')) return;
        const key = event.key.toLowerCase();
        if ((key === 'c' && active.copy()) || (key === 'v' && active.paste()))
            event.preventDefault();
    });

    const scan = () => document.querySelectorAll(
        '.garden-editor:not([data-initialized])').forEach(init);
    scan();
    new MutationObserver(scan).observe(document.body, {childList: true, subtree: true});
})();
</script>
"""
# ============================================================
# FORMULAIRES
# ============================================================

def location_dialog(year, refresh, location=None, parent_id=None):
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
                    appstate.STORE.save_location(
                        {"name": title, "bed_length": l, "bed_width": w},
                        location["location_id"], year)
                else:
                    appstate.STORE.create_locations(
                        [parent_id], title, 1, l, w, year)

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


def describe_duplication(info: dict) -> tuple[str, bool]:
    """Texte de l'aperçu d'une duplication et indicateur d'avertissement (retraits ou remplacement)."""
    sub = info["locations"] - 1
    content = f"{sub} sous-parcelle{'s' if sub > 1 else ''} et {info['aisles']} allée{'s' if info['aisles'] > 1 else ''}"
    lines = []
    if info["exists"]:
        lines.append(f"« {info['plot']} » existe déjà dans le plan {info['target_year']} : elle sera remplacée par "
                     f"celle de {info['source_year']} ({content}).")
    else:
        lines.append(f"« {info['plot']} » sera ajoutée au plan {info['target_year']} ({content}).")
    if info["plan_created"]:
        lines.append(f"{info['target_year']} n'a pas de plan propre : il reprend celui de {info['target_plan']}. "
                     f"Il en reçoit un, avec cette parcelle copiée, et les autres parcelles restent comme elles sont.")
    warning = info["exists"]
    if info["removed"]:
        warning = True
        names = ", ".join(info["removed"])
        lines.append(f"⚠ {len(info['removed'])} sous-parcelle(s) du plan {info['target_year']} n'existent pas en "
                     f"{info['source_year']} et seront retirées de ce plan : {names}."
                     + (f" {info['placed_on_removed']} série(s) y étaient placées et redeviendront « à placer »."
                        if info["placed_on_removed"] else ""))
    return "\n".join(lines), warning


def duplicate_dialog(year, plot, refresh):
    """Duplique une parcelle et ses sous-parcelles (dimensions, positions, allées) vers une autre année."""
    store = appstate.STORE
    with ui.dialog() as dialog, ui.card().classes("w-[min(560px,96vw)] gap-2"):
        ui.label(f"Dupliquer « {plot['name']} » vers une autre année").classes("text-h6")
        ui.label(f"Copie la parcelle, ses sous-parcelles et leurs allées du plan {year} vers l'année choisie. "
                 "Si la parcelle existe déjà cette année-là, elle est remplacée."
                 ).classes("text-sm text-grey-8")
        target = ui.number("Année de destination", value=year + 1, format="%d", min=1900, max=2200).props(
            "outlined dense").classes("w-48").mark("duplicate-year")
        preview = ui.label("").classes("text-sm whitespace-pre-line").mark("duplicate-preview")

        def refresh_preview(_=None):
            try:
                info = store.preview_duplicate_plot(plot["location_id"], year, int(target.value))
            except Exception as exc:
                preview.set_text(str(exc))
                preview.classes(replace="text-sm whitespace-pre-line text-negative")
                confirm_button.disable()
                return
            text, warning = describe_duplication(info)
            preview.set_text(text)
            preview.classes(replace="text-sm whitespace-pre-line " + ("text-orange-9" if warning else "text-grey-8"))
            confirm_button.enable()

        def duplicate():
            try:
                info = store.duplicate_plot(plot["location_id"], year, int(target.value))
            except Exception as exc:
                ui.notify(str(exc), type="negative")
                return
            sub = info["locations"] - 1
            ui.notify(f"« {plot['name']} » copiée dans le plan {info['target_year']} : {sub} sous-parcelle(s), "
                      f"{info['aisles']} allée(s)."
                      + (f" {len(info['removed'])} sous-parcelle(s) retirée(s)." if info["removed"] else ""),
                      type="positive", close_button=True)
            app.storage.user["garden_year"] = int(info["target_year"])      # on affiche le résultat
            dialog.close()
            refresh()

        with ui.row().classes("w-full justify-end"):
            ui.button("Annuler", on_click=dialog.close).props("flat")
            confirm_button = ui.button("Dupliquer", icon="content_copy", on_click=duplicate).props(
                "color=primary").mark("duplicate-confirm")
        target.on_value_change(refresh_preview)
        refresh_preview()
    dialog.open()


def confirm_delete(year, location, refresh):
    with ui.dialog() as dialog, ui.card():
        ui.label(f"Retirer « {location['name']} » du plan {year} ?").classes("text-h6")
        ui.label("Les années précédentes ne changent pas.")

        def delete():
            try:
                appstate.STORE.delete_location(location["location_id"], year)
            except Exception as exc:
                ui.notify(str(exc), type="negative")
                return

            ui.notify("Suppression effectuée.", type="positive")
            dialog.close()
            refresh()

        with ui.row().classes("w-full justify-end"):
            ui.button("Annuler", on_click=dialog.close).props("flat")
            ui.button("Supprimer", color="negative", on_click=delete)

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

.garden-scroll {
    width: 100%;
    overflow: auto;
    max-height: 80vh;
}

.garden-fields {
    display: flex;
    flex-wrap: wrap;
    gap: 14px;
    font-size: 13px;
}

.garden-fields input {
    width: 80px;
    padding: 3px;
    border: 1px solid #888;
    border-radius: 4px;
}

.garden-selected {
    fill: none;
    stroke: #172b4d;
    stroke-width: 2px;
    stroke-dasharray: 6 4;
    vector-effect: non-scaling-stroke;
}

.garden-svg {
    display: block;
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

</style>
"""


# ============================================================
# PAGE
# ============================================================

def panel():
    """Construit l'éditeur dans le conteneur courant et renvoie son rafraîchissement.

    À appeler pendant la construction de la page (les scripts y sont ajoutés) ;
    le contenu n'est chargé qu'à l'appel de la fonction renvoyée.
    """
    global _PAGE_TOKENS

    register_api()

    token = secrets.token_urlsafe(32)
    _PAGE_TOKENS.add(token)

    # Évite une accumulation illimitée de jetons.
    if len(_PAGE_TOKENS) > 100:
        _PAGE_TOKENS = {token}

    root = ui.column().classes("w-full")

    def refresh():
        root.clear()

        year = int(app.storage.user.get("garden_year", date.today().year))

        try:
            locations = get_locations(year)
            data = appstate.STORE.layout(year)
            source = appstate.STORE.plan_source_year(year)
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

                def set_year(value):
                    if value and 1900 <= value <= 2200 and int(value) != year:
                        app.storage.user["garden_year"] = int(value)
                        refresh()

                with ui.row().classes("items-center"):
                    ui.button(icon="chevron_left",
                              on_click=lambda: set_year(year - 1)).props("flat round dense")
                    field = ui.number("Année", value=year, format="%d").classes("w-24")
                    for event in ("blur", "keydown.enter"):
                        field.on(event, lambda: set_year(field.value))
                    ui.button(icon="chevron_right",
                              on_click=lambda: set_year(year + 1)).props("flat round dense")

                ui.button(
                    "Ajouter une parcelle",
                    icon="add",
                    on_click=lambda: location_dialog(year, refresh),
                )

            if source != year:
                ui.label(f"Plan {year} : reprend celui de {source} tant qu'il n'est pas modifié."
                         ).classes("text-caption text-grey-7")

            if not parents:
                ui.label("Aucune parcelle enregistrée.")
                return

            # Longueur de référence : la même échelle pour toutes les parcelles.
            ref = 1.1 * max(
                positive_number(p["bed_length"], 1.0) for p in parents)
            overview = ui.column().classes("w-full")
            prepared = {}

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
                prepared[plot_id] = elements

                with ui.card().classes("w-full"):
                    with ui.row().classes(
                        "w-full items-center justify-between"
                    ):
                        ui.label(plot["name"]).classes("text-h6")

                        with ui.row():
                            duplicate_button = ui.button(
                                "Dupliquer vers une autre année",
                                icon="content_copy",
                                on_click=lambda p=plot:
                                    duplicate_dialog(year, p, refresh),
                            ).props("outline").mark(f"plot-duplicate-{plot_id}")
                            if not appstate.STORE.writable:
                                duplicate_button.disable()

                            ui.button(
                                "Modifier",
                                icon="edit",
                                on_click=lambda p=plot:
                                    location_dialog(year, refresh, p),
                            ).props("outline")

                            ui.button(
                                "Ajouter une planche",
                                icon="add",
                                on_click=lambda p=plot:
                                    location_dialog(year, refresh, parent_id=p["location_id"],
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
                            make_svg(plot, elements, ref, year=year),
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
                                                location_dialog(year, refresh, c),
                                        ).props("flat round")

                                        ui.button(
                                            icon="delete",
                                            color="negative",
                                            on_click=lambda c=child, p=plot_id:
                                                confirm_delete(year, c, refresh),
                                        ).props("flat round")

                    ui.button(
                        "Supprimer la parcelle",
                        icon="delete",
                        color="negative",
                        on_click=lambda p=plot:
                            confirm_delete(year, p, refresh),
                    ).props("outline")

            # Remplie après les parcelles, pour montrer leurs planches à jour.
            items = prepare_global(parents, data, prepared)

            if items:
                with overview, ui.card().classes("w-full"):
                    ui.label("Vue d'ensemble").classes("text-h6")
                    ui.html(
                        make_svg(
                            {"location_id": "global", "bed_length": 0,
                             "bed_width": 0},
                            items, ref, mode="global", year=year),
                        sanitize=False,
                    ).classes("w-full")

    # Le style et le script sont ajoutés au document,
    # et non à l'intérieur d'un composant ui.html().
    ui.add_head_html(GARDEN_STYLE)

    ui.add_body_html(
        f"""
        <script>
        window.__gardenPlanToken = {json.dumps(token)};
        </script>
        """
    )

    ui.add_body_html(GARDEN_SCRIPT)

    return refresh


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
