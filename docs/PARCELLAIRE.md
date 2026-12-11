# Module « Parcellaire et assolement » (phase 3) : cahier des charges pour agent IA

Plan d'exécution pas à pas pour un agent IA. **Suivre les étapes dans l'ordre, sans improviser
l'architecture.** Chaque étape est petite : fichiers, signatures, tests, message de commit.

Inspiration : les pages « Emplacements » et « Assolement » de Qrop
(<https://qrop.frama.io/fr/use/>). Ce module complète `docs/PLAN_DE_CULTURE.md` (phase 2, déjà livrée).

---

## 0. Règles impératives (à relire avant chaque étape)

1. **Ne jamais modifier le schéma SQLite** (ni table, ni colonne, ni vue). `EXPECTED_SCHEMA = 19`.
2. **Écritures uniquement via `Store.write()`**, lectures via `Store.read()`. Aucun `sqlite3.connect` ailleurs.
3. **Erreurs utilisateur = `QropError`** (message français), affichées avec `notify_error`.
4. **Interface en français** ; dates via `ui_kit.fmt_date`, nombres via `ui_kit.fr_num`.
5. **Logique pure dans `parcel_logic.py`** (sans base ni NiceGUI), l'UI ne fait que l'appeler.
6. **Chaque étape se termine par `pytest` vert puis un commit.** Ne pas enchaîner deux étapes sans commit.
7. **Pas de nouvelle dépendance.**
8. Information manquante : ne pas deviner, l'écrire dans `docs/QUESTIONS.md` et choisir l'option la plus simple et réversible.

### Leçons de la phase 2 (erreurs déjà commises, ne pas les refaire)

| Problème rencontré | Règle |
|---|---|
| Libellés de gauche décalés par rapport aux barres du SVG | Toute liste à gauche d'un SVG utilise **exactement** `ROW_HEIGHT` par ligne et un espaceur de `plan_logic.HEADER_HEIGHT` en haut. **Aucune ligne de titre de groupe en plus.** SVG en largeur fixe (`width="900"`), jamais `100%`. |
| L'édition écrasait des champs absents du formulaire (`finished`, longueurs par emplacement) | Un `UPDATE` ne touche que les colonnes **présentes** dans les valeurs reçues. Tester « modifier puis relire » pour chaque champ non affiché. |
| Seule la création était testée | Pour chaque fonction d'écriture : tests de **création, modification, suppression, refus en lecture seule**, puis `PRAGMA integrity_check` et `foreign_key_check`. |
| Le helper `rows()` de `test_store.py` ne valide pas la transaction | Pour écrire dans une base de test, utiliser `run(db, sql, *args)` (déjà dans `test_store.py`). |
| Texte de la base échappé deux fois dans le SVG | `html.escape` **une seule fois**, au moment d'écrire dans le SVG. |
| Code non mis à jour en Docker (volume `qrop_source`) | À la fin, rappeler dans le README comment mettre à jour le code déployé. |

### Environnement de test

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt -r requirements-dev.txt
.venv/bin/python -m pytest -q      # état actuel : 44 tests verts
```

Les tests copient `qrop.db` dans un dossier temporaire (`conftest.py`). **Ne jamais écrire dans le `qrop.db` du dépôt.**

---

## 1. Ce que contient la base (vérifié sur `qrop.db`)

### Tables

| Table | Rôle |
|---|---|
| `location` | Un emplacement. Colonnes : `name`, `bed_length` (m, entier), `bed_width` (m), `path_width` (**cm**), `surface` (m²), `parent_id`, `greenhouse` (0/1). |
| `planting_location` | Série ↔ emplacement : `length` (m occupés), `surface` (m²). Clé primaire `(planting_id, location_id)`. |
| `location_task`, `location_note`, `location_expense` | Tâches, notes, dépenses rattachées à un emplacement (**vides** sur `qrop.db`). |
| `family.interval` | Rotation minimale en **années** (0 = aucune contrainte). Sur `qrop.db` : Alliacées 4, Apiacées 3, Astéracées 2, Chénopodiacées 3, Cucurbitacées 4, Fabacées 2, Solanacées 4 ; Brassicacées, Valérianacées, Lamiacée 0. |
| `planting_view` (vue, lecture seule) | Dates calculées d'une série : `planting_date`, `end_harvest_date`, `family`, `family_id`, `family_interval`, `crop`, `crop_color`. |

### Hiérarchie

`location.parent_id` forme un arbre de profondeur libre (24 emplacements, 2 niveaux sur `qrop.db`) :

```
Parcelle Centre        (groupe)        Zone F          (groupe)
  T1R1 T1R2 T1R3 T1R4  (planches)        Framboisiers, F1
Parcelle Gauche        (groupe)        Zone Bois       (groupe)
  T2R1 … T2R7                            Rhubarbe, Artichaut, B1
serre (groupe, greenhouse=1)
  S1 S2 S3
```

- Une **planche** = un emplacement **sans enfant** (« feuille »).
- ⚠️ **Piège** : les groupes ont aussi `bed_length`/`bed_width` (ex. « Parcelle Centre » 8 × 4 = 32 m²), mais
  ces valeurs **ne sont pas la somme des enfants** (4 planches = 12,8 m²). **Ne jamais utiliser les dimensions d'un groupe** :
  la surface d'un groupe = somme des surfaces de ses feuilles. Sur `qrop.db` : 19 feuilles, **89,8 m²** au total.
- Surface d'une planche : `bed_length × bed_width` (m²). « Avec allées » : `bed_length × (bed_width + path_width/100)`
  (même règle que `qrop_db.load_surfaces`). Si `bed_length` ou `bed_width` est NULL : surface inconnue (`None`), jamais 0.
- Seules **7 séries sur 38** ont un emplacement (6 emplacements) : tolérer des séries sans emplacement.
- Aucune série n'est posée sur un groupe sur `qrop.db`, mais c'est permis par le schéma : le code doit le tolérer.
- Les clés étrangères en cascade : supprimer un emplacement supprime **ses enfants** et ses lignes
  `planting_location`, `location_task`, `location_note`, `location_expense`. Les **séries ne sont pas supprimées**
  (elles perdent seulement leur emplacement).

### Requête d'arbre validée (testée sur `qrop.db`, 24 lignes)

```sql
WITH RECURSIVE tree(location_id, name, parent_id, depth, path, root_id) AS (
  SELECT location_id, name, parent_id, 0, name, location_id FROM location WHERE parent_id IS NULL
  UNION ALL
  SELECT l.location_id, l.name, l.parent_id, t.depth+1, t.path || ' › ' || l.name, t.root_id
  FROM location l JOIN tree t ON l.parent_id = t.location_id)
SELECT t.*, l.bed_length, l.bed_width, l.path_width, l.surface, l.greenhouse,
       NOT EXISTS (SELECT 1 FROM location k WHERE k.parent_id = t.location_id) AS is_leaf
FROM tree t JOIN location l USING (location_id)
ORDER BY t.root_id, t.path
```

---

## 2. Définitions métier (à appliquer telles quelles)

### Intervalle d'occupation d'une série

`[planting_date, end_harvest_date]` de `planting_view` (pour un semis direct, `planting_date` = date de semis).
Les séries sans dates sont ignorées pour les calculs d'occupation et de rotation.
Deux intervalles **se chevauchent** si `a.debut <= b.fin and b.debut <= a.fin` (bornes incluses).

### Emplacements « liés »

Deux emplacements sont **liés** s'ils sont identiques, ou si l'un est ancêtre de l'autre.
Une série posée sur un groupe occupe donc tous ses descendants.

### Alerte 1 : sur-occupation d'une planche

Pour une planche de `bed_length` connue : à tout instant, la somme des `length` des séries qui occupent
cette planche (ou un ancêtre/descendant) ne doit pas dépasser `bed_length`.
`planting_location.length` NULL → utiliser `planting.length`.
Résultat : une alerte par couple de séries en conflit, avec l'emplacement, la longueur totale et la période de chevauchement.

### Alerte 2 : rotation (assolement)

Pour deux séries de **même famille**, sur des emplacements **liés**, avec `family_interval > 0` :
il y a conflit si `0 <= annee(plus récente) - annee(plus ancienne) < family_interval`,
où l'année est celle de `planting_date`.
Exemple : Solanacées (intervalle 4) en 2022 puis 2025 → conflit (3 < 4) ; en 2026 → pas de conflit (4).
Même année et même famille sur la même planche → conflit aussi (si intervalle > 0).
> Cette règle simple (années civiles) est un choix de ce projet ; le comportement exact de Qrop n'a pas été vérifié.
> L'écrire dans `docs/QUESTIONS.md`. Elle ne doit vivre **que** dans `parcel_logic.rotation_conflicts`.

---

## 3. Périmètre

### Inclus

- Page `/parcellaire` à trois onglets :
  1. **Emplacements** : arbre, détail, création, édition, déplacement, suppression, création de planches en série.
  2. **Occupation** : diagramme des planches sur 12 mois pour une année (barres = séries, couleur = espèce).
  3. **Assolement** : tableau planches × années (cases colorées par famille, bordure rouge si alerte).
- Alertes de sur-occupation et de rotation, visibles dans l'onglet Assolement **et** dans le dialogue de série
  de la page Plan de culture.
- Sélecteur d'emplacements du plan de culture : chemin complet (« Parcelle Centre › T1R1 »), planches seulement.

### Exclu (autres phases)

Calendrier des tâches liées aux emplacements (phase 4), dépenses par emplacement, notes d'emplacement,
carte dessinée/plan visuel du jardin, import/export, photos.

---

## 4. Architecture cible

```
parcel_logic.py      NOUVEAU   fonctions pures : arbre, chemins, surfaces, liens, occupation, rotation, SVG
views_parcellaire.py NOUVEAU   page /parcellaire (3 onglets)
plan_logic.py        MODIFIÉ   extraction de la grille des mois réutilisable (étape 5)
store.py             MODIFIÉ   méthodes « emplacements » (lecture + écriture) et lecture des occupations
views_plan.py        MODIFIÉ   sélecteur d'emplacements + alertes dans le dialogue (étape 7)
main.py              MODIFIÉ   route /parcellaire ; retirer "parcellaire" de PLACEHOLDERS et de la boucle
test_parcel_logic.py NOUVEAU
test_store.py, test_ui.py MODIFIÉS
README.md            MODIFIÉ
docs/QUESTIONS.md    NOUVEAU (si absent)
```

---

## 5. Étapes

### Étape 1 : logique pure (`parcel_logic.py`)

Entrées = dictionnaires/listes simples, **aucun accès base**.

```python
def build_tree(rows: list[dict]) -> list[dict]:
    """rows = lignes de la requête d'arbre (section 1). Retourne les mêmes lignes enrichies de
    `children` (liste d'ids), `area` (m²) et `area_with_paths` (m²), dans l'ordre d'affichage.
    Groupe : area = somme des area des feuilles (None si aucune feuille connue)."""

def leaf_area(row: dict, with_paths: bool = False) -> float | None: ...    # voir section 1

def descendants(rows: list[dict], location_id: int) -> set[int]: ...        # sans lui-même
def ancestors(rows: list[dict], location_id: int) -> set[int]: ...          # sans lui-même
def linked(rows: list[dict], a: int, b: int) -> bool: ...                   # a == b, ou ancêtre/descendant

def overlaps(a: tuple[str, str], b: tuple[str, str]) -> bool: ...           # bornes incluses

def capacity_conflicts(rows: list[dict], occupations: list[dict]) -> list[dict]:
    """occupations : {planting_id, location_id, length, start, end, crop, family_id}.
    Retourne [{location_id, planting_ids: [a, b], total_length, bed_length, start, end}]."""

def rotation_conflicts(rows: list[dict], occupations: list[dict]) -> list[dict]:
    """occupations : ajouter `family`, `interval`.
    Retourne [{location_id, planting_ids: [ancienne, récente], family, interval, years_apart}]."""
```

Contraintes :
- Aucune division par zéro ; dimensions `None` → surface `None`.
- Une série n'est jamais en conflit avec elle-même.
- Chaque paire de séries n'est signalée qu'une fois (ordre stable : ancienne puis récente).
- `rotation_conflicts` ignore `interval` 0 ou `None`.
- Détecter les **cycles** dans `parent_id` (jeu de données corrompu) : `build_tree` ignore un nœud déjà visité au lieu de boucler.

**Tests** (`test_parcel_logic.py`, sans base) avec un petit arbre en dur :
- surface d'un groupe = somme des feuilles, et **différente** de `bed_length × bed_width` du groupe (reproduire le piège) ;
- `linked` : même planche, parent/enfant, frères (non liés) ;
- chevauchement : bornes incluses, intervalles disjoints ;
- capacité : 2 séries de 3 m sur une planche de 4 m qui se chevauchent → 1 alerte ; qui ne se chevauchent pas → aucune ;
- rotation : Solanacées 2022/2025 → conflit ; 2022/2026 → aucun ; intervalle 0 → aucun ; même année → conflit ;
  série posée sur le **groupe parent** d'une planche → conflit avec une série de la planche.

Commit : `parcellaire: logique pure (arbre, occupation, rotation)`

---

### Étape 2 : lecture des emplacements (`Store`)

Ajouter dans `store.py`, à côté de `list_locations` :

```python
def location_rows(self) -> list[dict]:
    """Requête d'arbre de la section 1 → liste de dicts (brute, triée)."""

def location_tree(self) -> list[dict]:
    """parcel_logic.build_tree(self.location_rows())."""

def get_location(self, location_id: int) -> dict | None:
    """Ligne de l'arbre + `children` + `usage` : nombre de séries directes, de séries dans les
    descendants, de tâches, de notes."""

def location_occupations(self, year: int | None = None) -> list[dict]:
    """Une ligne par (série, emplacement) : planting_id, location_id, length (repli sur planting.length),
    start (= planting_date), end (= end_harvest_date), crop, crop_color, family, family_id, interval,
    variety, finished. year : ne garder que les séries dont l'intervalle chevauche l'année."""
```

`list_locations()` **existe déjà et est utilisée par `views_plan.py`** : la conserver compatible
(clés `location_id`, `name`, `parent_name`) et **ajouter** `path`, `depth`, `is_leaf`. Ne rien retirer.

Requête de `location_occupations` : partir de
`planting_location pl JOIN planting p USING (planting_id) JOIN planting_view pv USING (planting_id)`.
Attention : `planting_view` regroupe par série (`GROUP BY planting_id`) et joint `planting_location` :
**ne pas** s'en servir pour la longueur par emplacement, lire `pl.length` directement.

**Tests** (fixture `db`) :
- 24 lignes d'arbre ; « Parcelle Centre › T1R4 » a `depth == 1` et `is_leaf`.
- Surface totale des feuilles = 89,8.
- `get_location(28)["usage"]` compte 2 séries (aubergine et laitue sur T1R4).
- `location_occupations(2022)` contient la laitue et l'aubergine de T1R4 avec leurs dates.
- `get_location(99999) is None`.
- `list_locations()` garde ses clés historiques.

Commit : `parcellaire: lecture des emplacements et des occupations`

---

### Étape 3 : écriture des emplacements (`Store`)

```python
def save_location(self, values: dict, location_id: int | None = None) -> int: ...
def create_beds(self, parent_id: int | None, count: int, prefix: str,
                bed_length: int, bed_width: float, path_width: int | None = None) -> list[int]: ...
def move_location(self, location_id: int, new_parent_id: int | None) -> None: ...
def delete_location(self, location_id: int) -> None: ...
def location_delete_impact(self, location_id: int) -> dict: ...
```

**`save_location`** (champs : `name`, `bed_length`, `bed_width`, `path_width`, `surface`, `greenhouse`, `parent_id`) :
- Nom obligatoire (strip) ; **refuser un nom déjà utilisé par un frère** (même `parent_id`) : `QropError("Ce nom existe déjà ici.")`.
- `bed_length` entier ≥ 0, `bed_width` ≥ 0, `path_width` entier ≥ 0 (cm), vide → NULL. Pas de valeur négative.
- À l'édition, **ne mettre à jour que les clés présentes** dans `values` (leçon n°2). `parent_id` ne change pas ici : passer par `move_location`.
- Un enfant hérite de `greenhouse` du parent à la création si la clé est absente.

**`create_beds`** : une seule transaction, noms `f"{prefix}{i}"` pour `i` de 1 à `count`
(poursuivre la numérotation si des frères portent déjà ce préfixe : max existant + 1). `1 <= count <= 100`.
Refuser si `parent_id` n'existe pas.

**`move_location`** : refuser de déplacer un emplacement sous lui-même ou sous un de ses descendants
(`QropError("Impossible de déplacer un emplacement dans lui-même.")`) ; vérifier l'unicité du nom chez le nouveau parent.

**`location_delete_impact`** : `{"locations": n (lui + descendants), "plantings": n (séries qui perdront leur emplacement),
"tasks": n, "notes": n, "expenses": n}`. L'UI l'affiche avant de confirmer.

**`delete_location`** : une transaction, `DELETE FROM location WHERE location_id=?` (la cascade fait le reste ; `PRAGMA foreign_keys=ON`
est déjà activé par `Store.write()`). Les tâches reliées via `location_task` sont supprimées par cascade **de la liaison**,
pas de la tâche : supprimer ensuite les tâches devenues orphelines (`NOT EXISTS` dans `location_task` **et** `planting_task`), jamais celles encore liées ailleurs.

**Tests** (créer, **modifier**, supprimer, lecture seule, intégrité) :
- création d'une planche, d'un groupe ; nom en double chez un frère refusé, accepté ailleurs ;
- `create_beds(13, 3, "T9R", 4, 0.8)` → T9R1, T9R2, T9R3 ; rappel avec le même préfixe → T9R4…
- modification du nom **sans** toucher aux dimensions : les dimensions sont conservées ;
- `move_location` : valide, puis refus sous un descendant ;
- `delete_location` d'un groupe : enfants supprimés, séries **conservées** sans emplacement, récoltes intactes ;
- tâche liée à deux emplacements : reste après suppression d'un seul ;
- `store.read_only = True` → `QropError` pour chaque écriture ;
- helper `_assert_db_ok(db)` (déjà dans `test_store.py`) après chaque scénario.

Commit : `parcellaire: création, déplacement, suppression des emplacements`

---

### Étape 4 : alertes calculées par le `Store`

```python
def location_alerts(self, year: int | None = None) -> dict:
    """{"capacity": [...], "rotation": [...]} en appelant parcel_logic sur
    location_rows() et location_occupations().
    Pour la rotation, passer TOUTES les occupations (pas seulement celles de l'année) :
    une alerte concerne l'année demandée si la série récente a sa planting_date dans cette année."""

def alerts_for_planting(self, values: dict, planting_id: int | None = None) -> list[str]:
    """Phrases françaises prêtes à afficher pour une série en cours de saisie (dialogue du plan) :
    values = {location_ids, planting_date, end_harvest_date, length, family_id}. Ne lit que la base."""
```

Messages (exemples exacts à produire) :
- `« Solanacées : déjà cultivée sur T1R4 en 2022 (rotation de 4 ans). »`
- `« T1R4 : 7 m demandés pour 4 m de planche entre S20 et S31. »`

**Tests** : scénario construit avec `save_planting` (phase 2) :
- aubergine (Solanacées) déjà en 2022 sur la planche 28 ; ajouter une série Solanacées en 2024 sur 28 → 1 alerte de rotation,
  en 2026 → aucune ;
- deux séries de 3 m qui se chevauchent sur une planche de 4 m → 1 alerte de capacité ;
- `alerts_for_planting` renvoie les mêmes problèmes **avant** l'enregistrement.

Commit : `parcellaire: alertes de capacité et de rotation`

---

### Étape 5 : rendu du diagramme d'occupation (`parcel_logic.py`, `plan_logic.py`)

1. **Refactor minimal de `plan_logic.build_plan_svg`** : extraire la partie « mois + grille verticale » dans
   `month_grid_svg(year: int, width: int, height: int) -> list[str]` et la faire appeler par `build_plan_svg`.
   Aucun changement de sortie : les tests SVG existants restent verts.
2. Ajouter dans `parcel_logic.py` :

```python
def build_occupation_svg(beds: list[dict], occupations: list[dict], year: int, today: str,
                         width: int = 900, row_height: int = 22) -> str:
    """Une ligne par planche (dans l'ordre de `beds`), une barre par série posée dessus.
    Barre = [start, end] bornée à l'année, couleur = crop_color de l'espèce.
    Si plusieurs séries se chevauchent sur la même planche, les empiler verticalement dans la ligne
    (sous-lignes de hauteur row_height / n) ; contour rouge si la planche est en alerte de capacité."""
```

- En-tête : `plan_logic.HEADER_HEIGHT` ; hauteur totale = `HEADER_HEIGHT + len(beds) * row_height`.
- **Une planche = exactement `row_height` px**, même si elle contient plusieurs séries (alignement !).
- Réutiliser `plan_logic.day_of_year_fraction` ; échapper les textes une seule fois ; `<title>` par barre :
  `« Tomate — Cerise : 2022-05-01 → 2022-10-31 »`.
- Ligne « aujourd'hui » rouge `#d32f2f`, comme le plan.

**Tests** : hauteur du SVG = `HEADER_HEIGHT + n × 22` ; deux séries qui se chevauchent sur une même planche → deux `rect` dans la même ligne ;
série hors année → aucune barre ; échappement de `<script>` ; planche sans série → ligne vide mais présente.

Commit : `parcellaire: diagramme d'occupation des planches`

---

### Étape 6 : page `/parcellaire` (`views_parcellaire.py`) et branchement

`render()` calquée sur `views_plan.render()` : `with page_frame("parcellaire")`, `require_db()`, `ui.refreshable`.
Trois onglets (`ui.tabs` / `ui.tab_panels`).

**Onglet « Emplacements »** (deux colonnes) :
- Gauche : `ui.tree` construit depuis `store.location_tree()` (`node_key="location_id"`, label `nom — surface m²`).
  Icône 🌡️ ou `ac_unit`/`home` pour les serres. Bouton « Nouvel emplacement » et « Créer des planches… ».
- Droite : détail de l'emplacement sélectionné : nom, parent, dimensions, surface, surface avec allées, séries de l'année
  (liste), boutons Modifier, Déplacer, Supprimer.
- Dialogue d'édition : nom, longueur, largeur, allée (cm), serre ; avec aperçu de la surface en direct.
- Dialogue « Créer des planches » : parent (select, par défaut l'élément sélectionné), nombre, préfixe, longueur, largeur, allée.
- Supprimer : afficher `location_delete_impact` dans `ui_kit.confirm`
  (« 5 emplacement(s), 3 série(s) perdront leur emplacement… »).
- Tout bouton d'écriture désactivé si `not store.writable`.

**Onglet « Occupation »** :
- Sélecteur d'année (`‹ année ›`, année par défaut = `store.default_plan_year()`), filtre « groupe » (racine).
- Colonne gauche : **une ligne par planche, `ROW_HEIGHT` px, espaceur `plan_logic.HEADER_HEIGHT` en haut, aucune autre ligne**
  (leçon n°1). Libellé = chemin (« Parcelle Centre › T1R1 »), tronqué. SVG à droite dans un conteneur `overflow-x:auto`.
- Clic sur une barre : non nécessaire ; clic sur le libellé → sélectionne l'emplacement dans l'onglet Emplacements.

**Onglet « Assolement »** :
- Tableau HTML (ou `ui.table`) : lignes = planches, colonnes = années (de la plus ancienne à la plus récente occupation, +1 an),
  cellule = noms des espèces de l'année, fond = `family.color` (clair), **bordure rouge** si une alerte de rotation ou de capacité
  concerne la case, infobulle = texte de l'alerte.
- Légende des familles ; compteur « N alerte(s) ».

**Branchement `main.py`** :
- supprimer la clé `"parcellaire"` de `PLACEHOLDERS` **et** de la boucle `for _key, _route in (...)` ;
- ajouter `@ui.page("/parcellaire") @secured def parcellaire(): views_parcellaire.render()` et l'import.

**Tests UI** (`test_ui.py`, utilisateur NiceGUI) :
- `/parcellaire` s'ouvre, affiche les 5 groupes racine (Parcelle Centre, Parcelle Gauche, serre, Zone F, Zone Bois) ;
- sélectionner T1R4 affiche ses 2 séries ;
- créer un emplacement via le dialogue puis le retrouver dans l'arbre et en base (helper `q(db, ...)`) ;
- supprimer un groupe : message d'impact, puis arbre mis à jour ;
- lecture seule : boutons d'écriture désactivés ;
- onglet Assolement : une alerte visible après avoir créé le scénario de rotation (étape 4).
- Vérifier que `/taches` et `/semences` affichent toujours leur « Module prévu en phase… » (la boucle de `main.py` a changé).

Commit : `parcellaire: page /parcellaire (emplacements, occupation, assolement)`

---

### Étape 7 : lien avec le plan de culture (`views_plan.py`)

Dans le dialogue de série :
1. Le sélecteur « Emplacements » propose **les planches uniquement** (`is_leaf`), libellé = `path`, groupé par racine ;
   conserver la sélection existante même si elle pointe sur un groupe (ne pas la perdre à l'édition).
2. Sous l'aperçu des dates, afficher en orange les phrases de `store.alerts_for_planting(...)` (recalculées à chaque changement
   de date, de durée, de longueur ou d'emplacement). Les alertes **informent** : elles n'empêchent pas l'enregistrement.
3. Afficher « Libre sur la planche : X m » quand un seul emplacement est choisi (`bed_length` moins la somme des longueurs qui se chevauchent).
4. Conserver les longueurs par emplacement (`locations_from_form` existe déjà) : ne pas réintroduire la régression de la phase 2.

**Tests** : le dialogue propose T1R1 et pas « Parcelle Centre » ; une alerte de rotation apparaît pour le scénario de l'étape 4 ;
enregistrer malgré l'alerte réussit.

Commit : `plan: emplacements (planches) et alertes dans le dialogue de série`

---

### Étape 8 : finitions

1. README : section « Parcellaire et assolement » (5 à 8 lignes) **et** rappel pour le déploiement Docker : le code vit dans le
   volume `qrop_source`, initialisé une seule fois ; après une mise à jour, remplacer les fichiers par SFTP puis redémarrer `app`
   (ne jamais utiliser `docker compose down -v`, il efface aussi la base).
2. Impression : `@media print` existe déjà ; vérifier que les trois onglets s'impriment (masquer les boutons avec `no-print`).
3. `docs/QUESTIONS.md` : consigner la règle de rotation (section 2) et toute autre hypothèse prise.
4. Mettre à jour le texte « Raccourcis » de `ui_kit.about()` seulement si nécessaire (Ctrl/Alt+3 mène déjà à `/parcellaire`).

Commit : `parcellaire: finitions, README, questions ouvertes`

---

## 6. Critères d'acceptation globaux

- [ ] `pytest` entièrement vert (anciens et nouveaux tests).
- [ ] `PRAGMA integrity_check` = `ok` et `PRAGMA foreign_key_check` vide après chaque scénario d'écriture.
- [ ] `user_version` inchangé, aucun changement de schéma ; la base reste ouvrable dans Qrop.
- [ ] `/parcellaire` : arbre de 24 emplacements, surface totale des planches **89,8 m²** sur `qrop.db`.
- [ ] Créer, renommer, déplacer, supprimer un emplacement fonctionne ; la suppression ne supprime jamais de série ni de récolte.
- [ ] Une alerte de rotation et une de capacité sont produites sur les scénarios de test, et affichées dans l'onglet Assolement
  et dans le dialogue de série.
- [ ] **Alignement vérifié** : dans l'onglet Occupation, chaque libellé est en face de sa ligne d'occupation
  (même hauteur de ligne, même espaceur d'en-tête).
- [ ] Interface entièrement en français ; texte de la base échappé une seule fois dans les SVG.

## 7. Pièges à éviter (rappel)

- Les dimensions d'un **groupe** ne servent à rien : calculer depuis les feuilles.
- `path_width` est en **centimètres**, `bed_width` en **mètres**.
- `bed_length` est un `INTEGER` : ne pas stocker de décimales.
- `planting_view` est en lecture seule et regroupe par série : ne pas l'utiliser pour `planting_location.length`.
- Supprimer un emplacement supprime ses descendants : toujours afficher l'impact avant de confirmer.
- Un `ON DELETE CASCADE` ne supprime pas les **tâches** liées, seulement la liaison : nettoyer les orphelines avec prudence.
- Cycles dans `parent_id` possibles sur une base corrompue : la lecture ne doit jamais boucler.
- Les noms d'emplacements ne sont pas uniques dans le schéma : l'unicité chez un même parent est une règle **de l'application**.
- NiceGUI : `.refresh()` après chaque écriture ; les dialogues se détruisent sur `hide`.
