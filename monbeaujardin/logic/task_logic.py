"""Logique pure du calendrier des tâches (sans NiceGUI ni base de données)."""
from __future__ import annotations

import calendar
from datetime import date, timedelta

# Tâches qui définissent les dates d'une série (semis direct, semis en pépinière, plantation) :
# les supprimer casserait le plan de culture, on interdit donc leur suppression.
PLANTING_TASK_TYPES = (1, 2, 3)

DONE, TODO, LATE = "done", "todo", "late"


def week_bounds(year: int, week: int) -> tuple[str, str]:
    """Lundi et dimanche (ISO) de la semaine ISO donnée."""
    monday = date.fromisocalendar(int(year), int(week), 1)
    return monday.isoformat(), (monday + timedelta(days=6)).isoformat()


def iso_week(today: date | None = None) -> tuple[int, int]:
    c = (today or date.today()).isocalendar()
    return c.year, c.week


def shift_week(year: int, week: int, delta: int) -> tuple[int, int]:
    monday = date.fromisocalendar(int(year), int(week), 1) + timedelta(weeks=delta)
    c = monday.isocalendar()
    return c.year, c.week


def clamp_week(year: int, week: int) -> tuple[int, int]:
    """Ramène une saisie libre (semaine 0 ou 60…) à une semaine ISO valide de l'année."""
    last = date(int(year), 12, 28).isocalendar().week
    return int(year), max(1, min(int(week), last))


def shift_date(iso: str, days: int) -> str:
    return (date.fromisoformat(str(iso)[:10]) + timedelta(days=int(days))).isoformat()


def status(task: dict, today: date | None = None) -> str:
    if task.get("completed_date"):
        return DONE
    today_iso = (today or date.today()).isoformat()
    return LATE if str(task["assigned_date"])[:10] < today_iso else TODO


def visible_in_week(task: dict, monday: str, sunday: str, today: date | None = None) -> bool:
    """Une tâche faite se range à sa date de réalisation, une tâche à faire à sa date prévue ;
    les tâches en retard plus anciennes que la semaine affichée sont rappelées dans la semaine courante."""
    if task.get("completed_date"):
        return monday <= task["completed_date"][:10] <= sunday
    assigned = str(task["assigned_date"])[:10]
    if monday <= assigned <= sunday:
        return True
    today_iso = (today or date.today()).isoformat()
    return assigned < monday and monday <= today_iso <= sunday and assigned < today_iso


def filter_tasks(tasks: list[dict], monday: str, sunday: str, *, show_done: bool = True,
                 show_todo: bool = True, show_late: bool = True, needle: str = "",
                 today: date | None = None) -> list[dict]:
    wanted = {DONE: show_done, TODO: show_todo, LATE: show_late}
    needle = (needle or "").strip().lower()
    out = []
    for t in tasks:
        if not visible_in_week(t, monday, sunday, today):
            continue
        if not wanted[status(t, today)]:
            continue
        if needle:
            hay = " ".join(str(t.get(k) or "") for k in
                           ("type", "method", "implement", "description", "targets")).lower()
            if needle not in hay:
                continue
        out.append(t)
    rank = {LATE: 0, TODO: 1, DONE: 2}
    out.sort(key=lambda t: (rank[status(t, today)], t.get("completed_date") or t["assigned_date"],
                            (t.get("type") or "").lower(), t["task_id"]))
    return out


def group_by_type(tasks: list[dict]) -> list[tuple[dict, list[dict]]]:
    """Regroupe par nature de tâche (Semis direct, Planter…), dans l'ordre des types de la base ;
    l'ordre interne de chaque groupe est celui de `tasks` (déjà trié par filter_tasks)."""
    groups: dict[int, tuple[dict, list[dict]]] = {}
    for t in tasks:
        head = {"task_type_id": t["task_type_id"], "type": t.get("type"), "color": t.get("color")}
        groups.setdefault(t["task_type_id"], (head, []))[1].append(t)
    return [groups[k] for k in sorted(groups)]


def can_delete(task: dict) -> str:
    """Retourne « » si la suppression est permise, sinon le motif du refus."""
    if (task.get("kind") == "planting" and task.get("planting_ids")
            and task["task_type_id"] in PLANTING_TASK_TYPES):
        return ("Cette tâche définit les dates de la série (semis / plantation) : "
                "modifie ou supprime la série dans le plan de culture.")
    return ""


# ---------------------------------------------------------------- calendrier global (semaine / mois)
# Icônes Material par type de tâche DBGarden (les couleurs de la base sont toutes noires : on en donne une par type).
TASK_ICONS: dict[int, tuple[str, str]] = {
    1: ("grain", "#8d6e63"), 21: ("grain", "#8d6e63"),                    # semis direct, semer
    2: ("spa", "#7cb342"),                                               # semis en pépinière
    3: ("eco", "#2e7d32"), 22: ("eco", "#2e7d32"),                       # planter
    27: ("swap_vert", "#00897b"),                                        # repiquer
    6: ("water_drop", "#1e88e5"),                                        # arroser
    9: ("content_cut", "#8e24aa"),                                       # tailler
    10: ("texture", "#546e7a"),                                          # bâcher
    12: ("scatter_plot", "#fb8c00"),                                     # éclaircir
    14: ("delete_sweep", "#e53935"),                                     # désherber
    15: ("layers", "#a1887f"),                                           # pailler
    16: ("agriculture", "#6d4c41"),                                      # travailler le sol
    19: ("science", "#5e35b1"),                                          # amender
    23: ("shopping_basket", "#f4511e"),                                  # récolter
    25: ("inventory_2", "#757575"),                                      # stocker
    26: ("restaurant", "#d81b60"),                                       # cuisiner
}
DEFAULT_ICON = ("task_alt", "#607d8b")
MONTHS_FR = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
             "septembre", "octobre", "novembre", "décembre"]
WEEKDAYS_FR = ["Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim"]
WEEKDAYS_FULL_FR = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]


def icon_for(task_type_id: int | None) -> tuple[str, str]:
    """(icône Material, couleur) du type de tâche."""
    return TASK_ICONS.get(task_type_id, DEFAULT_ICON)


def monday_of(iso: str) -> str:
    d = date.fromisoformat(str(iso)[:10])
    return (d - timedelta(days=d.weekday())).isoformat()


def week_days(anchor: str) -> list[str]:
    """Les 7 jours (lundi → dimanche) de la semaine qui contient `anchor`."""
    monday = date.fromisoformat(monday_of(anchor))
    return [(monday + timedelta(days=i)).isoformat() for i in range(7)]


def month_weeks(anchor: str) -> list[list[str]]:
    """Semaines complètes (lundi → dimanche) qui couvrent le mois de `anchor`."""
    d = date.fromisoformat(str(anchor)[:10])
    return [[day.isoformat() for day in week] for week in calendar.Calendar(0).monthdatescalendar(d.year, d.month)]


def calendar_range(mode: str, anchor: str) -> tuple[str, str]:
    """Première et dernière date affichées (le mois inclut les jours voisins qui complètent ses semaines ;
    l'année va du 1er janvier au 31 décembre)."""
    if mode == "year":
        year = date.fromisoformat(str(anchor)[:10]).year
        return f"{year}-01-01", f"{year}-12-31"
    days = week_days(anchor) if mode == "week" else [d for w in month_weeks(anchor) for d in w]
    return days[0], days[-1]


def shift_anchor(mode: str, anchor: str, delta: int) -> str:
    d = date.fromisoformat(str(anchor)[:10])
    if mode == "week":
        return (d + timedelta(weeks=delta)).isoformat()
    if mode == "year":
        year = d.year + delta
        return date(year, d.month, min(d.day, calendar.monthrange(year, d.month)[1])).isoformat()
    month0 = d.year * 12 + d.month - 1 + delta
    year, month = divmod(month0, 12)
    return date(year, month + 1, min(d.day, calendar.monthrange(year, month + 1)[1])).isoformat()


def period_label(mode: str, anchor: str) -> str:
    d = date.fromisoformat(str(anchor)[:10])
    if mode == "year":
        return str(d.year)
    if mode == "month":
        return f"{MONTHS_FR[d.month - 1].capitalize()} {d.year}"
    days = week_days(anchor)
    first, last = date.fromisoformat(days[0]), date.fromisoformat(days[-1])
    week = first.isocalendar().week
    if first.month == last.month:
        span = f"{first.day} – {last.day} {MONTHS_FR[last.month - 1]} {last.year}"
    else:
        span = f"{first.day} {MONTHS_FR[first.month - 1]} – {last.day} {MONTHS_FR[last.month - 1]} {last.year}"
    return f"S{week} · {span}"


MONTHS_ABBR_FR = ("janv.", "févr.", "mars", "avr.", "mai", "juin",
                  "juil.", "août", "sept.", "oct.", "nov.", "déc.")


def weeks_with_tasks(days) -> list[list[str]]:
    """Vue année : les semaines (lundi → dimanche, dans l'ordre) qui contiennent au moins un des `days`."""
    mondays = sorted({monday_of(day) for day in days})
    return [week_days(monday) for monday in mondays]


def week_span_label(days: list[str]) -> str:
    """« 16–22 mars » ou, à cheval sur deux mois, « 30 mars – 5 avr. »."""
    first, last = date.fromisoformat(days[0]), date.fromisoformat(days[-1])
    if first.month == last.month:
        return f"{first.day}–{last.day} {MONTHS_FR[last.month - 1]}"
    return f"{first.day} {MONTHS_ABBR_FR[first.month - 1]} – {last.day} {MONTHS_ABBR_FR[last.month - 1]}"


def planned_by_day(tasks: list[dict], start: str, end: str, *,
                   include_done: bool = False) -> dict[str, list[dict]]:
    """Range les tâches dans la période selon leur date prévue ou, si demandées, leur date faite."""
    out: dict[str, list[dict]] = {}
    for t in tasks:
        completed_date = t.get("completed_date")
        if completed_date and not include_done:
            continue
        day = str(completed_date or t["assigned_date"])[:10]
        if start <= day <= end:
            out.setdefault(day, []).append(t)
    for items in out.values():
        items.sort(key=lambda t: (t["task_type_id"], t["task_id"]))
    return out


def legend_for(tasks: list[dict]) -> list[tuple[int, str, str, str]]:
    """Légende : (type, libellé, icône, couleur) pour les types présents, dans l'ordre des types."""
    seen: dict[int, str] = {}
    for t in tasks:
        seen.setdefault(t["task_type_id"], t.get("type") or "")
    return [(tid, seen[tid], *icon_for(tid)) for tid in sorted(seen)]


def distinct_series(task: dict) -> list[dict]:
    """Séries distinctes (culture, variété) d'une tâche, pour afficher une seule photo par variété."""
    seen, out = set(), []
    for s in task.get("series") or []:
        key = (s.get("crop") or "", s.get("variety") or "")
        if key not in seen:
            seen.add(key)
            out.append(s)
    return out
