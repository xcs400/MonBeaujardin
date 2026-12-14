"""Vue « tableur » du plan de culture : colonnes, mise en forme et exports (sans NiceGUI)."""
from __future__ import annotations

from io import BytesIO

PLANTING_TYPES = {1: "Semis direct", 2: "Plant élevé", 3: "Plant acheté"}

# (clé, libellé, genre, visible par défaut) — « date » : AAAA-MM-JJ trié tel quel, affiché JJ/MM/AAAA.
COLUMNS: list[tuple[str, str, str, bool]] = [
    ("crop", "Culture", "text", True),
    ("variety", "Variété", "text", True),
    ("family", "Famille", "text", False),
    ("type_label", "Type", "text", True),
    ("greenhouse", "Serre", "text", False),
    ("sowing_date", "Semis", "date", True),
    ("sowing_week", "Sem. semis", "week", True),
    ("planting_date", "Plantation", "date", True),
    ("planting_week", "Sem. plantation", "week", True),
    ("beg_harvest_date", "Début récolte", "date", True),
    ("beg_harvest_week", "Sem. début récolte", "week", True),
    ("end_harvest_date", "Fin récolte", "date", True),
    ("end_harvest_week", "Sem. fin récolte", "week", True),
    ("length", "Longueur (m)", "num1", True),
    ("rows", "Rangs", "int", True),
    ("emplacements", "Emplacements", "text", True),
    ("seed_company", "Fournisseur", "text", False),
    ("keywords", "Mots-clés", "text", False),
    ("finished_label", "Terminée", "text", False),
    ("code", "Code", "text", False),
    ("dtt", "DTT (j)", "int", False),
    ("dtm", "DTM (j)", "int", False),
    ("harvest_window", "Fenêtre de récolte (j)", "int", False),
    ("surface", "Surface (m²)", "num1", False),
    ("spacing_rows", "Écart rangs (cm)", "int", False),
    ("spacing_plants", "Écart plants (cm)", "int", False),
    ("plants_needed", "Plants nécessaires", "int", False),
    ("plants_to_start", "Plants à démarrer", "int", False),
    ("yield_per_bed_meter", "Rendement (/m de planche)", "num2", False),
    ("unit", "Unité", "text", False),
    ("estimated_yield", "Récolte estimée", "num1", False),
    ("average_price", "Prix moyen (€/unité)", "num2", False),
    ("estimated_revenue", "CA estimé (€)", "num2", False),
]
LABELS = {k: label for k, label, _, _ in COLUMNS}
KINDS = {k: kind for k, _, kind, _ in COLUMNS}
DEFAULT_VISIBLE = [k for k, _, _, shown in COLUMNS if shown]
NUMERIC = {"int", "num1", "num2"}
# colonne « semaine » → colonne date dont elle dérive (la valeur brute est la date : le tri reste chronologique)
WEEK_SOURCE = {"sowing_week": "sowing_date", "planting_week": "planting_date",
               "beg_harvest_week": "beg_harvest_date", "end_harvest_week": "end_harvest_date"}
COLUMNS_VERSION = 2        # à incrémenter quand de nouvelles colonnes par défaut doivent remplacer les préférences


def fr_date(iso: str | None) -> str:
    """AAAA-MM-JJ → JJ/MM/AAAA (vide si absent)."""
    if not iso:
        return ""
    y, m, d = str(iso)[:10].split("-")
    return f"{d}/{m}/{y}"


def fr_day_month(iso: str | None) -> str:
    """AAAA-MM-JJ → JJ/MM (sans l'année ; vide si absent)."""
    if not iso:
        return ""
    _, m, d = str(iso)[:10].split("-")
    return f"{d}/{m}"


def week_label(iso: str | None) -> str:
    """AAAA-MM-JJ → « S12 » (numéro de semaine ISO ; vide si absent)."""
    if not iso:
        return ""
    from datetime import date
    return f"S{date.fromisoformat(str(iso)[:10]).isocalendar().week}"


def fr_number(value, decimals: int) -> str:
    if value is None or value == "":
        return ""
    s = f"{float(value):,.{decimals}f}".replace(",", "\u202f").replace(".", ",")
    return s.rstrip("0").rstrip(",") if "," in s else s


def sheet_rows(rows: list[dict]) -> list[dict]:
    """Ajoute les colonnes calculées (type, serre, terminée, récolte et CA estimés)."""
    out = []
    for r in rows:
        length = r.get("length") or 0
        per_meter = r.get("yield_per_bed_meter")
        item = dict(r)
        item["type_label"] = PLANTING_TYPES.get(r.get("planting_type"), "")
        item["greenhouse"] = "Oui" if r.get("in_greenhouse") else ""
        item["finished_label"] = "Oui" if r.get("finished") else ""
        item["estimated_yield"] = round(per_meter * length, 3) if per_meter else None
        item["estimated_revenue"] = r.get("bed_revenue") if r.get("bed_revenue") else None
        if int(r.get("planting_type") or 0) == 3:
            item["sowing_date"] = None
        for week_key, date_key in WEEK_SOURCE.items():
            item[week_key] = item.get(date_key)
        out.append(item)
    return out


def display(row: dict, key: str) -> str:
    """Valeur affichée (texte français) d'une cellule."""
    kind, value = KINDS[key], row.get(key)
    if value is None:
        return ""
    if kind == "date":
        return fr_day_month(value)          # à l'écran : JJ/MM (l'année est celle du filtre)
    if kind == "week":
        return week_label(value)
    if kind == "int":
        return fr_number(value, 0)
    if kind == "num1":
        return fr_number(value, 1)
    if kind == "num2":
        return fr_number(value, 2)
    return str(value)


def sanitize_columns(keys) -> list[str]:
    """Garde les colonnes connues dans l'ordre choisi ; utilise le défaut si la liste est vide."""
    cols = []
    for key in keys or []:
        if key in LABELS and key not in cols:
            cols.append(key)
    return cols or DEFAULT_VISIBLE


def table_columns(keys: list[str]) -> list[dict]:
    date_groups = {}
    for index, (week_key, date_key) in enumerate(WEEK_SOURCE.items()):
        group = f"plan-date-pair-{index % 2}"
        date_groups[week_key] = group
        date_groups[date_key] = group
    columns = []
    for key in keys:
        column = {"name": key, "label": LABELS[key], "field": key, "sortable": True,
                  "align": "right" if KINDS[key] in NUMERIC else "left"}
        group = date_groups.get(key)
        if group:
            column["classes"] = group
            column["headerClasses"] = group
        columns.append(column)
    return columns


def table_rows(rows: list[dict], keys: list[str]) -> list[dict]:
    """Lignes pour ui.table : valeur brute (tri) + `<clé>__fr` (affichage)."""
    out = []
    for r in rows:
        item = {"planting_id": r["planting_id"]}
        for k in keys:
            item[k] = r.get(k) if r.get(k) is not None else ""
            item[f"{k}__fr"] = display(r, k)
        out.append(item)
    return out


def _export_rows(rows: list[dict], keys: list[str]) -> list[list]:
    """Valeurs typées (dates en texte JJ/MM/AAAA, nombres en nombres) pour CSV / Excel."""
    out = []
    for r in rows:
        line = []
        for k in keys:
            v = r.get(k)
            if KINDS[k] == "date":
                line.append(fr_date(v))             # exports : date complète
            elif KINDS[k] == "week":
                line.append(week_label(v))
            elif KINDS[k] in NUMERIC:
                line.append(v if v is not None else "")
            else:
                line.append("" if v is None else str(v))
        out.append(line)
    return out


def to_csv(rows: list[dict], keys: list[str]) -> bytes:
    """CSV « Excel français » : séparateur ;, virgule décimale, UTF-8 avec BOM."""
    def cell(v) -> str:
        s = (f"{v:g}".replace(".", ",") if isinstance(v, float) else str(v))
        return '"' + s.replace('"', '""') + '"' if any(c in s for c in ';"\n') else s
    lines = [";".join(cell(LABELS[k]) for k in keys)]
    lines += [";".join(cell(v) for v in line) for line in _export_rows(rows, keys)]
    return ("\r\n".join(lines) + "\r\n").encode("utf-8-sig")


def to_xlsx(rows: list[dict], keys: list[str], sheet_name: str = "Plan de culture") -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = sheet_name[:31]
    ws.append([LABELS[k] for k in keys])
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="C9DDB8")
    for line in _export_rows(rows, keys):
        ws.append(line)
    for i, k in enumerate(keys, start=1):
        width = max([len(LABELS[k])] + [len(str(line[i - 1])) for line in _export_rows(rows, keys)])
        ws.column_dimensions[get_column_letter(i)].width = min(max(width + 2, 8), 40)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
