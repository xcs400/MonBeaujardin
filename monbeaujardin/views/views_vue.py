"""Analyses → Vue : le jardin vu de dessus à une date donnée, avec un point par plant."""
from __future__ import annotations

import html
from datetime import date, timedelta
from urllib.parse import quote

from nicegui import app, ui

from monbeaujardin.core import appstate
from monbeaujardin.logic import dates, plan_logic
from monbeaujardin.views.ui_kit import DateInput
from monbeaujardin.views import views_plan_parcelles as editor
from monbeaujardin.logic.variety_images import ImageCatalog, ImageMappingError
from monbeaujardin.views.views_plan import open_series_dialog

MAX_DOTS = 2000          # par série et par planche


def plantings_on(store, day: str) -> dict[int, list[dict]]:
    """location_id → séries en terre à la date `day` (plantation → fin de récolte, ou fin de la pérenne)."""
    store._parcels()                    # colonne perennial_end présente
    with store.read() as con:
        rows = con.execute("""
            SELECT pl.location_id, pl.planting_id, COALESCE(pl.length, pv.length) AS length,
                   pv.length AS series_length, pv.rows,
                   pv.spacing_plants, pv.crop, pv.variety, pv.crop_color
            FROM planting_location pl JOIN planting_view pv USING (planting_id)
            WHERE substr(pv.planting_date,1,10) <= ? AND substr(COALESCE(pv.perennial_end, pv.end_harvest_date),1,10) >= ?
            ORDER BY pl.location_id, pv.planting_date, pl.planting_id
        """, (day, day)).fetchall()
    result: dict[int, list[dict]] = {}
    by_series: dict[int, list[dict]] = {}
    for row in rows:
        item = dict(row)
        result.setdefault(item["location_id"], []).append(item)
        by_series.setdefault(item["planting_id"], []).append(item)
    for items in by_series.values():            # plants et longueur plantée de chaque planche de la série
        counts = plants_per_bed(items[0]["series_length"], items[0]["rows"], items[0]["spacing_plants"],
                                [float(i["length"] or 0) for i in items])
        placed = sum(float(i["length"] or 0) for i in items)
        for item, count in zip(items, counts):
            share = float(item["length"] or 0) / placed if placed else 0.0
            item["dots"] = count
            item["planted_length"] = min(float(item["series_length"] or 0) * share, float(item["length"] or 0))
    return result


def plants_per_bed(series_length, rows, spacing_cm, bed_lengths: list[float]) -> list[int]:
    """Répartit les plants de la série (``plants_for``) entre ses planches, au prorata de la longueur réservée
    sur chacune (plus fort reste d'abord) : la somme des points dessinés est exactement le nombre de plants.

    Une planche réserve souvent plus que la série (le Parcellaire réserve des mètres entiers : 4,5 m → 5 m) et
    la longueur réservée peut être restée ancienne après un changement de longueur : on dessine donc les plants
    de la série, pas ceux de la longueur réservée.
    """
    total = min(plan_logic.plants_for(series_length, rows, spacing_cm), MAX_DOTS)
    reserved = sum(bed_lengths)
    if total <= 0 or reserved <= 0:
        return [0] * len(bed_lengths)
    raw = [total * length / reserved for length in bed_lengths]
    counts = [int(x) for x in raw]
    order = sorted(range(len(raw)), key=lambda i: raw[i] - counts[i], reverse=True)
    for i in order[:total - sum(counts)]:
        counts[i] += 1
    return counts


def change_days(store) -> list[str]:
    """Jours où le jardin change : mise en terre, lendemain d'une fin de récolte, nouveau plan."""
    store._parcels()
    with store.read() as con:
        rows = con.execute("""
            WITH placed AS (
                SELECT pv.planting_date AS start, COALESCE(pv.perennial_end, pv.end_harvest_date) AS end
                FROM planting_view pv
                WHERE pv.planting_id IN (SELECT planting_id FROM planting_location)
                  AND substr(pv.planting_date,1,10) <= substr(COALESCE(pv.perennial_end, pv.end_harvest_date),1,10)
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


def plant_positions(length: float, across: float, rows: int, spacing_cm: float,
                    count: int | None = None) -> list[tuple]:
    """Position (le long, en travers) de chaque plant, en mètres : exactement ``plan_logic.plants_for`` points
    (ou ``count`` points quand la série est répartie sur plusieurs planches).

    Le total (arrondi au supérieur) est réparti sur les rangs ; quand il ne tombe pas juste, certains rangs ont
    un plant de plus. Sur chaque rang les plants sont régulièrement espacés sur toute la longueur : l'espacement
    dessiné est donc très légèrement inférieur à l'espacement réel quand le calcul arrondit au supérieur.
    """
    if not spacing_cm or spacing_cm <= 0 or length <= 0:
        return []
    rows = max(1, int(rows or 1))
    total = min(plan_logic.plants_for(length, rows, spacing_cm) if count is None else int(count), MAX_DOTS)
    base, extra = divmod(total, rows)
    points = []
    for r in range(rows):
        count = base + (1 if r < extra else 0)
        points.extend(((i + .5) * length / count, (r + .5) * across / rows) for i in range(count))
    return points


# Bulle au survol et ouverture de la série au clic (ou au toucher).
SCRIPT = """
<script>
(() => {
    const tip = document.createElement('div');
    tip.className = 'vue-tip';
    tip.style.cssText = 'position:fixed;z-index:9999;display:none;pointer-events:none;'
        + 'white-space:pre;background:#222;color:#fff;padding:4px 8px;border-radius:4px;font-size:13px';
    document.body.appendChild(tip);
    const cultures = e => [...new Set(document.elementsFromPoint(e.clientX, e.clientY)
        .map(n => n.closest('.vue-culture')).filter(Boolean))];
    document.addEventListener('pointermove', e => {
        const items = e.target.closest?.('.vue-culture') ? cultures(e) : [];
        tip.style.display = items.length ? 'block' : 'none';
        if (!items.length) return;
        tip.textContent = items.map(i => i.dataset.info).join('\\n');
        tip.style.left = Math.min(e.clientX + 12, innerWidth - tip.offsetWidth - 4) + 'px';
        tip.style.top = (e.clientY + 14) + 'px';
    });
    document.addEventListener('click', e => {
        const culture = e.target.closest('.vue-culture');
        const bed = e.target.closest('[data-bed]');
        if (!culture && !bed) return;
        tip.style.display = 'none';
        if (culture) {
            emitEvent('vue_serie', cultures(e).map(
                i => [Number(i.dataset.serie), i.dataset.info]));
        } else {
            emitEvent('vue_bed', Number(bed.dataset.bed));
        }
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


def segments(lengths: list[float], bed: float) -> list[tuple[float, float]]:
    """(début, longueur) à l'échelle : bout à bout, puis calé sur l'autre extrémité."""
    result, cursor = [], 0.0
    for length in lengths:
        start = max(0.0, min(cursor, bed - length))
        result.append((start, length))
        cursor = start + length
    return result


def conflict_zones(parts: list[tuple[float, float]], bed: float) -> list[tuple[float, float]]:
    """Intervalles occupés par plusieurs séries, ou dépassant de la planche."""
    cuts = sorted({bed, *(a for a, _ in parts), *(a + n for a, n in parts)})
    zones: list[tuple[float, float]] = []
    for a, b in zip(cuts, cuts[1:]):
        middle = (a + b) / 2
        covering = sum(start < middle < start + n for start, n in parts)
        if b - a > .001 and (covering > 1 or (covering and middle > bed)):
            if zones and abs(zones[-1][1] - a) < .001:
                zones[-1] = (zones[-1][0], b)
            else:
                zones.append((a, b))
    return zones


def bed_svg(bed: dict, series: list[dict], image_of) -> str:
    w, h = bed["w"], bed["h"]
    horizontal = w >= h
    long_side, short_side = (w, h) if horizontal else (h, w)
    placed = segments([float(i["length"] or 0) for i in series], long_side)
    zones = conflict_zones(placed, long_side)

    def box(a, c, da, dc):
        x, y, bw, bh = (a, c, da, dc) if horizontal else (c, a, dc, da)
        return f'x="{x:.3f}" y="{y:.3f}" width="{bw:.3f}" height="{bh:.3f}"'

    clickable = (f' class="vue-bed" data-bed="{bed["id"]}" style="cursor:pointer"'
                 if "id" in bed else "")
    parts = [f'<g transform="translate({bed["x"]},{bed["y"]})"{clickable}>',
             f'<rect width="{w}" height="{h}" fill="#c8a97e" stroke="#6d5535" stroke-width="0.02"/>']
    for index, (item, (start, real)) in enumerate(zip(series, placed)):
        color = html.escape(item["crop_color"] or "#4caf50")
        planted = min(float(item.get("planted_length") or real), real)
        dots = plant_positions(planted, short_side, item["rows"], item["spacing_plants"], item.get("dots"))
        name = f'{item["crop"]} — {item["variety"] or ""}'
        length_text = (f'{planted:g} m' if abs(planted - real) < .005
                       else f'{planted:g} m ({real:g} m réservés)')
        parts.append(f'<g class="vue-culture" data-serie="{item.get("planting_id", "")}" style="cursor:pointer" '
                     f'data-info="{html.escape(name)} · {length_text} · {len(dots)} plants">'
                     f'<rect {box(start, 0, real, short_side)} fill="{color}" fill-opacity="0.3"/>')
        image = image_of(item)
        if image:
            side = "Mid" if not zones else ("Min", "Max", "Mid")[index % 3]
            align = f"x{side}YMid" if horizontal else f"xMidY{side}"
            parts.append(f'<image href="/illustrations_potager/{quote(image)}" '
                         f'preserveAspectRatio="{align} meet" '
                         f'{box(start, 0, real, short_side)} opacity="0.85"/>')
        radius = min(.05, (item["spacing_plants"] or 10) / 300)
        for along, across in dots:
            a = start + along
            x, y = (a, across) if horizontal else (across, a)
            parts.append(f'<circle cx="{x:.3f}" cy="{y:.3f}" r="{radius:.3f}" fill="{color}" '
                         'stroke="#1b2a12" stroke-width="0.012"/>')
        parts.append("</g>")
    for a, b in zones:
        parts.append(f'<rect class="vue-overlap" {box(a, 0, b - a, short_side)} '
                     'fill="url(#vue-hatch)" pointer-events="none"/>')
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
            f'style="width:{zoom}%;height:auto;display:block">'
            '<defs><pattern id="vue-hatch" width="0.16" height="0.16" patternUnits="userSpaceOnUse" '
            'patternTransform="rotate(45)"><rect width="0.05" height="0.16" fill="#d32f2f" '
            'fill-opacity="0.75"/></pattern></defs>'
            f'{"".join(parts)}</svg>')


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
            day = date.fromisoformat(dates.to_iso(value))
        except ValueError:
            return
        if not 1900 <= day.year <= 2200:
            return
        view["day"] = app.storage.user["vue_date"] = day.isoformat()
        week.set_text(week_label())
        # Recaler le slider si l'année change
        if day.year != slider_state["year"]:
            slider_state["year"] = day.year
            slider.min = 1
            slider.max = date(day.year, 12, 31).timetuple().tm_yday
            slider.update()
        slider.set_value(day.timetuple().tm_yday)
        if field.iso != view["day"]:
            field.set_iso(view["day"])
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
        field = DateInput("Date", view["day"], on_change=lambda e: set_day(e.value))
        ui.button(icon="chevron_right", on_click=lambda: jump(1)).props("flat round").tooltip(
            "Changement suivant")
        week = ui.label(week_label()).classes("font-bold")
        ui.toggle({100: "100 %", 200: "200 %", 400: "400 %"}, value=100,
                  on_change=lambda e: (view.update(zoom=e.value), content.refresh()))

    # Slider horizontal : parcourir l'année courante jour par jour
    slider_state = {"year": int(view["day"][:4])}
    day_obj = date.fromisoformat(view["day"])
    current_yday = day_obj.timetuple().tm_yday
    end_yday = date(slider_state["year"], 12, 31).timetuple().tm_yday

    slider = ui.slider(min=1, max=end_yday, value=current_yday).props(
        "label-always").classes("w-full max-w-4xl no-print")

    def slider_change(e) -> None:
        yday = int(e.value)
        new_day = date(slider_state["year"], 1, 1) + timedelta(days=yday - 1)
        view["day"] = app.storage.user["vue_date"] = new_day.isoformat()
        week.set_text(week_label())
        field.set_iso(new_day.isoformat())
        slider.set_value(new_day.timetuple().tm_yday)
        content.refresh()

    slider.on_value_change(slider_change)

    @ui.refreshable
    def content() -> None:
        svg = garden_svg(store, view["day"], image_of, view["zoom"])
        if not svg:
            ui.label("Aucune parcelle pour cette année.")
            return
        ui.html(svg, sanitize=False).classes("w-full overflow-auto")
        ui.label("Un point = un plant (selon les rangs et l'espacement de la série). "
                 "Survole une culture pour son détail, clique pour ouvrir la série. Cadre rouge : planche suroccupée ; hachures : zone de recouvrement.").classes("text-caption text-grey-7")

    content()
    # Le formulaire vit hors de la zone redessinée, pour ne pas disparaître avec elle.
    dialogs = ui.column()

    def edit_serie(planting_id: int) -> None:
        with dialogs:
            open_series_dialog(store, planting_id, content.refresh)

    def open_serie(event) -> None:
        series = event.args
        if len(series) == 1:
            edit_serie(int(series[0][0]))
            return
        with dialogs, ui.dialog() as choice, ui.card():
            ui.label("Quelle série ouvrir ?").classes("font-bold")
            for planting_id, info in series:
                ui.button(info, on_click=lambda _e, pid=planting_id: (
                    choice.close(), edit_serie(int(pid)))).props("flat no-caps")
        choice.open()

    def open_bed(event) -> None:
        bed_id = int(event.args)
        with dialogs:
            open_series_dialog(store, None, content.refresh,
                               default_location_id=bed_id)

    ui.on("vue_serie", open_serie)
    ui.on("vue_bed", open_bed)
    ui.add_body_html(SCRIPT)
