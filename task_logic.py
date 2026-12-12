"""Logique pure du calendrier des tâches (sans NiceGUI ni base de données)."""
from __future__ import annotations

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
    """Regroupe par nature de tâche (Semis direct, Plantation…), dans l'ordre des types de la base ;
    l'ordre interne de chaque groupe est celui de `tasks` (déjà trié par filter_tasks)."""
    groups: dict[int, tuple[dict, list[dict]]] = {}
    for t in tasks:
        head = {"task_type_id": t["task_type_id"], "type": t.get("type"), "color": t.get("color")}
        groups.setdefault(t["task_type_id"], (head, []))[1].append(t)
    return [groups[k] for k in sorted(groups)]


def can_delete(task: dict) -> str:
    """Retourne « » si la suppression est permise, sinon le motif du refus."""
    if task.get("kind") == "planting" and task["task_type_id"] in PLANTING_TASK_TYPES:
        return ("Cette tâche définit les dates de la série (semis / plantation) : "
                "modifie ou supprime la série dans le plan de culture.")
    return ""
