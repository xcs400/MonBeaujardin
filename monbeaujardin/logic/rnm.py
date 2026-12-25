"""Prix du marché (bio) issus du RNM FranceAgriMer : récupération, analyse, comparaison.

Le site n'a pas d'API : on lit les tableaux HTML des pages « prix par produit »
  https://rnm.franceagrimer.fr/prix?M3027          (prix du jour, toutes variantes)
  https://rnm.franceagrimer.fr/prix?M3027:12MOIS   (historique 12 mois)
Les pages sont toujours lues en direct ; `marche.py` enregistre les dernières cotations lues
(data/rnm_derniere_recherche.json), ce qui évite de solliciter le site à chaque ouverture.
"""
from __future__ import annotations

import re
import time
import unicodedata
from datetime import datetime
from urllib.parse import quote

import numpy as np
import pandas as pd

BASE_URL = "https://rnm.franceagrimer.fr/prix"
HEADERS = {
    "User-Agent": ("Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0"),
    "Accept": "text/html,application/xhtml+xml",
    "Accept-Language": "fr-FR,fr;q=0.9",
}
BIO_RE = re.compile(r"\bbio(?:logiques?)?\b", re.I)


class RnmError(RuntimeError):
    """Page inaccessible, bloquée ou de format inattendu.
    fatal=True : inutile d'insister sur les autres produits (réseau coupé, blocage)."""

    def __init__(self, msg: str, fatal: bool = False):
        super().__init__(msg)
        self.fatal = fatal


# ------------------------------------------------------------------ URLs
def product_url(code: str, history: bool = False) -> str:
    """Code RNM (« M3027 ») ou nom de produit (« carotte ») -> URL de la page."""
    code = code.strip()
    if re.fullmatch(r"M\d+", code, re.I):
        return f"{BASE_URL}?{code.upper()}" + (":12MOIS" if history else "")
    return f"{BASE_URL}?{quote(code)}" + ("&12MOIS" if history else "")


def canonical_code(code: str) -> str:
    """« m3027 » -> « M3027 » ; un nom de produit est mis en minuscules (« Carotte » -> « carotte »)."""
    code = code.strip()
    return code.upper() if re.fullmatch(r"M\d+", code, re.I) else code.lower()


def split_codes(text: str | None) -> list[str]:
    """« M3027, m3028 ; carotte » -> ['M3027', 'M3028', 'carotte'] (sans doublon, ordre conservé)."""
    codes: list[str] = []
    for part in re.split(r"[,;\n]+", text or ""):
        if part.strip() and (code := canonical_code(part)) not in codes:
            codes.append(code)
    return codes


_STOP_WORDS = {"de", "du", "des", "la", "le", "les", "d", "l", "et", "en", "a", "au", "aux"}


def _tokens(text: str) -> list[str]:
    """Mots sans accents ni pluriel (« Choux pommés » -> ['chou', 'pomme'])."""
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    words = [w for w in re.findall(r"[a-z0-9]+", plain) if w not in _STOP_WORDS]
    return [w[:-1] if len(w) > 3 and w[-1] in "sx" else w for w in words]


def matches(crop: str, texts: list[str]) -> bool:
    """Tous les mots de la culture figurent dans l'un des textes (nom de produit, libellés de variantes)."""
    wanted = set(_tokens(crop))
    return bool(wanted) and any(wanted <= set(_tokens(t)) for t in texts)


def product_name(labels: list[str]) -> str:
    """Nom d'un produit d'après les libellés de ses variantes : leurs premiers mots communs, sans « bio »
    (« Carotte bio lavée » + « Carotte bio sablée » -> « Carotte »)."""
    split = [lab.split() for lab in labels if lab.strip()]
    if not split:
        return ""
    common: list[str] = []
    for words in zip(*split):
        if len({w.lower() for w in words}) != 1:
            break
        common.append(words[0])
    common = [w for w in common if not BIO_RE.fullmatch(w)] or [w for w in min(split, key=len)
                                                                if not BIO_RE.fullmatch(w)]
    return " ".join(common)


def default_code(crop: str) -> str:
    """Nom de culture DBGarden -> nom de produit RNM probable (sans accents, minuscule)."""
    s = unicodedata.normalize("NFKD", crop).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", "-", s.strip().lower())


# ------------------------------------------------------------------ téléchargement
def fetch_html(url: str) -> tuple[str, datetime]:
    """HTML de la page, lue en direct. Retourne (html, date de lecture)."""
    import requests
    try:
        s = requests.Session()
        s.headers.update(HEADERS)
        s.get("https://rnm.franceagrimer.fr/", timeout=15)      # cookies de session
        time.sleep(1)                                            # politesse
        r = s.get(url, timeout=25, headers={"Referer": "https://rnm.franceagrimer.fr/"})
    except requests.RequestException as e:
        raise RnmError(f"Connexion impossible à {url} : {e}", fatal=True) from e
    if r.status_code in (403, 429, 503):
        raise RnmError(f"Accès refusé par le site (HTTP {r.status_code}, protection anti-robot ?)", fatal=True)
    if r.status_code != 200:
        raise RnmError(f"Réponse inattendue du site : HTTP {r.status_code}")
    r.encoding = r.encoding or "utf-8"
    if "SAINOMPRODUIT" in r.url:
        raise RnmError("Le site a redirigé vers la page de recherche : "
                       "code ou nom de produit inconnu (corrige la correspondance).")
    return r.text, datetime.now()


# ------------------------------------------------------------------ analyse
def _num(s) -> float:
    s = re.sub(r"[^\d,.\-+]", "", str(s or "").replace("\xa0", ""))
    s = s.replace(",", ".")
    try:
        return float(s) if re.search(r"\d", s) else np.nan
    except ValueError:
        return np.nan


def _norm_unit(text: str) -> str:
    t = (text or "").lower()
    if re.search(r"\bkg\b|kilo", t):
        return "kg"
    if "botte" in t:
        return "bte"
    if re.search(r"pi[eè]ce|\bpc\b|unit", t):
        return "pc"
    return "?"


def _parse_context(text: str) -> dict:
    """« France : fruits et légumes bio - expédition marché du 08/10/26 (cours Expédition)
    unité : € HT le kg* » -> marché, stade, date, unité, HT/TTC."""
    m_date = re.search(r"march[ée] du (\d{2}/\d{2}/\d{2,4})", text, re.I)
    m_cours = re.search(r"\(cours ([^)]+)\)", text, re.I)
    m_unit = re.search(r"unit[ée]\s*:\s*(.+)", text, re.I)
    date = None
    if m_date:
        d = m_date.group(1)
        date = datetime.strptime(d, "%d/%m/%y" if len(d) == 8 else "%d/%m/%Y").date()
    marche = re.split(r"\s+march[ée] du", text, flags=re.I)[0].strip()
    unit_txt = m_unit.group(1) if m_unit else ""
    return {"marche": marche, "stade": m_cours.group(1).strip() if m_cours else "",
            "date": date, "unite_ctx": _norm_unit(unit_txt),
            "taxe": "TTC" if "TTC" in unit_txt.upper() else ("HT" if "HT" in unit_txt.upper() else "")}


def _is_context(text: str) -> bool:
    return bool(re.search(r"march[ée] du \d{2}/\d{2}/\d{2,4}|unit[ée]\s*:", text, re.I))


def parse_prices(html: str) -> pd.DataFrame:
    """Toutes les cotations de la page (conventionnel + bio), une ligne par variante/marché."""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, "lxml")
    cols = ["libelle", "marche", "stade", "date", "unite", "taxe", "prix_moyen",
            "variation", "mini", "maxi", "qte", "bio"]
    rows = []
    for table in soup.find_all("table"):
        cap = table.find("caption")
        ctx = _parse_context(cap.get_text(" ", strip=True)) if cap else _parse_context("")
        idx = {"pm": 1, "var": 2, "mini": 3, "maxi": 4, "qte": 5}
        for tr in table.find_all("tr"):
            cells = [c.get_text(" ", strip=True) for c in tr.find_all(["td", "th"])]
            if not cells:
                continue
            low = [c.lower() for c in cells]
            if "prix moyen" in low or "mini" in low:                 # ligne d'en-tête
                for key, pat in (("pm", "prix moyen"), ("var", "varia"), ("mini", "mini"),
                                 ("maxi", "maxi"), ("qte", "qt")):
                    for i, c in enumerate(low):
                        if c.startswith(pat):
                            idx[key] = i
                continue
            if _is_context(cells[0]) and not any(cells[1:]):         # titre de section
                ctx = _parse_context(cells[0])
                continue
            get = lambda k: _num(cells[idx[k]]) if idx[k] < len(cells) else np.nan
            pm = get("pm")
            if np.isnan(pm) or not cells[0]:
                continue
            label = cells[0]
            m_u = re.search(r"\((?:le|la|l')\s*([^)]+)\)|·\s*(?:le|la)\s+(\w+)", label, re.I)
            unit = _norm_unit(m_u.group(0)) if m_u else "?"
            unit = unit if unit != "?" else ctx["unite_ctx"]
            rows.append({"libelle": re.sub(r"\s*\((?:le|la|l')[^)]*\)\s*$", "", label, flags=re.I),
                         "marche": ctx["marche"], "stade": ctx["stade"], "date": ctx["date"],
                         "unite": unit, "taxe": ctx["taxe"], "prix_moyen": pm,
                         "variation": get("var"), "mini": get("mini"), "maxi": get("maxi"),
                         "qte": get("qte"),
                         "bio": bool(BIO_RE.search(label) or BIO_RE.search(ctx["marche"]))})
    return pd.DataFrame(rows, columns=cols)


def parse_history(html: str) -> pd.DataFrame:
    """Historique (date, série, prix). Reconnaît les tableaux dont la 1re colonne est une
    date (« 05/10/26 », « 2026-10-05 »…) et dont les autres colonnes sont des séries.
    Retourne un tableau vide si le format n'est pas reconnu."""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, "lxml")
    out = []
    date_re = re.compile(r"^\d{1,2}/\d{1,2}/\d{2,4}$|^\d{4}-\d{2}-\d{2}$")
    for table in soup.find_all("table"):
        grid = [[c.get_text(" ", strip=True) for c in tr.find_all(["td", "th"])]
                for tr in table.find_all("tr")]
        grid = [r for r in grid if r]
        data = [r for r in grid if date_re.match(r[0])]
        if len(data) < 3:
            continue
        header = next((r for r in grid if not date_re.match(r[0]) and len(r) >= 2), None)
        for r in data:
            d = pd.to_datetime(r[0], dayfirst=True, errors="coerce")
            for i, v in enumerate(r[1:], start=1):
                val = _num(v)
                if pd.notna(d) and pd.notna(val):
                    name = header[i] if header and i < len(header) else f"série {i}"
                    out.append({"date": d, "serie": name, "prix": val})
    return pd.DataFrame(out, columns=["date", "serie", "prix"])


# ------------------------------------------------------------------ comparaison
def reference_price(rows: pd.DataFrame, stade: str | None, exclude: set[str] | None = None):
    """Prix de référence bio en €/kg : médiane des variantes (kg) du stade choisi."""
    r = rows[rows["bio"] & (rows["unite"] == "kg")]
    if stade:
        r = r[r["stade"] == stade]
    if exclude:
        r = r[~r["libelle"].isin(exclude)]
    if r.empty:
        return None
    return {"prix": float(r["prix_moyen"].median()), "mini": float(r["mini"].min()),
            "maxi": float(r["maxi"].max()), "n": int(r["libelle"].nunique()),
            "date": r["date"].dropna().max() if r["date"].notna().any() else None}


def suggestion(prix_dbgarden: float, prix_marche: float | None, seuil_pct: float) -> str:
    if prix_marche is None or np.isnan(prix_marche):
        return "— pas de prix bio"
    ecart = 100 * (prix_dbgarden - prix_marche) / prix_marche
    if abs(ecart) <= seuil_pct:
        return "✅ cohérent"
    return (f"⬆️ à relever vers {prix_marche:.2f} €" if ecart < 0
            else f"⬇️ au-dessus du marché ({prix_marche:.2f} €)")
