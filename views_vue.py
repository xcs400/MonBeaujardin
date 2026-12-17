"""Analyses → Vue : le jardin vu de dessus à une date donnée, avec un point par plant."""
from __future__ import annotations

import html
from datetime import date
from urllib.parse import quote

from nicegui import app, ui

import appstate
import views_plan_parcelles as editor
from variety_images import ImageCatalog, ImageMappingError
from views_plan import open_series_dialog

MAX_DOTS = 2000          # par série et par planche


def plantings_on(store, day: str) -> dict[int, list[dict]]:
    """location_id → séries en terre à la date `day` (plantation → fin de récolte)."""
    with store.read() as con:
        rows = con.execute("""
            SELECT pl.location_id, pl.planting_id, COALESCE(pl.length, pv.length) AS length, pv.rows,
                   pv.spacing_plants, pv.crop, pv.variety, pv.crop_color
            FROM planting_location pl JOIN planting_view pv USING (planting_id)
            WHERE substr(pv.planting_date,1,10) <= ? AND substr(pv.end_harvest_date,1,10) >= ?
            ORDER BY pl.location_id, pv.planting_date, pl.planting_id
        """, (day, day)).fetchall()
    result: dict[int, list[dict]] = {}
    for row in rows:
        result.setdefault(row["location_id"], []).append(dict(row))
    return result


def change_days(store) -> list[str]:
    """Jours où le jardin change : mise en terre, lendemain d'une fin de récolte, nouveau plan."""
    with store.read() as con:
        rows = con.execute("""
            WITH placed AS (
                SELECT pv.planting_date AS start, pv.end_harvest_date AS end
                FROM planting_view pv
                WHERE pv.planting_id IN (SELECT planting_id FROM planting_location)
                  AND substr(pv.planting_date,1,10) <= substr(pv.end_harvest_date,1,10)
            )
            SELECT substr(start,1,10) AS day FROM placed
            UNION SELECT date(substr(end,1,10), '+1 day') FROM placed
            UNION SELECT year || '-01-01' FROM plan_year
            ORDER BY day
        """).fetchall()
    return [r["day"] for r in rows if r["day"]]


def next_change(days: list[str], current: str, direction: int) -> str | None:
    """Changement suivant (direction 1) ou précédent (-1), None s'il n'y en a plus."""
    if direction > 0:
        return next((d for d in days if d > current), None)
    return next((d for d in reversed(days) if d < current), None)


def plant_positions(length: float, across: float, rows: int, spacing_cm: float) -> list[tuple]:
    """Position (le long, en travers) de chaque plant, en mètres."""
    if not spacing_cm or spacing_cm <= 0 or length <= 0:
        return []
    rows = max(1, int(rows or 1))
    step = spacing_cm / 100
    count = min(int(length / step + 1e-6), MAX_DOTS // rows)
    return [((i + .5) * step, (r + .5) * across / rows)
            for r in range(rows) for i in range(count)]


# Bulle au survol et ouverture de la série au clic (ou au toucher).
SCRIPT = """
<script>
(() => {
    const tip = document.createElement('div');
    tip.className = 'vue-tip';
    tip.style.cssText = 'position:fixed;z-index:9999;display:none;pointer-events:none;'
        + 'background:#222;color:#fff;padding:4px 8px;border-radius:4px;font-size:13px';
    document.body.appendChild(tip);
    const culture = e => e.target.closest && e.target.closest('.vue-culture');
    document.addEventListener('pointermove', e => {
        const item = culture(e);
        tip.style.display = item ? 'block' : 'none';
        if (!item) return;
        tip.textContent = item.dataset.info;
        tip.style.left = Math.min(e.clientX + 12, innerWidth - tip.offsetWidth - 4) + 'px';
        tip.style.top = (e.clientY + 14) + 'px';
    });
    document.addEventListener('click', e => {
        const item = culture(e);
        if (!item) return;
        tip.style.display = 'none';
        emitEvent('vue_serie', Number(item.dataset.serie));
    });
})();
</script>
"""


def overload_svg(bed: dict, series: list[dict]) -> str:
    """Cadre rouge et taux sous la planche si les séries demandent plus que sa longueur."""
    length = max(bed["w"], bed["h"])
    total = sum(float(s["length"] or 0) for s in series)
    if not length or total <= length + .001:
        return ""
    return (f'<rect class="vue-conflict" x="{bed["x"]}" y="{bed["y"]}" width="{bed["w"]}" '
            f'height="{bed["h"]}" fill="none" stroke="#d32f2f" stroke-width="0.08"/>'
            f'<text x="{bed["x"] + bed["w"] / 2}" y="{bed["y"] + bed["h"] + .24}" '
            'font-size="0.22" font-weight="bold" text-anchor="middle" fill="#d32f2f" '
            'stroke="#fff" stroke-width="0.07" paint-order="stroke">'
            f'{round(total / length * 100)} %</text>')


def bed_svg(bed: dict, series: list[dict], image_of) -> str:
    w, h = bed["w"], bed["h"]
    horizontal = w >= h
    long_side, short_side = (w, h) if horizontal else (h, w)
    total = sum(float(s["length"] or 0) for s in series)
    # Plus de longueur que la planche (cultures associées) : on resserre.
    ratio = min(1.0, long_side / total) if total else 1.0
    parts = [f'<g transform="translate({bed["x"]},{bed["y"]})">',
             f'<rect width="{w}" height="{h}" fill="#c8a97e" stroke="#6d5535" stroke-width="0.02"/>']
    start = 0.0
    for item in series:
        real = float(item["length"] or 0)
        size = real * ratio

        def box(a, c, da, dc):
            x, y, bw, bh = (a, c, da, dc) if horizontal else (c, a, dc, da)
            return f'x="{x:.3f}" y="{y:.3f}" width="{bw:.3f}" height="{bh:.3f}"'

        color = html.escape(item["crop_color"] or "#4caf50")
        dots = plant_positions(real, short_side, item["rows"], item["spacing_plants"])
        name = f'{item["crop"]} — {item["variety"] or ""}'
        parts.append(f'<g class="vue-culture" data-serie="{item.get("planting_id", "")}" style="cursor:pointer" '
                     f'data-info="{html.escape(name)} · {real:g} m · {len(dots)} plants">'
                     f'<rect {box(start, 0, size, short_side)} fill="{color}" fill-opacity="0.3"/>')
        image = image_of(item)
        if image:
            parts.append(f'<image href="/illustrations_potager/{quote(image)}" '
                         f'{box(start, 0, size, short_side)} opacity="0.85"/>')
        radius = min(.05, (item["spacing_plants"] or 10) / 300)
        for along, across in dots:
            a = start + along * ratio
            x, y = (a, across) if horizontal else (across, a)
            parts.append(f'<circle cx="{x:.3f}" cy="{y:.3f}" r="{radius:.3f}" fill="{color}" '
                         'stroke="#1b2a12" stroke-width="0.012"/>')
        parts.append("</g>")
        start += size
    parts.append(f'<text x="0.05" y="0.2" font-size="0.18" fill="#1b2a12" stroke="#fff" '
                 f'stroke-width="0.04" paint-order="stroke">{html.escape(bed["name"])}</text></g>')
    return "".join(parts)


def garden_svg(store, day: str, image_of, zoom: int = 100) -> str:
    year = int(day[:4])
    locations = store.location_rows(year)
    data = store.layout(year)
    parents = [r for r in locations if r["parent_id"] is None]
    series = plantings_on(store, day)
    plots = editor.prepare_global(parents, data)
    if not plots:
        return ""
    parts = []
    for plot in plots:
        plot_id = int(plot["id"])
        row = next(p for p in parents if p["location_id"] == plot_id)
        children = [r for r in locations if r["parent_id"] == plot_id]
        elements = editor.prepare_elements(row, children, editor.get_plot_data(data, plot_id))
        parts.append(f'<g transform="translate({plot["x"]},{plot["y"]})">'
                     f'<rect width="{plot["w"]}" height="{plot["h"]}" fill="#dcebd4" '
                     'stroke="#477b3d" stroke-width="0.05"/>')
        overloads = []              # dessinées en dernier, au-dessus des voisines
        for e in elements:
            if e["type"] == "aisle":
                parts.append(f'<rect x="{e["x"]}" y="{e["y"]}" width="{e["w"]}" '
                             f'height="{e["h"]}" fill="#c9c9c9"/>')
            else:
                parts.append(bed_svg(e, series.get(int(e["id"]), []), image_of))
                overloads.append(overload_svg(e, series.get(int(e["id"]), [])))
        parts.extend(overloads)
        parts.append(f'<text x="0" y="-0.12" font-size="0.32" font-weight="bold">'
                     f'{html.escape(plot["name"])}</text></g>')
    left = min(p["x"] for p in plots) - .3
    top = min(p["y"] for p in plots) - .6
    width = max(p["x"] + p["w"] for p in plots) + .3 - left
    height = max(p["y"] + p["h"] for p in plots) + .5 - top
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{left} {top} {width} {height}" '
            f'style="width:{zoom}%;height:auto;display:block">{"".join(parts)}</svg>')


def render() -> None:
    store = appstate.STORE
    view = {"day": app.storage.user.get("vue_date") or date.today().isoformat(), "zoom": 100}
    catalog = ImageCatalog()
    cache: dict[tuple, str | None] = {}

    def image_of(item):
        key = (item["crop"] or "", item["variety"] or "")
        if key not in cache:
            try:
                cache[key] = catalog.display_image(*key)
            except ImageMappingError:
                cache[key] = None
        return cache[key]

    def set_day(value) -> None:
        try:
            day = date.fromisoformat(str(value))
        except ValueError:
            return
        if not 1900 <= day.year <= 2200:
            return
        view["day"] = app.storage.user["vue_date"] = day.isoformat()
        week.set_text(week_label())
        if field.value != view["day"]:
            field.set_value(view["day"])
        else:
            content.refresh()

    def jump(direction: int) -> None:
        day = next_change(change_days(store), view["day"], direction)
        if day:
            set_day(day)
        else:
            ui.notify("Plus aucun changement dans ce sens.")

    def week_label() -> str:
        year, week, _ = date.fromisoformat(view["day"]).isocalendar()
        return f"Semaine {week} ({year})"

    with ui.row().classes("items-center gap-2"):
        ui.button(icon="chevron_left", on_click=lambda: jump(-1)).props("flat round").tooltip(
            "Changement précédent")
        field = ui.input("Date", value=view["day"],
                         on_change=lambda e: set_day(e.value)).props("type=date dense outlined")
        ui.button(icon="chevron_right", on_click=lambda: jump(1)).props("flat round").tooltip(
            "Changement suivant")
        week = ui.label(week_label()).classes("font-bold")
        ui.toggle({100: "100 %", 200: "200 %", 400: "400 %"}, value=100,
                  on_change=lambda e: (view.update(zoom=e.value), content.refresh()))

    @ui.refreshable
    def content() -> None:
        svg = garden_svg(store, view["day"], image_of, view["zoom"])
        if not svg:
            ui.label("Aucune parcelle pour cette année.")
            return
        ui.html(svg, sanitize=False).classes("w-full overflow-auto")
        ui.label("Un point = un plant (selon les rangs et l'espacement de la série). "
                 "Survole une culture pour son détail, clique pour ouvrir la série. Cadre rouge : planche suroccupée.").classes("text-caption text-grey-7")

    content()
    # Le formulaire vit hors de la zone redessinée, pour ne pas disparaître avec elle.
    dialogs = ui.column()

    def open_serie(event) -> None:
        with dialogs:
            open_series_dialog(store, int(event.args), content.refresh)

    ui.on("vue_serie", open_serie)
    ui.add_body_html(SCRIPT)
