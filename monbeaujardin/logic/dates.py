"""Format des dates de l'application.

La base de données et la logique métier manipulent des dates ISO (``2026-12-31``). L'interface, elle,
affiche et saisit **toujours** ``JJ-MM-AAAA`` (``31-12-2026``). Ce module est le seul endroit où se fait
la conversion, pour que la saisie et l'affichage restent cohérents partout.
"""
from __future__ import annotations

import re
from datetime import date, datetime

DISPLAY_FORMAT = "%d-%m-%Y"
DISPLAY_FORMAT_TIME = "%d-%m-%Y %H:%M"
DISPLAY_MASK = "DD-MM-YYYY"        # même format pour le calendrier Quasar (ui.date)
PLACEHOLDER = "JJ-MM-AAAA"

_ISO = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})(?:[T ].*)?$")
_FR = re.compile(r"^(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})$")


def format_date(d: date | datetime | None) -> str:
    """``date`` → ``31-12-2026`` (chaîne vide si absente)."""
    return d.strftime(DISPLAY_FORMAT) if d else ""


def format_datetime(d: datetime | None) -> str:
    """``datetime`` → ``31-12-2026 14:05``."""
    return d.strftime(DISPLAY_FORMAT_TIME) if d else ""


def to_display(value) -> str:
    """ISO (``2026-12-31``, éventuellement suivi d'une heure) → ``31-12-2026``.

    Une valeur vide donne ``""`` ; une valeur qui n'est pas une date est rendue telle quelle,
    pour ne jamais perdre ce que la personne a tapé.
    """
    if value is None or value == "":
        return ""
    if isinstance(value, (date, datetime)):
        return format_date(value)
    text = str(value).strip()
    m = _ISO.match(text)
    if m:
        try:
            return format_date(date(int(m[1]), int(m[2]), int(m[3])))
        except ValueError:
            pass
    return text


def to_iso(text) -> str:
    """Saisie → ISO (``2026-12-31``). Lève ``ValueError`` si ce n'est pas une date valide.

    Accepte ``31-12-2026`` (format de l'application), ``31/12/2026``, ``31.12.2026`` et, par
    compatibilité, l'ISO ``2026-12-31``. Les jours et mois sans zéro (``1-2-2026``) sont acceptés.
    """
    s = str(text if text is not None else "").strip()
    m = _FR.match(s)
    if m:
        return date(int(m[3]), int(m[2]), int(m[1])).isoformat()
    m = _ISO.match(s)
    if m:
        return date(int(m[1]), int(m[2]), int(m[3])).isoformat()
    raise ValueError(f"Date invalide : {s!r} (attendu {PLACEHOLDER}).")


def to_iso_lenient(text) -> str:
    """Comme ``to_iso`` mais rend le texte tel quel s'il n'est pas une date : un champ vide donne ``""``
    et une saisie invalide reste visible pour que la validation de la base la refuse avec son message."""
    s = str(text if text is not None else "").strip()
    try:
        return to_iso(s)
    except ValueError:
        return s
