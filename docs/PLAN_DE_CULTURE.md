# Module « Plan de culture » : cahier des charges pour agent IA

Ce document est un plan d'exécution pas à pas. Il est écrit pour un agent IA qui doit
**suivre les étapes dans l'ordre, sans improviser l'architecture**. Chaque étape est petite,
a des fichiers précis, une signature de code, un critère de validation et un message de commit.

Inspiration : la « planting map » de Qrop <https://qrop.frama.io/fr/use/planting-map/>
(un tableau des séries avec, pour chacune, une barre horizontale sur un calendrier annuel).

---

## 0. Règles impératives (à relire avant chaque étape)

1. **Ne jamais modifier le schéma SQLite** (pas de `CREATE/ALTER TABLE`, pas de nouvelle vue).
   Qrop (le logiciel d'origine) doit pouvoir rouvrir le fichier. Version attendue : `EXPECTED_SCHEMA = 19`.
2. **Toute écriture passe par `Store.write()`** (`monbeaujardin/core/store.py`) : transaction courte, sauvegarde auto,
   refus si lecture seule. Toute lecture passe par `Store.read()`. Aucun `sqlite3.connect` ailleurs.
3. **Erreurs utilisateur = `DBGardenError`** (message en français affichable tel quel). Dans l'UI :
   `try: ... except DBGardenError as e: notify_error(e)`.
4. **Interface en français**, dates affichées avec `ui_kit.fmt_date`, nombres avec `ui_kit.fr_num`.
5. **Logique pure séparée de l'UI** : le calcul (dates, géométrie, validation) va dans des
   fonctions testables sans NiceGUI. L'UI ne fait que les appeler.
6. **Imiter les modules existants** : `monbeaujardin/views/views_recoltes.py` (structure `render()`, `ui.refreshable`,
   dialogues, `confirm`), `ui_kit.page_frame("plan")`, `ui_kit.require_db()`.
7. **Chaque étape se termine par** `pytest` vert, puis un commit. Ne pas enchaîner deux étapes sans commit.
8. Ne pas ajouter de dépendance sans nécessité. NiceGUI, pandas, openpyxl sont déjà là.
9. Si une information manque, **ne pas deviner** : écrire la question dans `docs/QUESTIONS.md` et
   prendre l'option la plus simple et réversible.

### Environnement de test

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt -r requirements-dev.txt
.venv/bin/python -m pytest tests/test_store.py tests/test_ui.py -q     # base actuelle : 20 tests verts
```

Les tests copient `dbgarden.db` dans un dossier temporaire (voir `tests/conftest.py`, fixture `db`).
**Ne jamais écrire dans le `dbgarden.db` du dépôt.**

---

## 1. Ce que contient la base DBGarden (déjà vérifié sur `dbgarden.db`)

### Tables utiles

| Table | Rôle |
|---|---|
| `planting` | La **série** : type, durées, longueur de planche, densité, rendement, prix. |
| `task` | Une tâche datée (`assigned_date`, `completed_date`, `task_type_id`, `link_task_id`, `link_days`). |
| `planting_task` | Lie une série à ses tâches (`planting_id`, `task_id`). |
| `planting_location` | Série ↔ emplacement (`length` occupée en m, `surface` en m²). |
| `planting_keyword` | Série ↔ mots-clés. |
| `planting_note`, `note` | Notes d'une série (`note.content`, `note.date`). |
| `variety`, `crop`, `family`, `seed_company`, `unit` | Référentiels (déjà gérés par `store.REFS`). |
| `planting_view` (vue SQL existante, lecture seule) | Série + dates calculées. **C'est la source de lecture.** |

### Colonnes clés de `planting`

- `planting_type` : **1** = semis direct, **2** = Mes plants par soi-même (semis en pépinière puis plantation), **3** = plant acheté.
- `in_greenhouse` : 0/1.
- `dtt` : jours entre semis en pépinière et plantation (0 pour le semis direct).
- `dtm` : jours entre plantation (ou semis direct) et première récolte.
- `harvest_window` : durée de la période de récolte en jours.
- `length` (m de planche), `rows`, `spacing_plants` (cm), `spacing_rows` (cm).
- `plants_needed`, `plants_to_start`, `estimated_gh_loss` (%), `seeds_per_hole`, `seeds_number`.
- `yield_per_bed_meter`, `average_price`, `unit_id`, `finished` (booléen).

### Règle des dates (essentielle)

Les dates d'une série **ne sont pas dans `planting`**. Elles viennent de ses tâches :

| `planting_type` | Tâche d'ancrage (date de plantation/semis au champ) | Tâche de semis en pépinière |
|---|---|---|
| 1 (semis direct) | `task_type_id = 1` (« Semis direct ») | aucune |
| 2 (Mes plants) | `task_type_id = 3` (« Plantation ») | `task_type_id = 2` (« Semis en pépinière ») |
| 3 (plant acheté) | `task_type_id = 3` (« Plantation ») | aucune |

Pour le type 2, la tâche « Plantation » est **liée** à la tâche « Semis en pépinière » :
`link_task_id = <task_id du semis>`, `link_days = dtt`. Exemple réel (série 1) :
tâche 29 = semis pépinière 2022-03-01 ; tâche 1 = plantation 2022-05-15, `link_task_id=29`, `link_days=75`.

`planting_view` fournit déjà les dates calculées :
`sowing_date`, `planting_date`, `beg_harvest_date`, `end_harvest_date`
(elle prend `completed_date` si la tâche est faite, sinon `assigned_date`).
Formules : `beg_harvest = planting_date + dtm`, `end_harvest = planting_date + dtm + harvest_window`,
`sowing_date = planting_date − dtt`.

> Piège connu : `planting_view` ne contient une série **que si** elle a sa tâche d'ancrage.
> Sur `dbgarden.db` toutes les séries en ont une (38/38), mais le code doit tolérer l'absence
> (voir `Store.get_series`, qui gère déjà ce cas).

### Requête de lecture validée (testée sur `dbgarden.db`)

```sql
SELECT pv.planting_id, pv.crop_id, pv.crop, pv.crop_color, pv.variety, pv.planting_type,
       pv.in_greenhouse, pv.sowing_date, pv.planting_date, pv.beg_harvest_date,
       pv.end_harvest_date, pv.length, pv.rows, pv.finished, pv.family,
       pv.seed_company, pv.keywords,
       (SELECT group_concat(l.name, ', ') FROM planting_location pl
          JOIN location l USING (location_id) WHERE pl.planting_id = pv.planting_id) AS emplacements
FROM planting_view pv
WHERE pv.end_harvest_date >= :debut AND pv.sowing_date <= :fin      -- chevauche l'année
ORDER BY pv.crop COLLATE NOCASE, pv.planting_date
```

Sur la base d'exemple : 34 séries chevauchent 2022, 2 pour chacune des années 2020, 2021 et 2023.
**La vue de l'année par défaut doit donc être l'année qui contient le plus de séries**
(et non l'année courante), sinon la page paraît vide à l'ouverture.

---

## 2. Périmètre fonctionnel

### Inclus (MVP, étapes 1 à 6)

- Page `/plan` : sélecteur d'année et recherche texte.
- **Tableau-calendrier** : une ligne par série, avec colonnes texte (espèce — variété, emplacement,
  longueur) et à droite un **diagramme de barres sur 12 mois** :
  semis en pépinière → plantation (barre claire), plantation → début de récolte (barre verte),
  période de récolte (barre foncée). Ligne verticale « aujourd'hui ».
- Regroupement par espèce, dans l'ordre alphabétique, avec la couleur de l'espèce (`crop_color`).
- Clic sur une ligne → **dialogue d'édition** ; bouton « Nouvelle série » → même dialogue.
- Création, modification, **suppression** et **duplication** (même année ou autre année).
- Notes d'une série (texte seul).

### Exclu (ne pas le faire, c'est dans les phases suivantes de `main.py`)

Calendrier des tâches (phase 4), parcellaire/assolement (phase 3), listes de semences (phase 5),
photos, import/export CSV, itinéraires de tâches (templates), graphiques d'analyse.

---

## 3. Architecture cible

```
monbeaujardin/logic/plan_logic.py        NOUVEAU  fonctions pures : dates, durées, densité, géométrie du diagramme, SVG
monbeaujardin/views/views_plan.py        NOUVEAU  page /plan et dialogue (NiceGUI)
monbeaujardin/core/store.py             MODIFIÉ  ajout de méthodes « plan » (lecture + écriture) dans la classe Store
main.py              MODIFIÉ  la route /plan appelle views_plan.render() ; retirer "plan" de PLACEHOLDERS
tests/test_plan_logic.py   NOUVEAU  tests unitaires sans base ni NiceGUI
tests/test_store.py        MODIFIÉ  tests des nouvelles méthodes Store (sur copie de dbgarden.db)
tests/test_ui.py           MODIFIÉ  adapter test_navigation_placeholders + tests de la page /plan
README.md            MODIFIÉ  une courte section « Plan de culture »
```

Conventions : même style que le code existant (`from __future__ import annotations`,
docstrings en français, noms de variables en français ou anglais selon le fichier voisin).

---

## 4. Étapes

### Étape 1 : logique pure des dates et de la densité (`monbeaujardin/logic/plan_logic.py`)

Créer `monbeaujardin/logic/plan_logic.py` avec **uniquement** des fonctions sans accès base ni UI :

```python
from datetime import date, timedelta

def add_days(iso: str, n: int) -> str: ...                 # "2022-05-15", 75 -> "2022-07-29"

def compute_dates(planting_type: int, planting_date: str, dtt: int, dtm: int,
                  harvest_window: int) -> dict[str, str | None]:
    """Retourne {"sowing": ..., "planting": ..., "beg_harvest": ..., "end_harvest": ...}.
    type 1 : sowing == planting ; types 2 : sowing = planting - dtt ; type 3 : sowing = None."""

def compute_quantities(length: float, rows: int, spacing_plants: int,
                       estimated_gh_loss: int, seeds_per_hole: int, planting_type: int) -> dict:
    """plants_needed = ceil(length / (spacing_plants/100) * rows)
       plants_to_start = ceil(plants_needed / (1 - loss/100)) pour les types 2 ; sinon plants_needed
       seeds_number = plants_to_start * max(seeds_per_hole, 1) pour les types 1 et 2 ; 0 pour le type 3"""

def validate_planting(values: dict) -> None:
    """Lève store.DBGardenError (import local) si : espèce/variété absente, type hors {1,2,3},
    dtm < 0, harvest_window < 0, dtt < 0, length < 0, rows < 1, spacing_plants < 1 quand length > 0,
    date de plantation invalide."""
```

Contraintes :
- Utiliser `datetime.strptime(x, "%Y-%m-%d")` (même format que `store.parse_date`).
- `loss` ≥ 100 → `DBGardenError("Perte en pépinière invalide.")` (éviter la division par zéro).
- Ne pas recalculer les champs **stockés** des séries existantes : seulement pour les séries créées ou éditées.
  (Les valeurs de `dbgarden.db` ne suivent pas toujours ces formules, p. ex. la série 1 a `plants_to_start=14` pour 5 plants.)

**Tests** (`tests/test_plan_logic.py`, sans fixture de base) : au moins
- `compute_dates(2, "2022-05-15", 75, 78, 60)` → semis `2022-03-01`, début récolte `2022-08-01`, fin `2022-09-30`.
- type 1 : `sowing == planting`. Type 3 : `sowing is None`.
- `compute_quantities(4, 1, 80, 0, 3, 2)` → `plants_needed == 5`.
- Chaque cas d'erreur de `validate_planting`.

Commit : `plan: logique pure des dates et quantités`

---

### Étape 2 : lecture des séries du plan (`Store`)

Ajouter dans `monbeaujardin/core/store.py`, section « séries (lecture) » (à côté de `list_series`) :

```python
def plan_years(self) -> list[int]:
    """Années ayant au moins une série (de sowing_date à end_harvest_date)."""

def default_plan_year(self) -> int:
    """L'année qui chevauche le plus de séries (égalité : la plus récente)."""

def list_plan(self, year: int) -> list[dict]:
    """Séries qui chevauchent l'année, avec les colonnes de la requête validée (section 1)."""

def get_planting(self, planting_id: int) -> dict | None:
    """Toutes les colonnes de `planting` + dates de planting_view + task_ids (semis, plantation)
    + liste des emplacements (location_id, nom, length) + keyword_ids + notes."""
```

- `plan_years` : parcourir `planting_view`, produire l'ensemble des années de `sowing_date` à `end_harvest_date` (en Python, pas en SQL récursif).
- `list_plan` : paramètres nommés `:debut` / `:fin` avec `f"{year}-01-01"` et `f"{year}-12-31"`.
- Pas d'écriture dans cette étape.

**Tests** (`tests/test_store.py`, fixture `db` existante) :
- `default_plan_year() == 2022` sur la base d'exemple.
- `len(list_plan(2022)) == 34`, `len(list_plan(2020)) == 2`.
- `get_planting(1)` : `planting_type == 2`, tâche de semis `29` et de plantation `1` retrouvées.
- `get_planting(99999) is None`.

Commit : `plan: lecture des séries (Store.list_plan, get_planting)`

---

### Étape 3 : écriture : création, modification, suppression, duplication (`Store`)

Ajouter dans `monbeaujardin/core/store.py` :

```python
def save_planting(self, values: dict, planting_id: int | None = None) -> int: ...
def delete_planting(self, planting_id: int) -> None: ...
def duplicate_planting(self, planting_id: int, shift_days: int = 0) -> int: ...
def add_planting_note(self, planting_id: int, content: str, day: str | None = None) -> int: ...
```

**`save_planting(values, planting_id=None)`** : dans UN seul `with self.write() as con:`

1. `plan_logic.validate_planting(values)` avant d'ouvrir la transaction.
2. Calculer `compute_quantities`.
3. **Création** :
   - `INSERT INTO planting (planting_type, in_greenhouse, dtt, dtm, harvest_window, length, rows, spacing_plants, spacing_rows, plants_needed, plants_to_start, estimated_gh_loss, seeds_per_hole, seeds_number, variety_id, unit_id, yield_per_bed_meter, average_price)` (les colonnes non listées gardent leur défaut NULL).
   - Type 1 : un `INSERT INTO task (assigned_date, task_type_id=1, labor_time='00:00')` puis `INSERT INTO planting_task`.
   - Type 2 : d'abord la tâche de semis (`task_type_id=2`, date = `planting − dtt`), puis la tâche de plantation (`task_type_id=3`, `assigned_date=planting`, `link_task_id=<semis>`, `link_days=dtt`) ; deux lignes `planting_task`.
   - Type 3 : une tâche `task_type_id=3`, sans lien.
   - `labor_time='00:00'` partout (la colonne est `NOT NULL`-friendly dans les données existantes).
4. **Modification** :
   - `UPDATE planting SET ... WHERE planting_id=?`.
   - Si la date de plantation change : `UPDATE task SET assigned_date=?` sur la tâche d'ancrage. Pour le type 2, mettre aussi à jour la date de la tâche de semis (`planting − dtt`) et `link_days = dtt` sur la tâche de plantation.
   - **Si le type change** (1 ↔ 2 ↔ 3) : retrouver les tâches d'ancrage actuelles, les supprimer (`DELETE FROM task WHERE task_id IN (...)`) et recréer celles du nouveau type. Si la tâche d'ancrage est `completed_date` non NULL, **refuser** : `DBGardenError("Cette série a déjà une tâche réalisée : change de type impossible.")`.
   - Les autres tâches liées à la série (désherbage, etc., via `planting_task`) ne sont **pas touchées**.
5. Emplacements : synchroniser `planting_location` (liste de `{location_id, length}`) : supprimer les lignes disparues, `INSERT OR REPLACE` les autres. Avertir (pas bloquer) si la somme des `length` dépasse `planting.length`.
6. Mots-clés : même principe avec `planting_keyword`.
7. Retourner le `planting_id`.

**`delete_planting`** : une transaction ; `DELETE FROM task WHERE task_id IN (SELECT task_id FROM planting_task WHERE planting_id=?)` **uniquement pour les tâches qui ne concernent que cette série** (`NOT EXISTS` une autre ligne `planting_task` avec un autre `planting_id`), puis `DELETE FROM planting WHERE planting_id=?` (les `ON DELETE CASCADE` nettoient `planting_task`, `planting_location`, `planting_keyword`, `harvest`, `planting_note`). Avant d'appeler, l'UI doit afficher le nombre de récoltes qui seront supprimées (`SELECT COUNT(*) FROM harvest WHERE planting_id=?`).
- Ne pas oublier `PRAGMA foreign_keys = ON` : déjà fait par `Store.write()`.

**`duplicate_planting(pid, shift_days)`** : relire `get_planting`, appeler `save_planting` avec la date décalée de `shift_days` (365 pour « année suivante »), **sans** copier les récoltes ni les notes ; `finished` remis à NULL.

**`add_planting_note`** : `INSERT INTO note (content, date)` puis `INSERT INTO planting_note`.

**Tests** (`tests/test_store.py`) :
- Création type 1, 2 et 3 : relire avec `get_planting` et `list_plan` ; vérifier les 1, 2 ou 3 lignes de tâches et le `link_days`.
- Modification de la date de plantation d'une série type 2 : les dates de `list_plan` bougent, la tâche de semis aussi.
- Changement de type refusé si tâche réalisée.
- Suppression : la série, ses récoltes et ses tâches exclusives disparaissent ; les tâches partagées restent.
- Duplication : nouvelle série, date décalée de N jours, pas de récoltes.
- Lecture seule (`store.read_only = True`) → `DBGardenError`.
- `PRAGMA integrity_check` et `PRAGMA foreign_key_check` doivent rester propres après chaque scénario (ajouter un helper `assert_db_ok(db)`).

Commit : `plan: création, modification, suppression, duplication de séries`

---

### Étape 4 : géométrie et rendu du diagramme (`monbeaujardin/logic/plan_logic.py`)

Fonctions pures supplémentaires :

```python
def day_of_year_fraction(iso: str, year: int) -> float:
    """Position 0.0 à 1.0 dans l'année ; borné à [0, 1] pour les dates hors année."""

def bar_segments(row: dict, year: int) -> list[dict]:
    """Segments {"kind": "pepiniere"|"croissance"|"recolte", "x0": f, "x1": f} bornés à l'année.
    pepiniere : sowing -> planting (type 2 seulement)
    croissance : planting -> beg_harvest
    recolte : beg_harvest -> end_harvest
    Les segments vides (x1 <= x0) sont omis."""

def build_plan_svg(rows: list[dict], year: int, today: str, width: int = 900,
                   row_height: int = 22, show_weeks: bool = True) -> str:
    """SVG complet : en-tête des 12 mois (« janv. », « févr. », …), grille verticale, une ligne
    par série avec ses segments, ligne « aujourd'hui » si today est dans l'année."""
```

Contraintes :
- Retourner une **chaîne SVG** (affichée plus tard par `ui.html(..., sanitize=False)` ; le contenu vient de la base : **échapper** toutes les chaînes avec `html.escape`).
- Couleurs : pépinière `#c5e1a5`, croissance `#66bb6a`, récolte `#2e7d32`, ligne aujourd'hui `#d32f2f`.
- Position de chaque mois calculée avec le vrai nombre de jours (`calendar.monthrange`), pas `1/12` fixe.
- Ajouter un `<title>` par barre (infobulle native) : `« Tomate : plantation S20 → récolte S31–S40 »`.
- Afficher les repères de semaine `Sxx` seulement si `show_weeks` est vrai ; cette option est mémorisée dans les préférences utilisateur.
- Les séries qui débordent l'année précédente/suivante : la barre s'arrête au bord, avec un petit triangle `◀` / `▶`.

**Tests** : année bissextile (2024), série à cheval sur deux années, série entièrement hors année (aucun segment), échappement de `<script>` dans un nom de variété, présence de 12 libellés de mois, ligne « aujourd'hui » présente seulement si la date est dans l'année.

Commit : `plan: géométrie et rendu SVG du diagramme`

---

### Étape 5 : page `/plan` (`monbeaujardin/views/views_plan.py`) et branchement dans `main.py`

**5.1** : `monbeaujardin/views/views_plan.py`, fonction `render() -> None`, calquée sur `views_recoltes.render()` :

```python
def render() -> None:
    store = appstate.STORE
    with page_frame("plan"):
        if not require_db():
            return
        view = {"year": store.default_plan_year(), "search": "", "family": None, "finished": False}
        @ui.refreshable
        def content(): ...
```

Contenu de `content()` :
1. Barre d'outils : boutons `‹` `année` `›`, champ « Rechercher… », bouton « Nouvelle série » (désactivé si `not store.writable`). Les séries terminées sont toujours masquées.
2. Compteur : « N série(s) », comme dans Récoltes.
3. Le tableau-calendrier : **deux colonnes** dans un `ui.row().classes("no-wrap")`
   - à gauche un `ui.column` avec une `ui.label` par série (même hauteur de ligne que le SVG : 22 px) : « Espèce — variété », emplacement, longueur ; groupe par espèce avec un petit rond de la couleur `crop_color` ;
   - à droite le SVG de `build_plan_svg(...)` dans un `ui.html(svg, sanitize=False)` avec `overflow-x: auto`.
   - Chaque ligne cliquable : `.on("click", lambda pid=...: open_dialog(pid))`.
4. Message « Aucune série pour cette sélection. » si la liste est vide.

**5.2** : le dialogue `open_dialog(planting_id: int | None)` :
- Champs : espèce (select), variété (select dépendant de l'espèce, via `store.ref_list("variety", crop_id)`), type (radio : Semis direct / Mes plants / Plant acheté), sous serre (case), date de plantation (`ui.date`), jours en pépinière (`dtt`, visible seulement si type 2), jours jusqu'à récolte (`dtm`), fenêtre de récolte (`harvest_window`), longueur de planche, rangs, espacement sur le rang, graines par trou, unité, rendement par m, prix moyen, emplacements (multi-sélection depuis `location`).
- Un aperçu en direct sous le formulaire : dates calculées par `plan_logic.compute_dates` et quantités par `compute_quantities`, recalculées à chaque modification (`on_value_change`).
- Boutons : Enregistrer, Annuler, et (en édition) Dupliquer, Supprimer (avec `ui_kit.confirm`, en indiquant le nombre de récoltes liées).
- Section « Notes » (édition seulement) : liste des notes + champ d'ajout.
- Pattern identique à `views_recoltes` : `dlg.on("hide", dlg.delete)`, `try/except DBGardenError`, `content.refresh()` après succès, `ui.notify("Série enregistrée.")`.

Ajouter dans `monbeaujardin/core/store.py` un petit `list_locations()` renvoyant `[{"location_id", "name", "parent_name"}]` si absent (utilise la table `location`, lecture seule ; la hiérarchie complète viendra avec la phase 3).

**5.3** : `main.py`
- Supprimer la clé `"plan"` de `PLACEHOLDERS` et de la boucle `for _key, _route in (...)`.
- Ajouter :
  ```python
  @ui.page("/plan")
  @secured
  def plan() -> None:
      views_plan.render()
  ```
  et `import views_plan`.

**5.4** : adapter `tests/test_ui.py::test_navigation_placeholders` : il vérifie aujourd'hui que `/plan` affiche « Module prévu en phase 2 ». Le remplacer par `/taches` → « Module prévu en phase 4 », puis `/analyses`.

**Tests UI** (`tests/test_ui.py`, utilisateur NiceGUI simulé, comme les tests existants) :
- `/plan` affiche « 34 série(s) » (année 2022 par défaut).
- Changer d'année (clic sur `‹` jusqu'à 2021) → « 2 série(s) ».
- Recherche « tomate » filtre.
- Créer une série via le dialogue (renseigner les champs par `element.set_value`, appeler le gestionnaire du bouton Enregistrer) → la série apparaît ; vérifier en base avec le helper `q(db, ...)`.
- Supprimer avec confirmation.
- En lecture seule : bouton « Nouvelle série » désactivé.

Commit : `plan: page /plan (tableau-calendrier, dialogue d'édition)`

---

### Étape 6 : finitions

1. **Impression** : le CSS `@media print` existe déjà (`ui_kit.CSS`) ; vérifier que le diagramme tient en paysage (`width` du SVG en `100%` avec `viewBox`).
2. **Tri** : menu « Trier par : espèce / date de plantation / date de récolte ».
3. **Tâches du diagramme (lecture seule, optionnel)** : si `task.completed_date` de la tâche d'ancrage est renseigné, afficher un petit repère plein (réalisé) au lieu d'un repère vide (prévu).
4. **README.md** : ajouter une section « Plan de culture » (3 à 6 lignes) et retirer la mention de la phase 2 si elle existe.
5. Mettre à jour le texte « Raccourcis » de `ui_kit.about()` seulement si nécessaire (Ctrl/Alt+1 mène déjà à `/plan`).

Commit : `plan: finitions, impression, README`

---

## 5. Critères d'acceptation globaux

- [ ] `pytest` : tous les tests (anciens et nouveaux) passent.
- [ ] `PRAGMA integrity_check` = `ok` et `PRAGMA foreign_key_check` vide après chaque scénario d'écriture.
- [ ] Une base modifiée par MonBeaujardin s'ouvre toujours dans DBGarden (aucun changement de schéma, `user_version` inchangé).
- [ ] `/plan` s'ouvre sur l'année la plus remplie et affiche 34 séries sur `dbgarden.db`.
- [ ] Créer, modifier la date, dupliquer, supprimer une série fonctionne et les barres se déplacent.
- [ ] Aucune écriture hors `Store.write()` ; aucune chaîne venant de la base injectée sans `html.escape` dans le SVG.
- [ ] Interface entièrement en français.

## 6. Pièges à éviter (rappel)

- `planting_view` **n'existe qu'en lecture** : ne jamais faire `INSERT/UPDATE` dessus.
- `harvest.planting_id`, `planting_task`, `planting_location`… ont des `ON DELETE CASCADE` : supprimer une série supprime ses récoltes ; toujours prévenir l'utilisateur.
- Les dates sont des **chaînes ISO** `YYYY-MM-DD`. Ne pas stocker d'heure.
- `labor_time` des tâches est du texte `HH:MM` (utiliser `"00:00"`).
- Certaines colonnes de la base d'exemple contiennent `inf` ou `NULL` (`trays_to_start`, `seeds_quantity`) : ne pas les lire ni les écrire.
- Une série peut ne pas avoir d'emplacement (`emplacements` vaut `NULL`) : afficher « — ».
- NiceGUI : un `ui.refreshable` doit être rafraîchi (`.refresh()`) après chaque écriture ; les dialogues se détruisent sur `hide`.

---

## Onglet « Tableur »

Le plan de culture a deux onglets : **Calendrier** (barres de planning) et **Tableur** (les mêmes séries en tableau).

- Mêmes filtres que le calendrier : année, recherche et tri initial.
- **Dates affichées en `JJ/MM`** (sans l'année, déjà fixée par le filtre) et, juste après chaque date, une colonne **semaine ISO** (`S2`, `S3`…) : « Sem. semis », « Sem. plantation », « Sem. début récolte », « Sem. fin récolte ». Les exports Excel/CSV gardent la date complète `JJ/MM/AAAA` + la semaine.
- En-têtes cliquables pour trier (dates et semaines triées chronologiquement sur la valeur ISO) ; première colonne et en-tête figés au défilement.
- **1ʳᵉ colonne : l'illustration du légume** (même catalogue d'images que le calendrier et Récoltes, non triable, absente des exports). Image et culture restent figées à gauche au défilement horizontal.
- Clic sur une ligne : ouvre le formulaire de la série (comme dans le calendrier).
- Sélecteur **Colonnes** (mémorisé dans les préférences de l'utilisateur) : par défaut culture, variété, type, semis, plantation, début/fin de récolte, longueur, rangs, emplacements ; en option famille, serre, fournisseur, mots-clés, terminée, code, DTT, DTM, fenêtre de récolte, surface, écarts, plants, rendement/m, unité, récolte estimée, prix moyen, CA estimé.
- Exports **Excel (.xlsx)** (en-têtes en gras, volet figé, filtre automatique, nombres typés) et **CSV** (`;`, virgule décimale, UTF-8 avec BOM) : séries filtrées et colonnes affichées.
- Récolte estimée = rendement par mètre de planche × longueur ; CA estimé = `bed_revenue` de DBGarden.

Code : `monbeaujardin/logic/plan_sheet.py` (colonnes, formats, exports, sans NiceGUI), `views_plan.render_sheet`, tests `tests/test_plan_sheet.py` et fin de `tests/test_ui.py`.
