"""Pages RNM fictives pour les tests (structure lue par `rnm.parse_prices` / `parse_history`).

Le vrai site n'est pas joignable depuis les tests : ces pages reproduisent la forme décrite dans
`rnm.py` (légende « … marché du JJ/MM/AA (cours X) unité : € HT le kg »)."""

HEAD = ("<tr><th>Produit</th><th>Prix moyen</th><th>Variation</th><th>Mini</th>"
        "<th>Maxi</th><th>Qté</th></tr>")


def _table(caption: str, *rows: tuple) -> str:
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table><caption>{caption}</caption>{HEAD}{body}</table>"


BIO_EXP = "France : fruits et légumes bio - expédition marché du 08/10/26 (cours Expédition) unité : € HT le kg*"
BIO_GROS = "France : fruits et légumes bio - grossistes marché du 08/10/26 (cours Grossistes) unité : € HT le kg*"
CONV = "France : fruits et légumes - expédition marché du 08/10/26 (cours Expédition) unité : € HT le kg*"

CARROT = "<html><body>" + _table(
    BIO_EXP, ("Carotte bio lavée", "2,40", "+0,05", "2,10", "2,70", "1200"),
    ("Carotte bio sablée", "3,00", "0", "2,80", "3,20", "300")) + _table(
    BIO_GROS, ("Carotte bio lavée", "2,60", "-0,10", "2,40", "2,90", "800")) + _table(
    CONV, ("Carotte lavée", "1,10", "0", "1,00", "1,30", "5000")) + "</body></html>"

TOMATO = "<html><body>" + _table(
    BIO_GROS, ("Tomate bio ronde", "4,00", "+0,20", "3,50", "4,60", "400"),
    ("Tomate bio cerise", "8,00", "0", "7,00", "9,00", "80")) + "</body></html>"

EMPTY = "<html><body><p>Aucune cotation</p></body></html>"

HISTORY = ("<html><body><table><tr><th>Date</th><th>Carotte bio</th><th>Carotte conventionnelle</th></tr>"
           "<tr><td>01/09/26</td><td>2,10</td><td>1,00</td></tr>"
           "<tr><td>08/09/26</td><td>2,30</td><td>1,05</td></tr>"
           "<tr><td>15/09/26</td><td>2,50</td><td>1,10</td></tr></table></body></html>")


def fake_fetch(pages: dict[str, str], history: str = HISTORY):
    """Remplace `rnm.fetch_html` : renvoie la page dont le nom est dans l'URL ; inconnu -> RnmError."""
    from datetime import datetime

    from monbeaujardin.logic import rnm

    def fetch(url: str, force: bool = False):
        if "12MOIS" in url:
            return history, datetime(2026, 10, 8, 12, 0), False
        for name, html in pages.items():
            if url.endswith("?" + name):
                return html, datetime(2026, 10, 8, 12, 0), False
        raise rnm.RnmError("Le site a redirigé vers la page de recherche : code ou nom de produit inconnu.")
    return fetch
