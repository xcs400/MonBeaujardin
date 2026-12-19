"""Calculs purs pour le parcellaire, les occupations et les rotations."""
from __future__ import annotations

import calendar
import html
import math
from datetime import date, timedelta


OCCUPATION_HEADER_HEIGHT = 28
PARCEL_CALENDAR_HEADER_HEIGHT = 48


def _error(message: str) -> Exception:
    from monbeaujardin.core.store import DBGardenError
    return DBGardenError(message)


def generate_names(base: str, count: int) -> list[str]:
    base = str(base or "").strip()
    if not base:
        raise _error("Le nom ne peut pas être vide.")
    try:
        if isinstance(count, float) and not count.is_integer():
            raise ValueError
        count = int(count)
    except (TypeError, ValueError):
        raise _error("Le nombre doit être compris entre 1 et 100.") from None
    if not 1 <= count <= 100:
        raise _error("Le nombre doit être compris entre 1 et 100.")
    if base.isdigit():
        return [str(int(base) + i) for i in range(count)]
    if len(base) <= 2 and base.isalpha():
        first, last = base[:-1], base[-1]
        start = ord(last)
        if start + count - 1 > ord("Z" if last.isupper() else "z"):
            raise _error("Pas assez de lettres pour numéroter.")
        return [first + chr(start + i) for i in range(count)]
    return [f"{base} {i}" for i in range(1, count + 1)]


def season_range(year: int, season: int) -> tuple[str, str]:
    if int(season) not in range(4):
        raise _error("Saison invalide.")
    first_month = int(season) * 3 + 1
    end_month = first_month + 2
    last_day = calendar.monthrange(int(year), end_month)[1]
    return (f"{int(year):04d}-{first_month:02d}-01",
            f"{int(year):04d}-{end_month:02d}-{last_day:02d}")


def season_shade(year: int, season: int) -> tuple[float, float]:
    """Début et fin de la saison, en fraction de l'année (0 → 1), pour la bande grisée du calendrier."""
    first, last = (date.fromisoformat(d) for d in season_range(year, season))
    year_start = date(int(year), 1, 1)
    days = (date(int(year), 12, 31) - year_start).days + 1
    return (first - year_start).days / days, ((last - year_start).days + 1) / days


def _shade_rect(shade: tuple[float, float] | None, width: int, height: int) -> list[str]:
    if not shade:
        return []
    x0, x1 = shade[0] * width, shade[1] * width
    return [f'<rect class="season-shade" x="{x0:.2f}" y="0" width="{x1 - x0:.2f}" height="{height}" '
            f'fill="#9e9e9e" fill-opacity="0.22"/>']


def leaf_area(row: dict, with_paths: bool = False) -> float | None:
    length, width = row.get("bed_length"), row.get("bed_width")
    if length is None or width is None:
        return None
    width = float(width)
    if with_paths:
        width += float(row.get("path_width") or 0) / 100
    return float(length) * width


def build_tree(rows: list[dict]) -> list[dict]:
    ordered = [dict(row) for row in rows]
    by_id = {int(row["location_id"]): row for row in ordered}
    children: dict[int, list[int]] = {key: [] for key in by_id}
    roots: list[int] = []
    for row in ordered:
        ident, parent = int(row["location_id"]), row.get("parent_id")
        if parent is not None and int(parent) in by_id and int(parent) != ident:
            children[int(parent)].append(ident)
        else:
            roots.append(ident)
    for row in ordered:
        row["children"] = children[int(row["location_id"])]
        row["is_leaf"] = not row["children"]

    visited: set[int] = set()

    def visit(ident: int) -> tuple[float | None, float | None]:
        if ident in visited:
            return None, None
        visited.add(ident)
        row = by_id[ident]
        if not children[ident]:
            area = leaf_area(row)
            paths = leaf_area(row, with_paths=True)
        else:
            subareas = [visit(child) for child in children[ident]]
            area = None if any(a is None for a, _ in subareas) else sum(a for a, _ in subareas)
            paths = None if any(p is None for _, p in subareas) else sum(p for _, p in subareas)
        row["area"], row["area_with_paths"] = area, paths
        return area, paths

    display_order: list[int] = []

    def flatten(ident: int) -> None:
        if ident in display_order or ident not in by_id:
            return
        display_order.append(ident)
        for child in children[ident]:
            flatten(child)

    for ident in roots:
        visit(ident)
        flatten(ident)
    return [by_id[ident] for ident in display_order]


def _row_map(rows: list[dict]) -> dict[int, dict]:
    return {int(row["location_id"]): row for row in rows}


def descendants(rows: list[dict], location_id: int) -> set[int]:
    mapping = _row_map(rows)
    found: set[int] = set()
    todo = [int(location_id)]
    while todo:
        current = todo.pop()
        if current in found:
            continue
        found.add(current)
        row = mapping.get(current)
        if row:
            todo.extend(int(r["location_id"]) for r in rows
                        if r.get("parent_id") is not None and int(r["parent_id"]) == current)
    found.discard(int(location_id))
    return found


def ancestors(rows: list[dict], location_id: int) -> set[int]:
    mapping, found = _row_map(rows), set()
    current = int(location_id)
    while current in mapping:
        parent = mapping[current].get("parent_id")
        if parent is None or int(parent) in found:
            break
        current = int(parent)
        found.add(current)
    found.discard(int(location_id))
    return found


def leaves_under(rows: list[dict], location_id: int) -> list[int]:
    mapping = _row_map(rows)
    result: list[int] = []
    seen: set[int] = set()

    def visit(ident: int) -> None:
        if ident in seen:
            return
        seen.add(ident)
        row = mapping.get(ident)
        if not row:
            return
        kids = row.get("children")
        if kids is None:
            kids = [r["location_id"] for r in rows if r.get("parent_id") == ident]
        if not kids:
            result.append(ident)
            return
        for child in kids:
            visit(int(child))

    visit(int(location_id))
    return result


def following_siblings(rows: list[dict], location_id: int) -> list[int]:
    mapping = _row_map(rows)
    current = mapping.get(int(location_id))
    if current is None:
        return []
    parent = current.get("parent_id")
    siblings = [int(r["location_id"]) for r in rows if r.get("parent_id") == parent]
    try:
        index = siblings.index(int(location_id))
    except ValueError:
        return []
    return siblings[index + 1:]


def linked(rows: list[dict], a: int, b: int) -> bool:
    return int(a) == int(b) or int(a) in ancestors(rows, b) or int(b) in ancestors(rows, a)


def overlaps(a: tuple[str, str], b: tuple[str, str]) -> bool:
    return a[0] <= b[1] and b[0] <= a[1]


def free_length(rows: list[dict], occupations: list[dict], location_id: int,
                start: str, end: str, exclude_planting_id: int | None = None) -> float:
    mapping = _row_map(rows)
    bed = mapping.get(int(location_id), {}).get("bed_length")
    if bed is None:
        return math.inf
    relevant = [o for o in occupations
                if int(o["planting_id"]) != exclude_planting_id
                and linked(rows, location_id, int(o["location_id"]))
                and o.get("start") and o.get("end")
                and overlaps((start, end), (str(o["start"]), str(o["end"])))]
    instants = {start}
    instants.update(str(o["start"]) for o in relevant if start <= str(o["start"]) <= end)
    maximum = max((sum(float(o.get("length") or 0) for o in relevant
                       if str(o["start"]) <= instant <= str(o["end"]))
                   for instant in instants), default=0)
    return max(0.0, float(bed) - maximum)


def distribute(rows: list[dict], occupations: list[dict], planting: dict,
               target_id: int, following: bool = False) -> list[dict]:
    pid = int(planting["planting_id"])
    existing = planting.get("existing") or []
    placed = sum(float(item.get("length") or 0) for item in existing)
    remaining = max(0, math.ceil(float(planting.get("length") or 0) - placed))
    if remaining <= 0:
        return []
    targets = leaves_under(rows, target_id)
    if following:
        for sibling in following_siblings(rows, target_id):
            targets.extend(leaves_under(rows, sibling))
    existing_by_id = {int(item["location_id"]): item for item in existing}
    output: list[dict] = []
    for location_id in dict.fromkeys(targets):
        if remaining <= 0:
            break
        capacity = free_length(rows, occupations, location_id, planting["start"],
                               planting["end"], exclude_planting_id=pid)
        if not math.isinf(capacity):
            capacity = math.floor(capacity)
        allocation = min(remaining, int(capacity)) if not math.isinf(capacity) else remaining
        if allocation <= 0:
            continue
        allocation += int(float(existing_by_id.get(location_id, {}).get("length") or 0))
        output.append({"location_id": location_id, "length": allocation})
        remaining -= min(remaining, allocation - int(
            float(existing_by_id.get(location_id, {}).get("length") or 0)))
    if remaining:
        raise _error(f"Pas assez de place : il manque {remaining} m.")
    return output


def resize_placements(placements: list[dict], new_total: float) -> list[dict]:
    """Ajuste les longueurs réparties sur plusieurs planches quand la longueur de la série change.

    Comme ``distribute`` (qui remplit les planches dans l'ordre), l'écart est pris sur la dernière planche :
    elle s'allonge, ou raccourcit, et les planches précédentes sont rognées en remontant si elle ne suffit
    pas. Une planche tombée à 0 est retirée. Les entrées ne sont pas modifiées.
    """
    items = [dict(p) for p in placements]
    new_total = float(new_total or 0)
    if not items or new_total <= 0:
        return items
    diff = new_total - sum(float(p.get("length") or 0) for p in items)
    if abs(diff) < 1e-9:
        return items
    if diff > 0:
        items[-1]["length"] = round(float(items[-1].get("length") or 0) + diff, 6)
        return items
    deficit = -diff
    for item in reversed(items):
        cut = min(float(item.get("length") or 0), deficit)
        item["length"] = round(float(item.get("length") or 0) - cut, 6)
        deficit -= cut
        if deficit < 1e-9:
            break
    return [p for p in items if float(p.get("length") or 0) > 1e-9]


def capacity_conflicts(rows: list[dict], occupations: list[dict]) -> list[dict]:
    leaves = [r for r in rows if not any(
        x.get("parent_id") == r["location_id"] for x in rows)]
    result = []
    for bed in leaves:
        ident, length = int(bed["location_id"]), bed.get("bed_length")
        if length is None:
            continue
        related = [o for o in occupations if o.get("start") and o.get("end")
                   and linked(rows, ident, int(o["location_id"]))]
        instants = sorted({str(o["start"]) for o in related})
        candidates = []
        for instant in instants:
            active = [o for o in related if str(o["start"]) <= instant <= str(o["end"])]
            total = sum(float(o.get("length") or 0) for o in active)
            if total > float(length):
                candidates.append((total, instant, active))
        if candidates:
            max_total = max(candidate[0] for candidate in candidates)
            maximum = next(candidate for candidate in candidates if candidate[0] == max_total)
            total, instant, active = maximum
            result.append({"location_id": ident, "date": instant,
                           "planting_ids": list(dict.fromkeys(int(o["planting_id"]) for o in active)),
                           "total_length": total, "bed_length": length})
    return result


def rotation_conflicts(rows: list[dict], occupations: list[dict]) -> list[dict]:
    valid = [o for o in occupations if o.get("start") and o.get("end")
             and o.get("family_id") is not None and int(o.get("interval") or 0) > 0]
    result, seen = [], set()
    for newer in valid:
        for older in valid:
            if int(older["planting_id"]) == int(newer["planting_id"]):
                continue
            if older.get("family_id") != newer.get("family_id") or not linked(
                    rows, int(older["location_id"]), int(newer["location_id"])):
                continue
            if (str(older["start"]), int(older["planting_id"])) >= (
                    str(newer["start"]), int(newer["planting_id"])):
                continue
            years = int(str(newer["start"])[:4]) - int(str(older["start"])[:4])
            interval = int(newer.get("interval") or older.get("interval") or 0)
            key = (int(newer["planting_id"]), int(older["planting_id"]))
            if years < interval and key not in seen:
                seen.add(key)
                result.append({"location_id": int(newer["location_id"]),
                               "planting_id": int(newer["planting_id"]),
                               "previous_planting_id": int(older["planting_id"]),
                               "family": newer.get("family") or older.get("family"),
                               "interval": interval, "years_apart": years})
    return result


def _parcel_calendar_marks(year: int, width: int) -> tuple[list[tuple[float, str]],
                                                           list[tuple[float, int]]]:
    start = date(int(year), 1, 1)
    last_day = date(int(year), 12, 31)
    days_in_year = (last_day - start).days + 1
    labels = ("janv.", "févr.", "mars", "avr.", "mai", "juin",
              "juil.", "août", "sept.", "oct.", "nov.", "déc.")
    months = [
        (width * (date(int(year), month, 1) - start).days / days_in_year, labels[month - 1])
        for month in range(1, 13)
    ]
    weeks = []
    week_start = start
    while week_start <= last_day:
        x = width * (week_start - start).days / days_in_year
        weeks.append((x, week_start.isocalendar().week))
        days_to_monday = (7 - week_start.weekday()) % 7 or 7
        week_start += timedelta(days=days_to_monday)
    return months, weeks


def _parcel_calendar_header_parts(months: list[tuple[float, str]],
                                  weeks: list[tuple[float, int]]) -> list[str]:
    parts = []
    for x, week_number in weeks:
        parts.append(f'<line x1="{x:.2f}" y1="31" x2="{x:.2f}" '
                     f'y2="{PARCEL_CALENDAR_HEADER_HEIGHT}" stroke="#eee"/>')
        parts.append(f'<text x="{x + 2:.2f}" y="42" font-size="8" fill="#666">'
                     f'S{week_number:02d}</text>')
    for x, label in months:
        parts.append(f'<text x="{x:.2f}" y="18" font-size="11" fill="#555">'
                     f'{html.escape(label)}</text>')
        parts.append(f'<line x1="{x:.2f}" y1="24" x2="{x:.2f}" y2="30" stroke="#bbb"/>')
    return parts


def build_parcel_calendar_header_svg(year: int, width: int = 900,
                                     shade: tuple[float, float] | None = None) -> str:
    months, weeks = _parcel_calendar_marks(year, width)
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" '
             f'height="{PARCEL_CALENDAR_HEADER_HEIGHT}" '
             f'viewBox="0 0 {width} {PARCEL_CALENDAR_HEADER_HEIGHT}" role="img">']
    parts.extend(_shade_rect(shade, width, PARCEL_CALENDAR_HEADER_HEIGHT))
    parts.extend(_parcel_calendar_header_parts(months, weeks))
    parts.append("</svg>")
    return "".join(parts)


def build_parcel_calendar_row_grid_svg(year: int, width: int, height: int,
                                       shade: tuple[float, float] | None = None) -> str:
    months, weeks = _parcel_calendar_marks(year, width)
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
             f'viewBox="0 0 {width} {height}" aria-hidden="true">']
    parts.extend(_shade_rect(shade, width, height))
    for x, _ in weeks:
        parts.append(f'<line x1="{x:.2f}" y1="0" '
                     f'x2="{x:.2f}" y2="{height}" stroke="#eee"/>')
    for x, _ in months:
        parts.append(f'<line x1="{x:.2f}" y1="0" x2="{x:.2f}" '
                     f'y2="{height}" stroke="#bbb"/>')
    parts.append("</svg>")
    return "".join(parts)


def occupation_profile(rows: list[dict], occupations: list[dict], location_id: int,
                       year: int) -> list[dict]:
    """Taux d'occupation d'une planche sur toute l'année, indépendamment de la saison.

    Renvoie des segments consécutifs (début, fin incluse, longueur occupée, longueur de planche,
    pourcentage) où l'occupation est constante et non nulle. Mêmes séries retenues que pour les
    conflits de capacité : celles de la planche ou d'un emplacement parent/enfant ; une série
    occupe la planche du jour de plantation au dernier jour de récolte inclus."""
    bed = _row_map(rows).get(int(location_id), {}).get("bed_length")
    if bed is None or float(bed) <= 0:
        return []
    year_start, year_end = date(int(year), 1, 1), date(int(year), 12, 31)
    items = []
    for o in occupations:
        if not (o.get("start") and o.get("end")) or not linked(rows, location_id, int(o["location_id"])):
            continue
        try:
            start = max(date.fromisoformat(str(o["start"])[:10]), year_start)
            end = min(date.fromisoformat(str(o["end"])[:10]), year_end)
        except ValueError:
            continue
        if start <= end:
            items.append((start, end, float(o.get("length") or 0)))
    cuts = sorted({start for start, _, _ in items}
                  | {end + timedelta(days=1) for _, end, _ in items if end < year_end})
    segments: list[dict] = []
    for index, first in enumerate(cuts):
        last = (cuts[index + 1] - timedelta(days=1)) if index + 1 < len(cuts) else year_end
        total = sum(length for start, end, length in items if start <= first <= end)
        if total <= 0:
            continue
        percent = total / float(bed) * 100
        if segments and segments[-1]["end"] == first - timedelta(days=1) \
                and abs(segments[-1]["total"] - total) < 1e-9:
            segments[-1]["end"] = last                       # fusionne les segments identiques
        else:
            segments.append({"start": first, "end": last, "total": total,
                             "bed_length": float(bed), "percent": percent})
    return segments


def build_occupation_strip_svg(year: int, width: int, height: int, segments: list[dict]) -> str:
    """Barre d'occupation d'une planche : gris jusqu'à 100 % (planche pleine encore valide), rouge hachuré au-delà.

    Le hachuré (barres obliques) évite de confondre la bande avec les barres de séries pleines."""
    year_start = date(int(year), 1, 1)
    days = (date(int(year), 12, 31) - year_start).days + 1
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
             f'viewBox="0 0 {width} {height}">',
             '<defs><pattern id="occ-hatch" width="6" height="6" patternUnits="userSpaceOnUse" '
             'patternTransform="rotate(45)"><rect width="6" height="6" fill="#ffebee"/>'
             '<rect width="3" height="6" fill="#d32f2f"/></pattern></defs>',
             f'<rect x="0" y="0" width="{width}" height="{height}" fill="#eceff1"/>']
    for seg in segments:
        x = (seg["start"] - year_start).days / days * width
        w = ((seg["end"] - seg["start"]).days + 1) / days * width
        percent = seg["percent"]
        full = percent > 100.0001
        label = f"{percent:.0f} %"
        title = (f"{seg['start']:%d-%m-%Y} → {seg['end']:%d-%m-%Y} : {label} "
                 f"({seg['total']:g} m sur {seg['bed_length']:g} m)"
                 + (" — SUROCCUPATION" if full else ""))
        parts.append(f'<rect x="{x:.2f}" y="0" width="{max(w, 1):.2f}" height="{height}" '
                     f'fill="{"url(#occ-hatch)" if full else "#9e9e9e"}" stroke="#fff" '
                     f'stroke-width="0.5"><title>{title}</title></rect>')
        if w >= 34:
            style = ('fill="#000" stroke="#fff" stroke-width="2.5" paint-order="stroke" '
                     'font-weight="bold"') if full else 'fill="#fff"'
            parts.append(f'<text x="{x + w / 2:.2f}" y="{height - 3}" text-anchor="middle" '
                         f'font-size="9" {style} pointer-events="none">{label}</text>')
    parts.append("</svg>")
    return "".join(parts)


def occupation_span(start: str | None, end: str | None,
                    year: int) -> tuple[float, float] | None:
    if not start or not end:
        return None
    try:
        item_start = date.fromisoformat(str(start)[:10])
        item_end = date.fromisoformat(str(end)[:10])
        year_start = date(int(year), 1, 1)
        year_end = date(int(year), 12, 31)
    except (TypeError, ValueError):
        return None
    if item_end < year_start or item_start > year_end:
        return None
    clipped_start = max(item_start, year_start)
    clipped_end = min(item_end, year_end)
    days_in_year = (year_end - year_start).days + 1
    return ((clipped_start - year_start).days / days_in_year,
            (clipped_end - year_start).days / days_in_year)


def build_occupation_svg(beds: list[dict], occupations: list[dict], year: int,
                         today: str, width: int = 900, row_height: int = 22) -> str:
    from monbeaujardin.logic.plan_logic import HEADER_HEIGHT, day_of_year_fraction, month_grid_svg
    height = HEADER_HEIGHT + len(beds) * row_height
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
             f'viewBox="0 0 {width} {height}" role="img">']
    parts.extend(month_grid_svg(year, width, height))
    for index, bed in enumerate(beds):
        y = HEADER_HEIGHT + index * row_height
        entries = [o for o in occupations if linked(
                       beds, int(o["location_id"]), int(bed["location_id"]))
                   and o.get("start") and o.get("end")
                   and overlaps((f"{year}-01-01", f"{year}-12-31"),
                                (str(o["start"]), str(o["end"])))]
        for slot, item in enumerate(entries):
            begin = max(str(item["start"]), f"{year}-01-01")
            finish = min(str(item["end"]), f"{year}-12-31")
            x0 = day_of_year_fraction(begin, year) * width
            x1 = day_of_year_fraction(finish, year) * width
            bar_h = row_height / max(1, len(entries))
            label = f"{item.get('crop') or ''} — {item.get('variety') or ''}"
            parts.append(f'<rect x="{x0:.2f}" y="{y + slot * bar_h:.2f}" '
                         f'width="{max(1, x1 - x0):.2f}" height="{bar_h:.2f}" '
                         f'fill="{html.escape(str(item.get("crop_color") or "#66bb6a"), quote=True)}">'
                         f'<title>{html.escape(label)}</title></rect>')
        bed_length = bed.get("bed_length")
        if bed_length is not None:
            starts = sorted({str(item["start"]) for item in entries})
            if any(sum(float(item.get("length") or 0) for item in entries
                       if str(item["start"]) <= instant <= str(item["end"])) > float(bed_length)
                   for instant in starts):
                parts.append(f'<rect x="0" y="{y}" width="{width}" height="{row_height}" '
                             'fill="none" stroke="#d32f2f" stroke-width="2"/>')
    try:
        today_date = date.fromisoformat(today)
        if today_date.year == int(year):
            x = day_of_year_fraction(today, year) * width
            parts.append(f'<line x1="{x:.2f}" y1="{HEADER_HEIGHT}" '
                         f'x2="{x:.2f}" y2="{height}" '
                         'stroke="#d32f2f" stroke-width="2"/>')
    except (TypeError, ValueError):
        pass
    parts.append("</svg>")
    return "".join(parts)
