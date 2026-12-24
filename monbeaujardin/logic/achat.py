"""Liste d'achat : plants et graines à acheter pour les séries du plan.

Trois listes, regroupées par culture, variété et fournisseur :

- ``plants``         séries « Plant acheté »  : le nombre de plants à acheter (``plants_needed``) ;
- ``seeds_direct``   séries « Semis direct »  : les graines à semer sur la planche (``seeds_number``) ;
- ``seeds_nursery``  séries « Mes plants »    : les graines à semer en pépinière (``seeds_number``, perte
                     de pépinière comprise) et le nombre de plants à produire (``plants_to_start``).

La date d'achat d'une série est celle où il faut avoir les plants ou les graines : la plantation pour un
plant acheté ou un semis direct, le semis en pépinière pour « Mes plants ». Les quantités sont celles déjà
calculées par l'application pour chaque série (mêmes chiffres que dans le plan de culture).
"""
from __future__ import annotations

import math
import re
from collections.abc import Callable
from datetime import date

from monbeaujardin.logic import dates, hortaplan

KINDS = ("plants", "seeds_direct", "seeds_nursery")
KIND_OF_TYPE = {3: "plants", 1: "seeds_direct", 2: "seeds_nursery"}      # type de série → liste
QUANTITY_FIELD = {"plants": "plants_needed", "seeds_direct": "seeds_number", "seeds_nursery": "seeds_number"}


def parse_pmg(text) -> tuple[float, float] | None:
    """PMG (poids de mille graines, en g) d'une fiche de semis : « 40 » → (40, 40), « 1,5-1,8 » → (1,5 ; 1,8).

    None si le texte est vide ou illisible.
    """
    numbers = [float(n.replace(",", ".")) for n in re.findall(r"\d+(?:[.,]\d+)?", str(text or ""))]
    if len(numbers) == 1:
        return numbers[0], numbers[0]
    if len(numbers) == 2:
        return min(numbers), max(numbers)
    return None


def pmg_range(crop: str) -> tuple[float, float] | None:
    """Fourchette de PMG (g) d'une culture d'après les fiches de semis : du plus petit au plus grand PMG des fiches
    (une culture peut avoir plusieurs fiches, p. ex. céleri branche / céleri-rave). None si aucune fiche n'a de PMG."""
    ranges = [r for fiche in hortaplan.semis_data(crop) if (r := parse_pmg(fiche.get("pmg_g")))]
    return (min(r[0] for r in ranges), max(r[1] for r in ranges)) if ranges else None


def _number(x: float) -> str:
    """Nombre au format français, avec plus de décimales pour les petits poids (0,024 g ; 12,3 g ; 1 234 g)."""
    digits = 0 if x >= 100 else 1 if x >= 10 else 2 if x >= 1 else 3
    text = f"{x:.{digits}f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text.replace(".", ",")


def fmt_range(low: float | None, high: float | None) -> str:
    """« 0,4–0,5 » (ou « 0,4 » si min = max) ; vide si la fourchette est inconnue."""
    if low is None or high is None:
        return ""
    a, b = _number(low), _number(high)
    return a if a == b else f"{a}–{b}"


def kind_of(row: dict) -> str | None:
    return KIND_OF_TYPE.get(int(row.get("planting_type") or 0))


def quantity(row: dict) -> int:
    """Quantité à acheter pour une série, en nombre entier (toujours arrondie au supérieur : on n'achète pas
    0,6 graine, et certaines bases contiennent des nombres de graines décimaux)."""
    kind = kind_of(row)
    return math.ceil(round(float(row.get(QUANTITY_FIELD[kind]) or 0), 6)) if kind else 0


def buy_date(row: dict) -> str | None:
    """Date (ISO) à laquelle il faut avoir acheté : semis en pépinière pour « Mes plants », sinon plantation."""
    day = row.get("sowing_date") if kind_of(row) == "seeds_nursery" else (row.get("planting_date") or row.get("sowing_date"))
    return str(day)[:10] if day else None


def _purchases(series: list[dict]) -> list[dict]:
    """Séries à acheter (quantité positive, date connue), avec leur liste, quantité et date d'achat."""
    out = []
    for row in series:
        kind, qty, when = kind_of(row), quantity(row), buy_date(row)
        if kind and qty > 0 and when:
            out.append({**row, "kind": kind, "qty": qty, "when": when})
    return out


def purchase_years(series: list[dict]) -> list[int]:
    """Années où il y a quelque chose à acheter."""
    return sorted({int(p["when"][:4]) for p in _purchases(series)})


def default_year(series: list[dict], today: date | None = None) -> int | None:
    """Année du prochain achat (à partir d'aujourd'hui) ; sinon la plus récente."""
    today_iso = (today or date.today()).isoformat()
    purchases = _purchases(series)
    if not purchases:
        return None
    upcoming = sorted(p["when"] for p in purchases if p["when"] >= today_iso)
    return int(upcoming[0][:4]) if upcoming else max(int(p["when"][:4]) for p in purchases)


def purchase_lists(series: list[dict], year: int, from_date: str | None = None,
                   pmg_of: Callable[[str], tuple[float, float] | None] = pmg_range) -> dict[str, list[dict]]:
    """Les trois listes pour une année, éventuellement limitées aux achats à partir d'une date (ISO).

    Chaque ligne : crop, variety, company, quantity, to_start (plants à produire, pépinière), series (nombre de
    séries), first (date d'achat la plus proche, ISO) et detail (« 12-05-2027 : 80 ; … »).
    Pour les graines (semis direct et pépinière) : pmg (PMG en g, texte « min–max ») et weight (poids total en g,
    texte « min–max », quantité × PMG / 1000) ; vides si la culture n'a pas de PMG connu. Les plants achetés n'ont
    ni PMG ni poids.
    """
    groups: dict[tuple, dict] = {}
    for p in _purchases(series):
        if int(p["when"][:4]) != int(year) or (from_date and p["when"] < from_date):
            continue
        key = (p["kind"], (p.get("crop") or "").lower(), (p.get("variety") or "").lower(),
               (p.get("seed_company") or "").lower())
        group = groups.setdefault(key, {
            "kind": p["kind"], "crop": p.get("crop") or "", "variety": p.get("variety") or "",
            "company": p.get("seed_company") or "", "quantity": 0, "to_start": 0, "series": 0, "items": []})
        group["quantity"] += p["qty"]
        group["to_start"] += int(p.get("plants_to_start") or 0) if p["kind"] == "seeds_nursery" else 0
        group["series"] += 1
        group["items"].append((p["when"], p["qty"]))
    result: dict[str, list[dict]] = {kind: [] for kind in KINDS}
    for key in sorted(groups, key=lambda k: (k[1], k[2], k[3])):
        group = groups[key]
        items = sorted(group.pop("items"))
        group["first"] = items[0][0]
        group["detail"] = " ; ".join(f"{dates.to_display(day)} : {qty}" for day, qty in items)
        kind = group.pop("kind")
        pmg = pmg_of(group["crop"]) if kind != "plants" else None
        group["pmg"] = fmt_range(*pmg) if pmg else ""
        group["weight"] = fmt_range(*(group["quantity"] * v / 1000 for v in pmg)) if pmg else ""
        result[kind].append(group)
    return result


def totals(lists: dict[str, list[dict]]) -> dict[str, int]:
    return {kind: sum(row["quantity"] for row in rows) for kind, rows in lists.items()}


# ------------------------------------------------------------------ export

def excel(lists: dict[str, list[dict]]) -> bytes:
    """Classeur Excel avec une feuille par liste d'achat (plants, graines direct, graines pépinière)."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
    from io import BytesIO

    wb = Workbook()
    ws = wb.active
    ws.title = "Achats"

    headers = ["Culture", "Variété", "Fournisseur", "Quantité", "PMG (g)", "Poids total (g)", "Séries",
               "À planter / à semer à"]
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="C9DDB8")

    for kind in ("plants", "seeds_direct", "seeds_nursery"):
        for row in lists.get(kind, []):
            ws.append([
                row.get("crop", ""),
                row.get("variety", ""),
                row.get("company", ""),
                row.get("quantity", 0),
                row.get("pmg", ""),
                row.get("weight", ""),
                row.get("series", 0),
                row.get("detail", ""),
            ])

    for i, col in enumerate(ws.columns, start=1):
        w = max(len(str(c.value)) if c.value is not None else 0 for c in col)
        ws.column_dimensions[get_column_letter(i)].width = min(max(w + 2, 8), 60)

    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
