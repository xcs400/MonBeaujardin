"""Fonctions purement calculatoires du plan de culture."""
from __future__ import annotations

import calendar
import html
import re
import math
from datetime import date, timedelta


HEADER_HEIGHT = 28   # hauteur de l'en-tête des mois (les libellés de gauche doivent la reprendre)
DEFAULT_CROP_COLOR = "#66bb6a"


def _phase_color(color: str, phase: str) -> str:
    value = color.removeprefix("#")
    if len(value) == 3 and all(c in "0123456789abcdefABCDEF" for c in value):
        value = "".join(c * 2 for c in value)
    if (len(value) not in (6, 8)
            or any(c not in "0123456789abcdefABCDEF" for c in value)):
        return color

    channels = [int(value[i:i + 2], 16) for i in (0, 2, 4)]
    if phase == "pepiniere":
        channels = [round(channel + (255 - channel) * 0.55) for channel in channels]
    elif phase == "recolte":
        channels = [round(channel * 0.55) for channel in channels]
    else:
        return color

    return "#" + "".join(f"{channel:02x}" for channel in channels) + value[6:]


def add_days(iso: str, n: int) -> str:
    d = date.fromisoformat(str(iso).strip())
    return (d + timedelta(days=int(n))).isoformat()


def compute_dates(planting_type: int, planting_date: str, dtt: int, dtm: int,
                  harvest_window: int) -> dict[str, str | None]:
    planting_type = int(planting_type)
    planting = date.fromisoformat(str(planting_date).strip()).isoformat()
    if planting_type == 1:
        sowing = planting
    elif planting_type == 2:
        sowing = (date.fromisoformat(planting) - timedelta(days=int(dtt))).isoformat()
    else:
        sowing = None
    beg = (date.fromisoformat(planting) + timedelta(days=int(dtm))).isoformat()
    end = (date.fromisoformat(planting) + timedelta(days=int(dtm) + int(harvest_window))).isoformat()
    return {"sowing": sowing, "planting": planting, "beg_harvest": beg, "end_harvest": end}


def plants_for(length: float, rows: int, spacing_plants: float) -> int:
    """Nombre de plants en terre pour une longueur de planche : longueur ÷ espacement × rangs, arrondi au
    supérieur. Source unique : le calcul des quantités ET le dessin de la vue (un point par plant) l'utilisent."""
    length, rows, spacing = float(length or 0), int(rows or 0), float(spacing_plants or 0)
    return math.ceil(length / (spacing / 100) * rows) if length > 0 and spacing > 0 else 0


def compute_quantities(length: float, rows: int, spacing_plants: int,
                       estimated_gh_loss: int, seeds_per_hole: int,
                       planting_type: int) -> dict:
    length = float(length or 0)
    rows = int(rows or 0)
    spacing = int(spacing_plants or 0)
    loss = int(estimated_gh_loss or 0)
    plants = plants_for(length, rows, spacing)
    if int(planting_type) == 2:
        if loss >= 100:
            from monbeaujardin.core.store import DBGardenError
            raise DBGardenError("Perte en pépinière invalide.")
        plants_to_start = math.ceil(plants / (1 - loss / 100)) if plants else 0
        seeds = plants_to_start * max(int(seeds_per_hole or 0), 1)
    elif int(planting_type) == 1:
        plants_to_start = plants
        seeds = plants_to_start * max(int(seeds_per_hole or 0), 1)
    else:
        plants_to_start = plants
        seeds = 0
    return {"plants_needed": plants, "plants_to_start": plants_to_start, "seeds_number": seeds}


def validate_planting(values: dict) -> None:
    """Valide les champs utilisateur essentiels d'une série."""
    from monbeaujardin.core.store import DBGardenError

    variety = values.get("variety_id")
    crop = values.get("crop_id")
    if crop in (None, "") or variety in (None, ""):
        raise DBGardenError("Choisis une espèce et une variété.")
    try:
        planting_type = int(values.get("planting_type"))
    except (TypeError, ValueError):
        raise DBGardenError("Choisis un type de série valide.") from None
    if planting_type not in (1, 2, 3):
        raise DBGardenError("Choisis un type de série valide.")

    for key, label in (("dtm", "Délai jusqu'à la récolte"),
                       ("harvest_window", "Fenêtre de récolte"), ("dtt", "Jours en pépinière"),
                       ("length", "Longueur de planche"), ("rows", "Nombre de rangs"),
                       ("spacing_plants", "Espacement sur le rang")):
        try:
            value = float(values.get(key, 0) or 0)
        except (TypeError, ValueError):
            raise DBGardenError(f"{label} invalide.") from None
        if key in ("dtm", "harvest_window", "dtt") and value < 0:
            raise DBGardenError(f"{label} ne peut pas être négatif.")
    try:
        if float(values.get("length", 0) or 0) < 0:
            raise DBGardenError("La longueur de planche ne peut pas être négative.")
    except (TypeError, ValueError):
        raise DBGardenError("Longueur de planche invalide.") from None
    if float(values.get("rows", 0) or 0) < 1:
        raise DBGardenError("Le nombre de rangs doit être au moins 1.")
    if float(values.get("length", 0) or 0) > 0 and int(float(values.get("spacing_plants", 0) or 0)) < 1:
        raise DBGardenError("L'espacement sur le rang doit être au moins 1 cm.")
    try:
        loss = int(values.get("estimated_gh_loss", 0) or 0)
    except (TypeError, ValueError):
        raise DBGardenError("Perte en pépinière invalide.") from None
    if planting_type == 2 and loss >= 100:
        raise DBGardenError("Perte en pépinière invalide.")
    planting_date = values.get("planting_date")
    if values.get("perennial_end"):
        try:
            end = date.fromisoformat(str(values["perennial_end"])[:10])
            first = compute_dates(planting_type, planting_date, int(values.get("dtt") or 0),
                                  int(values.get("dtm") or 0),
                                  int(values.get("harvest_window") or 0))["end_harvest"]
        except (TypeError, ValueError):
            raise DBGardenError("Date de fin de plante pérenne invalide.") from None
        if end < date.fromisoformat(first):
            raise DBGardenError("La date de fin doit suivre la première fin de récolte.")
    try:
        date.fromisoformat(str(planting_date).strip())
    except (TypeError, ValueError):
        raise DBGardenError("Date de plantation invalide.") from None
    # Repiquage optionnel (Mes plants uniquement) : entre 1 jour et la durée de pépinière.
    try:
        repot = int(float(values.get("repot_days") or 0))
    except (TypeError, ValueError):
        raise DBGardenError("Délai de repiquage invalide.") from None
    if repot < 0:
        raise DBGardenError("Le délai de repiquage ne peut pas être négatif.")
    if planting_type == 2 and repot > 0:
        if repot > int(float(values.get("dtt", 0) or 0)):
            raise DBGardenError("Le repiquage doit avoir lieu avant la plantation "
                            "(délai ≤ jours en pépinière).")


def day_of_year_fraction(iso: str, year: int) -> float:
    d = date.fromisoformat(str(iso).strip())
    start = date(int(year), 1, 1)
    end = date(int(year), 12, 31)
    if d < start:
        return 0.0
    if d > end:
        return 1.0
    return (d - start).days / ((end - start).days or 365)


def month_grid_svg(year: int, width: int, height: int) -> list[str]:
    """Grille mensuelle partagée par les diagrammes annuels."""
    start = date(int(year), 1, 1)
    days_year = (date(int(year), 12, 31) - start).days + 1
    labels = ("janv.", "févr.", "mars", "avr.", "mai", "juin",
              "juil.", "août", "sept.", "oct.", "nov.", "déc.")
    parts = []
    for month in range(1, 13):
        days_before = (date(int(year), month, 1) - start).days
        x = width * days_before / days_year
        parts.append(f'<text x="{x:.2f}" y="18" font-size="11" font-weight="700" fill="#000">'
                     f'{html.escape(labels[month - 1])}</text>')
        parts.append(f'<line x1="{x:.2f}" y1="24" x2="{x:.2f}" y2="{height}" stroke="#ddd"/>')
    return parts


def _same_day(day: date, years: int) -> date:
    try:
        return day.replace(year=day.year + years)
    except ValueError:                       # 29 février
        return day.replace(year=day.year + years, day=28)


def perennial_harvests(row: dict, year: int) -> list[tuple[str, str]]:
    """Fenêtres de récolte d'une pérenne pour `year` : celles de la 1re année, aux mêmes dates."""
    try:
        beg = date.fromisoformat(str(row["beg_harvest_date"])[:10])
        end = date.fromisoformat(str(row["end_harvest_date"])[:10])
        limit = date.fromisoformat(str(row["perennial_end"])[:10])
    except (KeyError, TypeError, ValueError):
        return []
    result = []
    for n in range(0, max(0, limit.year - beg.year) + 2):
        a, b = _same_day(beg, n), min(_same_day(end, n), limit)
        if a <= limit and b >= date(int(year), 1, 1) and a <= date(int(year), 12, 31):
            result.append((a.isoformat(), b.isoformat()))
    return result


def bar_segments(row: dict, year: int) -> list[dict]:
    if row.get("perennial_end"):
        return _perennial_segments(row, year)
    ptype = int(row.get("planting_type") or 0)
    boundaries = [
        ("pepiniere", row.get("sowing_date"), row.get("planting_date")) if ptype == 2 else None,
        ("croissance", row.get("planting_date"), row.get("beg_harvest_date")),
        ("recolte", row.get("beg_harvest_date"), row.get("end_harvest_date")),
    ]
    out = []
    for item in boundaries:
        if item is None:
            continue
        kind, start, end = item
        if not start or not end:
            continue
        x0 = day_of_year_fraction(start, year)
        x1 = day_of_year_fraction(end, year)
        if x1 > x0:
            out.append({"kind": kind, "x0": x0, "x1": x1})
    return out


def _perennial_segments(row: dict, year: int) -> list[dict]:
    """Pépinière et croissance une fois, occupation jusqu'à la fin, récoltes chaque année."""
    ptype = int(row.get("planting_type") or 0)
    spans = [("pepiniere", row.get("sowing_date"), row.get("planting_date")) if ptype == 2 else None,
             ("croissance", row.get("planting_date"), row.get("perennial_end"))]
    spans += [("recolte", a, b) for a, b in perennial_harvests(row, year)]
    out = []
    for item in spans:
        if item is None or not item[1] or not item[2]:
            continue
        kind, start, end = item
        x0, x1 = day_of_year_fraction(start, year), day_of_year_fraction(end, year)
        if x1 > x0:
            out.append({"kind": kind, "x0": x0, "x1": x1})
    return out


def _natural(text: str) -> list:
    """Clé de tri « humaine » : T1R2 avant T1R10."""
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", text.lower())]


def group_by_parcel(rows: list[dict], places: dict[int, list[tuple[str, str]]]) -> list[dict]:
    """Trie les séries par parcelle puis planche, avec une ligne séparatrice par parcelle.

    `places` : planting_id → [(parcelle, planche)]. Une série à cheval sur plusieurs
    parcelles apparaît une seule fois, dans la première.
    """
    def key(row):
        found = places.get(row.get("planting_id"))
        if not found:
            return (1, [], "", [], row.get("planting_date") or "")
        parcel, bed = min(found, key=lambda p: (_natural(p[0]), _natural(p[1])))
        return (0, _natural(parcel), parcel, _natural(bed), row.get("planting_date") or "")

    out, current = [], None
    for row in sorted(rows, key=key):
        parcel = key(row)[2]
        if parcel != current:
            current = parcel
            if not parcel:
                label = "Sans parcelle"
            elif parcel.lower().startswith("parcelle"):
                label = parcel
            else:
                label = f"Parcelle {parcel}"
            out.append({"separator": label})
        out.append(row)
    return out


def build_plan_svg(rows: list[dict], year: int, today: str,
                   width: int = 900, row_height: int = 22,
                   show_weeks: bool = True) -> str:
    header_h = HEADER_HEIGHT
    chart_width = width
    total_width = chart_width
    height = header_h + len(rows) * row_height
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{total_width}" height="{height}" '
        f'viewBox="0 0 {total_width} {height}" role="img">',
    ]
    parts.extend(month_grid_svg(year, chart_width, height))
    for i, row in enumerate(rows):
        y = header_h + i * row_height
        if row.get("separator"):            # bande entre deux parcelles
            parts.append(f'<rect class="plan-separator" x="0" y="{y}" width="{chart_width}" '
                         f'height="{row_height}" fill="#c9ddb8"/>')
            continue
        crop = str(row.get("crop") or "")
        variety = str(row.get("variety") or "")
        crop_color = str(row.get("crop_color") or DEFAULT_CROP_COLOR)
        planting = row.get("planting_date")
        beg = row.get("beg_harvest_date")
        end = row.get("end_harvest_date")
        planting_id = row.get("planting_id")
        title = f"{crop} — {variety}"
        try:
            pd = date.fromisoformat(planting) if planting else None
            bd = date.fromisoformat(beg) if beg else None
            ed = date.fromisoformat(end) if end else None
            if pd and bd and ed:
                title = (f"{crop} : plantation S{pd.isocalendar().week} "
                         f"→ récolte S{bd.isocalendar().week}–S{ed.isocalendar().week}")
                if row.get("perennial_end"):
                    title += f" (pérenne jusqu'au {row['perennial_end'][:10]}, récolte chaque année)"
        except (TypeError, ValueError):
            pass
        # Groupe interactif : barres + libellés de semaines (glisser pour décaler la série)
        planting_attr = html.escape(str(planting or ""), quote=True)
        pid_attr = html.escape(str(planting_id if planting_id is not None else ""), quote=True)
        parts.append(
            f'<g class="plan-series-bar" data-planting-id="{pid_attr}" '
            f'data-planting-date="{planting_attr}" data-year="{int(year)}" '
            f'data-chart-width="{chart_width}" style="cursor:grab">'
            f'<title>{html.escape(title)} — glisser pour décaler</title>')
        for seg in bar_segments(row, year):
            x0 = seg["x0"] * chart_width
            x1 = seg["x1"] * chart_width
            if seg["kind"] == "pepiniere":
                stroke = html.escape(crop_color, quote=True)
                parts.append(
                    f'<line x1="{x0:.2f}" y1="{y + 5}" x2="{x0:.2f}" '
                    f'y2="{y + row_height - 5}" stroke="{stroke}" stroke-width="2"/>'
                    f'<line x1="{x0:.2f}" y1="{y + row_height / 2:.2f}" '
                    f'x2="{x1:.2f}" y2="{y + row_height / 2:.2f}" '
                    f'stroke="{stroke}" stroke-width="2"/>')
                repot = row.get("repot_date")
                if repot:
                    try:
                        repot_date = date.fromisoformat(str(repot)[:10])
                    except (TypeError, ValueError):
                        repot_date = None
                    if repot_date and repot_date.year == int(year):
                        rx = day_of_year_fraction(repot, year) * chart_width
                        if x0 <= rx <= x1:
                            parts.append(
                                f'<circle cx="{rx:.2f}" cy="{y + row_height / 2:.2f}" r="4.5" '
                                f'fill="{stroke}" stroke="#fff" stroke-width="1.5">'
                                f'<title>Repiquage S{repot_date.isocalendar().week} : '
                                f'{repot_date.strftime("%d-%m-%Y")}</title></circle>')
            else:
                fill = html.escape(_phase_color(crop_color, seg["kind"]), quote=True)
                parts.append(
                    f'<rect x="{x0:.2f}" y="{y + 5}" width="{max(1, x1-x0):.2f}" '
                    f'height="{row_height-10}" fill="{fill}" rx="3"/>')
            if seg["x0"] == 0.0:
                parts.append(
                    f'<text x="{x0 + 2:.2f}" y="{y + 16}" font-size="10" fill="#555">◀</text>')
            if seg["x1"] == 1.0:
                parts.append(
                    f'<text x="{x1 - 12:.2f}" y="{y + 16}" font-size="10" fill="#555">▶</text>')
        if show_weeks:
            planting_type = int(row.get("planting_type") or 0)
            transitions = [row.get("sowing_date") or row.get("planting_date")]
            if planting_type == 2:
                transitions.append(row.get("planting_date"))
            if row.get("perennial_end"):
                for a, b in perennial_harvests(row, year):
                    transitions.extend((a, b))
                transitions.append(row.get("perennial_end"))
            else:
                transitions.extend((row.get("beg_harvest_date"), row.get("end_harvest_date")))
            labeled_dates = set()
            for transition in transitions:
                if not transition or transition in labeled_dates:
                    continue
                labeled_dates.add(transition)
                try:
                    transition_date = date.fromisoformat(str(transition)[:10])
                except (TypeError, ValueError):
                    continue
                if transition_date.year != int(year):
                    continue
                x = day_of_year_fraction(transition, year) * chart_width
                week = transition_date.isocalendar().week
                parts.append(
                    f'<text x="{x + 3:.2f}" y="{y + 24}" font-size="14" font-weight="600" '
                    f'fill="#222" paint-order="stroke" stroke="#fff" stroke-width="3">'
                    f'S{week}<title>Semaine {week} : {transition_date.strftime("%d-%m-%Y")}</title></text>')
        parts.append("</g>")
    try:
        today_date = date.fromisoformat(str(today).strip())
        if today_date.year == int(year):
            tx = day_of_year_fraction(today, year) * chart_width
            parts.append(f'<line x1="{tx:.2f}" y1="24" x2="{tx:.2f}" y2="{height}" '
                         f'stroke="#d32f2f" stroke-width="2"/>')
    except (TypeError, ValueError):
        pass
    parts.append("</svg>")
    return "".join(parts)


def _source_label(s: dict) -> str:
    year = f" ({s['year']})" if s.get("year") else ""
    return f"{s['variety']}{year}" + ("" if s.get("same_variety") else ", même espèce")


def sale_defaults_note(defaults: dict | None) -> str:
    """Phrase indiquant d'où viennent le prix et le rendement préremplis (vide si rien n'a été rempli)."""
    if not defaults:
        return ""
    price, yld = defaults.get("price_source"), defaults.get("yield_source")
    if price and yld and price == yld:
        return f"Prérempli d'après {_source_label(price)}."
    parts = ([f"prix d'après {_source_label(price)}"] if price else []) + (
        [f"rendement d'après {_source_label(yld)}"] if yld else [])
    return ("Prérempli : " + " · ".join(parts) + ".") if parts else ""


CULTURE_LABELS = {"dtm": "jours jusqu'à récolte", "harvest_window": "fenêtre de récolte",
                  "spacing_plants": "espacement"}


def culture_defaults_note(defaults: dict | None) -> str:
    """Phrase indiquant d'où viennent le calendrier et l'implantation préremplis."""
    if not defaults:
        return ""
    text = f"Calendrier et implantation préremplis d'après {_source_label(defaults['source'])}."
    done = [f"{CULTURE_LABELS[f]} d'après {_source_label(s)}"
            for f, s in defaults.get("completed", {}).items()]
    return text + (" Complété : " + " · ".join(done) + "." if done else "")
