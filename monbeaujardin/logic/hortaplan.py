"""Calendrier Hortaplan (calendrier_hortaplan.json) décodé pour l'aide du formulaire de série."""
from __future__ import annotations

import calendar
import copy
import datetime
import html
import json
import os
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

from monbeaujardin.paths import DATA_DIR

# DBGARDEN_HORTAPLAN permet de placer le fichier (modifiable depuis les Paramètres) sur un volume Docker.
PATH = Path(os.environ.get("DBGARDEN_HORTAPLAN") or DATA_DIR / "calendrier_hortaplan.json")
MONTHS = ["janv.", "févr.", "mars", "avr.", "mai", "juin",
          "juil.", "août", "sept.", "oct.", "nov.", "déc."]
STEPS = {                     # libellé lisible et ordre d'affichage
    "semis_sous_abri": ("Semis sous abri", 0),
    "semis_en_pleine_terre": ("Semis en pleine terre", 1),
    "mise_en_place_des_plants": ("Mise en place des plants", 2),
    "plantation": ("Plantation", 3),
}
def normalize(text: str) -> str:
    text = unicodedata.normalize("NFD", str(text).lower())
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


@lru_cache(maxsize=1)
def load() -> dict:
    return json.loads(PATH.read_text(encoding="utf-8"))


def lines_for(crop: str) -> list[dict]:
    """Lignes du fichier pour une culture : les clés sont les noms exacts de la base."""
    wanted = normalize(crop)
    for key, lines in load()["cultures"].items():
        if normalize(key) == wanted:
            return lines
    return []


def semis_data(crop: str) -> list[dict]:
    """Fiches de semis du fichier pour une culture (clés normalisées comme lines_for)."""
    wanted = normalize(crop)
    for key, block in load().get("semis", {}).items():
        if normalize(key) == wanted:
            return block.get("donnees", [])
    return []


def semis_source_note() -> str:
    """Source des données de semis (texte du bloc source_semis, vide si absent)."""
    return load().get("source_semis", {}).get("source", "")


def germination_data(crop: str) -> list[dict]:
    """Fiches de germination du fichier pour une culture (clés normalisées comme lines_for)."""
    wanted = normalize(crop)
    for key, block in load().get("germination", {}).items():
        if normalize(key) == wanted:
            return block.get("donnees", [])
    return []


def germination_source_note() -> str:
    """Source des données de germination (texte du bloc source_germination, vide si absent)."""
    return load().get("source_germination", {}).get("source", "")


def day_label(point: dict) -> str:
    day, month = (int(x) for x in point["jour_mois"].split("-"))
    text = f"{day} {MONTHS[month - 1]}"
    return text + (" (année suivante)" if point.get("decalage_annee") else "")


def window_label(window: dict | None) -> str:
    if not window or not window.get("debut") or not window.get("fin"):
        return "—"       # pas de récolte pour cette ligne
    return f"{day_label(window['debut'])} → {day_label(window['fin'])}"


def decode(crop: str) -> list[dict]:
    """[{name, lines:[...]}] : un groupe par variante (courge butternut, potimarron…)."""
    groups: dict[str | None, list[dict]] = {}
    for line in sorted(lines_for(crop), key=lambda l: (
            STEPS.get(l["etape"], (l["etape"], 9))[1], l["id"])):
        groups.setdefault(line.get("variante"), []).append(line)
    return [{
        "variant": variant,
        "name": crop if not variant else f"{crop} — {variant}",
        "lines": [{
            "step": STEPS.get(l["etape"], (l["etape"], 9))[0],
            "window": window_label(l.get("fenetre_etape")),
            "harvest": window_label(l.get("fenetre_recolte")),
            "window_extra": window_extra(l.get("fenetre_etape")),
            "harvest_extra": window_extra(l.get("fenetre_recolte")),
            "bar": row_bar_svg(to_row(l), 300),
            "starred": bool(l.get("indicateur_final")),            # « récolte tardive possible »
            "row": to_row(l),                                   # ligne à plat, pour « Utiliser » (aide du formulaire de série)
            "under_cover": l["etape"] == "semis_sous_abri",
        } for l in lines],
    } for variant, lines in sorted(groups.items(), key=lambda g: (g[0] is not None, g[0] or ""))]


def source_note() -> str:
    data = load()
    place = data.get("localisation", {})
    return (f"Calendrier de référence — {place.get('nom', '')} ({place.get('departement', '')}), "
            f"altitude {place.get('altitude_m', '?')} m. Fenêtres récurrentes, sans année fixe.")


# ---------------------------------------------------------------------------------------------
# Durées, semaines et graphique des périodes
# ---------------------------------------------------------------------------------------------
GREY = "#9e9e9e"


def window_days(start, start_next, end, end_next) -> int | None:
    """Durée d'une fenêtre en jours, bornes comprises (1er → 31 mars : 31). None si la fenêtre est incomplète
    ou invalide. Les fenêtres n'ont pas d'année : on compte dans une année de 365 jours."""
    try:
        first = _ordinal(parse_day_month(start), bool(start_next))
        last = _ordinal(parse_day_month(end), bool(end_next))
    except HortaplanError:
        return None
    return last - first + 1 if last >= first else None


def _iso_week(day_month: str, next_year: bool, year: int) -> int:
    day, month = (int(x) for x in day_month.split("-"))
    year += 1 if next_year else 0
    return datetime.date(year, month, min(day, calendar.monthrange(year, month)[1])).isocalendar().week


def window_info(start, start_next, end, end_next, year: int | None = None) -> dict | None:
    """Durée en jours et semaines (ISO) de début et de fin d'une fenêtre, pour l'année donnée (par défaut
    l'année en cours : les numéros de semaine varient d'une année à l'autre)."""
    days = window_days(start, start_next, end, end_next)
    if days is None:
        return None
    year = year or datetime.date.today().year
    begin, finish = parse_day_month(start), parse_day_month(end)
    return {"days": days, "start": begin, "end": finish,
            "start_week": _iso_week(begin, bool(start_next), year), "end_week": _iso_week(finish, bool(end_next), year)}


def window_summary(start, start_next, end, end_next, year: int | None = None) -> str:
    """« du 01-03 (S9) au 31-03 (S13) · 31 jours » (vide si la fenêtre est incomplète ou invalide)."""
    info = window_info(start, start_next, end, end_next, year)
    if not info:
        return ""
    after = ", année suivante" if end_next else ""
    before = ", année suivante" if start_next else ""
    return (f"du {info['start']} (S{info['start_week']}{before}) au {info['end']} (S{info['end_week']}{after}) · "
            f"{info['days']} jour{'s' if info['days'] > 1 else ''}")


def window_extra(window: dict | None, year: int | None = None) -> str:
    """Semaines et durée d'une fenêtre du fichier : « S41 → S51 · 76 j » (« — » sans fenêtre)."""
    if not window or not window.get("debut") or not window.get("fin"):
        return "—"
    begin, finish = window["debut"], window["fin"]
    info = window_info(begin["jour_mois"], begin.get("decalage_annee"), finish["jour_mois"],
                       finish.get("decalage_annee"), year)
    return f"S{info['start_week']} → S{info['end_week']} · {info['days']} j" if info else "—"


def _segments(first: int, last: int) -> list[tuple[int, int]]:
    """Tronçons (début, fin) en jours de 0 à 365 d'une période de rang first..last (1er janvier = 1, +365 par année
    suivante). Passé le 31 décembre, la période continue en janvier (à gauche du graphique) ; une période d'un an
    ou plus remplit tout le graphique."""
    if last - first + 1 >= YEAR_DAYS:
        return [(0, YEAR_DAYS)]
    shift = (first - 1) // YEAR_DAYS * YEAR_DAYS
    first, last = first - shift, last - shift
    if last > YEAR_DAYS:
        return [(first - 1, YEAR_DAYS), (0, last - YEAR_DAYS)]
    return [(first - 1, last)]


def _render_bars(drawn: list[tuple], width: int) -> str:
    """Dessine le graphique : ``drawn`` = [(libellé, tronçons ou None, infobulle)]. Vide si rien à dessiner."""
    if not any(segments for _, segments, _ in drawn):
        return ""
    gutter, head, row_h = 62, 12, 13
    plot = width - gutter - 2
    height = head + row_h * len(drawn) + 2

    def x(day: float) -> float:
        return round(gutter + plot * day / YEAR_DAYS, 1)

    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" '
             f'height="{height}" role="img" aria-label="Périodes du calendrier" '
             f'style="max-width:100%;height:auto;display:block">']
    for month in range(12):
        left, right = x(MONTH_STARTS[month]), x(MONTH_STARTS[month] + MONTH_DAYS[month])
        if month % 2 == 0:
            parts.append(f'<rect x="{left}" y="0" width="{round(right - left, 1)}" height="{height}" '
                         f'fill="currentColor" opacity="0.07"/>')
        parts.append(f'<text x="{round((left + right) / 2, 1)}" y="9" font-size="9" text-anchor="middle" '
                     f'fill="currentColor" opacity="0.75">{MONTH_INITIALS[month]}</text>')
    for index, (label, segments, text) in enumerate(drawn):
        top = head + index * row_h
        parts.append(f'<text x="2" y="{top + 9}" font-size="9" fill="currentColor" opacity="0.75">'
                     f'{html.escape(label)}</text>')
        for begin, finish in segments or []:
            parts.append(f'<rect x="{x(begin)}" y="{top + 2}" width="{max(2.0, round(x(finish) - x(begin), 1))}" '
                         f'height="9" rx="1.5" fill="{GREY}"><title>{html.escape(text)}</title></rect>')
    parts.append("</svg>")
    return "".join(parts)


def bar_svg(periods: list[dict], width: int = 420) -> str:
    """Petit graphique en barres de périodes récurrentes : une colonne par mois (J F M A M J J A S O N D), une
    barre grise par période. ``periods`` : [{label, start, start_next, end, end_next}] en jour-mois ; une période
    invalide ou vide laisse sa ligne sans barre. Vide si aucune période n'est valide."""
    drawn = []
    for period in periods:
        days = window_days(period.get("start"), period.get("start_next"), period.get("end"), period.get("end_next"))
        if days is None:
            drawn.append((period["label"], None, None))
            continue
        first = _ordinal(parse_day_month(period["start"]), bool(period.get("start_next")))
        last = _ordinal(parse_day_month(period["end"]), bool(period.get("end_next")))
        text = (f"{period['label']} : du {parse_day_month(period['start'])} au {parse_day_month(period['end'])}, "
                f"{days} jour{'s' if days > 1 else ''}")
        drawn.append((period["label"], _segments(first, last), text))
    return _render_bars(drawn, width)


def dates_bar_svg(periods: list[dict], width: int = 420) -> str:
    """Même graphique pour de vraies dates (celles d'une série) : ``periods`` = [{label, start, end}] en ISO.
    Les mois sont ceux de l'année civile ; une période qui passe le 31 décembre continue en janvier."""
    parsed = []
    for period in periods:
        try:
            first = datetime.date.fromisoformat(str(period["start"])[:10])
            last = datetime.date.fromisoformat(str(period["end"])[:10])
        except (TypeError, ValueError, KeyError):
            first = last = None
        parsed.append((period["label"], first, last if first and last and last >= first else None))
    starts = [first for _, first, last in parsed if last]
    if not starts:
        return ""
    base = min(starts).year

    def rank(day: datetime.date) -> int:
        return MONTH_STARTS[day.month - 1] + min(day.day, MONTH_DAYS[day.month - 1]) + YEAR_DAYS * (day.year - base)

    drawn = []
    for label, first, last in parsed:
        if not last:
            drawn.append((label, None, None))
            continue
        days = (last - first).days + 1
        drawn.append((label, _segments(rank(first), rank(last)),
                      f"{label} : du {first.strftime('%d-%m-%Y')} au {last.strftime('%d-%m-%Y')}, "
                      f"{days} jour{'s' if days > 1 else ''}"))
    return _render_bars(drawn, width)


def row_bar_svg(row: dict, width: int = 420) -> str:
    """Graphique des deux périodes d'une ligne de formulaire (étape, récolte)."""
    return bar_svg([
        {"label": "Étape", "start": row.get("step_start"), "start_next": row.get("step_start_next"),
         "end": row.get("step_end"), "end_next": row.get("step_end_next")},
        {"label": "Récolte", "start": row.get("harvest_start"), "start_next": row.get("harvest_start_next"),
         "end": row.get("harvest_end"), "end_next": row.get("harvest_end_next")}], width)


# ---------------------------------------------------------------------------------------------
# Édition du calendrier de référence (Paramètres → espèce sélectionnée)
# ---------------------------------------------------------------------------------------------
class HortaplanError(ValueError):
    """Saisie invalide dans le calendrier de référence (message prêt à afficher)."""


STEP_LABELS = {key: label for key, (label, _) in STEPS.items()}
FINAL_CODES = {0: "aucun_asterisque", 1: "recolte_marquee_avec_asterisque"}   # indicateur_final → libellé


def parse_day_month(text) -> str:
    """Saisie « 9-10 », « 09/10 » ou « 09.10 » → « 09-10 » (jour-mois d'une fenêtre récurrente).

    Le 29 février est accepté : les fenêtres n'ont pas d'année fixe.
    """
    m = re.fullmatch(r"\s*(\d{1,2})[-/.](\d{1,2})\s*", str(text or ""))
    if m:
        day, month = int(m[1]), int(m[2])
        try:
            datetime.date(2024, month, day)             # 2024 est bissextile
            return f"{day:02d}-{month:02d}"
        except ValueError:
            pass
    raise HortaplanError(f"« {str(text).strip()} » n'est pas un jour-mois valide (attendu JJ-MM, par exemple 15-03).")


MONTH_DAYS = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)            # année de référence : non bissextile
MONTH_STARTS = tuple(sum(MONTH_DAYS[:i]) for i in range(12))             # jours écoulés avant le 1er de chaque mois
MONTH_INITIALS = "JFMAMJJASOND"
YEAR_DAYS = 365


def _ordinal(day_month: str, next_year: bool) -> int:
    """Rang du jour dans l'année de référence (1er janvier = 1) ; +365 pour l'année suivante.
    Le 29 février (accepté à la saisie) compte comme le 28."""
    day, month = (int(x) for x in day_month.split("-"))
    return MONTH_STARTS[month - 1] + min(day, MONTH_DAYS[month - 1]) + (YEAR_DAYS if next_year else 0)


def _point(text, next_year: bool) -> dict:
    return {"jour_mois": parse_day_month(text), "decalage_annee": 1 if next_year else 0}


def _window(start, start_next, end, end_next, label: str, optional: bool) -> dict | None:
    if optional and not str(start or "").strip() and not str(end or "").strip():
        return {"debut": None, "fin": None}             # pas de récolte pour cette ligne
    if not str(start or "").strip() or not str(end or "").strip():
        raise HortaplanError(f"{label} : le début et la fin sont obligatoires.")
    begin, finish = _point(start, start_next), _point(end, end_next)
    if _ordinal(finish["jour_mois"], finish["decalage_annee"]) < _ordinal(begin["jour_mois"], begin["decalage_annee"]):
        raise HortaplanError(f"{label} : la fin ({day_label(finish)}) précède le début ({day_label(begin)}). "
                             "Cochez « année suivante » si la fenêtre passe le 31 décembre.")
    return {"debut": begin, "fin": finish}


def _code_of(mapping: dict, label: str) -> int:
    for code, name in mapping.items():
        if name == label:
            return int(code)
    raise HortaplanError(f"Code inconnu pour « {label} ».")


def to_line(row: dict, line_id: int, codes: dict | None = None) -> dict:
    """Ligne de formulaire (à plat) → ligne du fichier JSON, dans l'ordre habituel des clés.

    Les champs dérivés (``etape_code``, ``indicateur_final_libelle``) sont recalculés pour rester cohérents
    avec ce qui est choisi dans le formulaire.
    """
    codes = codes or load()["codes"]
    step = row.get("etape")
    if step not in STEPS:
        raise HortaplanError("Choisis une étape.")
    final = 1 if row.get("indicateur_final") else 0
    line: dict = {"id": int(line_id)}
    if str(row.get("variante") or "").strip():
        line["variante"] = str(row["variante"]).strip()
    line.update({
        "etape": step,
        "etape_code": _code_of(codes["etape"], step),
        "fenetre_etape": _window(row.get("step_start"), row.get("step_start_next"),
                                 row.get("step_end"), row.get("step_end_next"),
                                 f"{STEP_LABELS[step]} (fenêtre de l'étape)", optional=False),
        "fenetre_recolte": _window(row.get("harvest_start"), row.get("harvest_start_next"),
                                   row.get("harvest_end"), row.get("harvest_end_next"),
                                   f"{STEP_LABELS[step]} (fenêtre de récolte)", optional=True),
        "indicateur_final": final,
        "indicateur_final_libelle": FINAL_CODES[final],
    })
    return line


def _flat_point(point: dict | None) -> tuple[str, bool]:
    return ((point or {}).get("jour_mois") or "", bool((point or {}).get("decalage_annee")))


def to_row(line: dict) -> dict:
    """Ligne du fichier JSON → ligne de formulaire à plat (inverse de ``to_line``)."""
    step = line.get("fenetre_etape") or {}
    harvest = line.get("fenetre_recolte") or {}
    s0, s0n = _flat_point(step.get("debut"))
    s1, s1n = _flat_point(step.get("fin"))
    h0, h0n = _flat_point(harvest.get("debut"))
    h1, h1n = _flat_point(harvest.get("fin"))
    return {
        "id": line.get("id"), "variante": line.get("variante") or "", "etape": line["etape"],
        "step_start": s0, "step_start_next": s0n, "step_end": s1, "step_end_next": s1n,
        "harvest_start": h0, "harvest_start_next": h0n, "harvest_end": h1, "harvest_end_next": h1n,
        "indicateur_final": bool(line.get("indicateur_final")),
    }


def blank_row() -> dict:
    """Ligne vide proposée par « Ajouter une ligne »."""
    return {"id": None, "variante": "", "etape": "plantation", "step_start": "", "step_start_next": False,
            "step_end": "", "step_end_next": False, "harvest_start": "", "harvest_start_next": False,
            "harvest_end": "", "harvest_end_next": False, "indicateur_final": False}


def crop_key(crop: str) -> str | None:
    """Clé exacte du fichier pour une culture (comparaison sans accents ni casse), ou None."""
    wanted = normalize(crop)
    return next((key for key in load()["cultures"] if normalize(key) == wanted), None)


def editable_rows(crop: str) -> list[dict]:
    """Lignes de la culture, à plat et dans l'ordre du fichier (copies : on peut les modifier)."""
    return [to_row(line) for line in lines_for(crop)]


def save_crop(crop: str, rows: list[dict]) -> int:
    """Remplace toutes les lignes d'une culture, valide tout avant d'écrire, et retourne leur nombre.

    Les identifiants (numérotés par culture) sont conservés ; une nouvelle ligne prend le suivant.
    Rien n'est écrit si une ligne est invalide. Sans ligne, la culture disparaît du fichier.
    """
    data = copy.deepcopy(load())
    codes = data["codes"]
    taken = {int(r["id"]) for r in rows if r.get("id") not in (None, "")}
    next_id = max(taken, default=0) + 1
    lines = []
    for number, row in enumerate(rows, start=1):
        has_id = row.get("id") not in (None, "")
        line_id = int(row["id"]) if has_id else next_id
        next_id += 0 if has_id else 1
        try:
            lines.append(to_line(row, line_id, codes))
        except HortaplanError as exc:
            raise HortaplanError(f"Ligne {number} : {exc}") from None
    key = crop_key(crop) or crop
    if lines:
        data["cultures"][key] = lines
    else:
        data["cultures"].pop(key, None)
    _write(data)
    return len(lines)


def _write(data: dict) -> None:
    """Écriture atomique, même mise en forme que le fichier d'origine (pas de diff parasite)."""
    text = json.dumps(data, indent=2, ensure_ascii=False)
    tmp = PATH.with_name(PATH.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, PATH)
    load.cache_clear()


# ---------------------------------------------------------------------------------------------
# « Utiliser » une ligne du calendrier de référence pour une série
# ---------------------------------------------------------------------------------------------
def _date_of(base_year: int, day_month: str, shift: int) -> datetime.date:
    day, month = (int(x) for x in day_month.split("-"))
    year = base_year + shift
    return datetime.date(year, month, min(day, calendar.monthrange(year, month)[1]))


def _next_year(day: datetime.date) -> datetime.date:
    year = day.year + 1
    return datetime.date(year, day.month, min(day.day, calendar.monthrange(year, day.month)[1]))


def _shown(day: datetime.date) -> str:
    return f"{day.strftime('%d-%m-%Y')} (S{day.isocalendar().week})"


def plan_from_line(row: dict, *, current_type: int = 1, dtt: int = 0, year: int | None = None,
                   today: datetime.date | None = None) -> dict:
    """Valeurs d'une série déduites d'une ligne du calendrier de référence (ligne à plat, voir ``to_row``).

    - la **date de la ligne** est le début de la fenêtre de l'étape : plantation (ou semis direct) ; pour un
      « semis sous abri », c'est le semis et la plantation est décalée des jours de pépinière ``dtt`` ;
    - le **type** de série suit l'étape : semis en pleine terre → semis direct ; semis sous abri → mes plants ; mise en
      place des plants → mes plants si la série était en semis direct ; plantation → inchangé ;
    - **récolte** : ``dtm`` (jours jusqu'à récolte) et ``harvest_window`` (fenêtre en jours) sont calculés pour que
      le début et la fin de récolte de la série coïncident avec la fenêtre de la ligne. Une récolte qui tombe avant
      la plantation dans le calendrier (ail planté en octobre, récolté en juin) a lieu l'année suivante : elle est
      reportée d'un an et une remarque le dit. ``None`` si la ligne n'a pas de récolte ;
    - ``year`` : année du début de fenêtre (celle de la série qu'on modifie) ; sans elle, la prochaine occurrence
      à partir d'``today``.

    Rend planting_type, planting_date, sowing_date, dtm, harvest_window, harvest_start, harvest_end, notes, summary.
    """
    step = row.get("etape")
    if step not in STEPS:
        raise HortaplanError("Cette ligne n'a pas d'étape.")
    if not str(row.get("step_start") or "").strip():
        raise HortaplanError("Cette ligne n'a pas de date de début d'étape.")
    today = today or datetime.date.today()
    start_text, start_shift = parse_day_month(row["step_start"]), 1 if row.get("step_start_next") else 0
    if year is None:
        year = today.year
        if _date_of(year, start_text, 0) < today:
            year += 1
    base = year - start_shift
    first = _date_of(base, start_text, start_shift)
    current_type, dtt = int(current_type or 1), max(0, int(dtt or 0))
    if step == "semis_en_pleine_terre":
        planting_type, planting = 1, first
    elif step == "semis_sous_abri":
        planting_type, planting = 2, first + datetime.timedelta(days=dtt)
    elif step == "mise_en_place_des_plants":
        planting_type, planting = (2 if current_type == 1 else current_type), first
    else:
        planting_type, planting = current_type, first
    sowing = (first if step == "semis_sous_abri" else
              planting if planting_type == 1 else
              planting - datetime.timedelta(days=dtt) if planting_type == 2 else None)

    notes, dtm, window, harvest_start, harvest_end = [], None, None, None, None
    if str(row.get("harvest_start") or "").strip() and str(row.get("harvest_end") or "").strip():
        harvest_start = _date_of(base, parse_day_month(row["harvest_start"]), 1 if row.get("harvest_start_next") else 0)
        harvest_end = _date_of(base, parse_day_month(row["harvest_end"]), 1 if row.get("harvest_end_next") else 0)
        if harvest_start < planting:
            harvest_start = _next_year(harvest_start)
            notes.append("récolte l'année suivante (elle tombe avant la plantation dans le calendrier)")
        while harvest_end < harvest_start:
            harvest_end = _next_year(harvest_end)
        dtm, window = (harvest_start - planting).days, (harvest_end - harvest_start).days
    else:
        notes.append("pas de récolte dans cette ligne : délai et fenêtre de récolte inchangés")

    from monbeaujardin.logic.plan_sheet import PLANTING_TYPES
    parts = [PLANTING_TYPES.get(planting_type, "")]
    if planting_type == 2 and sowing:
        parts.append(f"semis {_shown(sowing)}")
    parts.append(f"{'semis' if planting_type == 1 else 'plantation'} {_shown(planting)}")
    if harvest_start:
        parts.append(f"récolte du {_shown(harvest_start)} au {_shown(harvest_end)}")
    return {"planting_type": planting_type, "planting_date": planting.isoformat(),
            "sowing_date": sowing.isoformat() if sowing else None, "dtm": dtm, "harvest_window": window,
            "harvest_start": harvest_start.isoformat() if harvest_start else None,
            "harvest_end": harvest_end.isoformat() if harvest_end else None,
            "notes": notes, "summary": " · ".join(p for p in parts if p)}
