# Module « Parcellaire et assolement » (phase 3) : cahier des charges pour agent IA

Plan d'exécution pas à pas pour un agent IA. **Suivre les étapes dans l'ordre, sans improviser
l'architecture.** Chaque étape est petite : fichiers, signatures, tests, message de commit.

Source d'inspiration, **lue en entier** : <https://qrop.frama.io/fr/use/location-view/>
(vue « Parcellaire et assolement » de DBGarden). Ce module complète `docs/PLAN_DE_CULTURE.md` (phase 2, déjà livrée,).

## Révision : ce que dit la page DBGarden et ce qui a été retenu

La première version (archiver dans git) de ce document avait été écrite **sans lire la page**. Après lecture, voici les écarts.

| Ce que fait Qrop (page officielle) | Décision pour ce projet |
|---|---|
| **Une seule vue** : panneau des emplacements à gauche, panneau des « séries à placer » à droite (masquable, avec recherche). | **Adopté** : c'est la vue principale de `/parcellaire`. |
| **Affectation des séries par glisser-déposer** ; si on survole un emplacement sans place, le curseur est interdit. | **Adopté**, mais d'abord en **cliquer-placer** (plus simple et testable) ; le glisser-déposer est une étape bonus (étape 9). *Absent de ma première version : c'était le cœur de la vue.* |
| Déposer sur un **groupe** : la série est répartie sur tous les sous-emplacements **disponibles et nécessaires**. | **Adopté** (algorithme de répartition, section 2). |
| `Ctrl` + dépôt : affecte aux **emplacements suivants** celui visé. | **Adopté** (bouton « Placer ici et suivants » + `Ctrl` au glisser-déposer). |
| Navigation par **année** (flèches extérieures) et **saison** (flèches intérieures) ; le tableau montre **toute l'année** ; la saison choisie est seulement matérialisée par une **bande grisée** sur le calendrier (pas de filtre). | **Adopté** (saisons de 3 mois, section 2). Les saisons ne sont **pas** dans `dbgarden.db` : état de l'interface uniquement. |
| **Icône de conflit** sur l'emplacement (survol = liste) quand une série **ne respecte pas l'intervalle de rotation** de sa famille. | **Adopté**. La page **ne donne pas la formule** : ma règle (section 2) reste un choix **non vérifié**. |
| **Icône d'historique** : séries passées de l'emplacement. | **Adopté** (*absent de ma première version*). |
| Édition : **ajouter, dupliquer, supprimer** des emplacements ; « Ajouter des emplacements » (racine) et « Ajouter des sous-emplacements » (sélection, éventuellement **plusieurs** à la fois). | **Adopté** (*la duplication manquait*). |
| Dialogue de création : nom, longueur, largeur, **nombre**. Nommage auto : **numérique** (3 → 3,4,5…), **1 ou 2 lettres** (SA → SA,SB,SC…), **libre** (chiffre ajouté). | **Adopté** (remplace mon `prefix + numéro`). |
| Fond coloré selon le niveau pour les groupes, **blanc** pour les emplacements sans enfants. | **Adopté** (style de l'arbre). |
| Raccourcis : `Ctrl+F` recherche, `Ctrl+←/→` saison, `Ctrl+↓/↑` année. | **Adopté** (étape 10, optionnel). |

**Libertés prises (améliorations par rapport à DBGarden)** :
- Onglet **Occupation** : diagramme des planches sur 12 mois (comme le plan de culture).
- Onglet **Assolement** : tableau planches × années avec alertes.
- Alertes de **sur-occupation** (en plus de la rotation) et alertes **dans le dialogue de série** du plan de culture.
- Surface, surface avec allées, serre, largeur d'allée (non présents dans le dialogue de création de DBGarden).

---

## 0. Règles impératives (à relire avant chaque étape)

1. **Ne jamais modifier le schéma SQLite** (ni table, ni colonne, ni vue). `EXPECTED_SCHEMA = 19`.
2. **Écritures uniquement via `Store.write()`**, lectures via `Store.read()`. Aucun `sqlite3.connect` ailleurs.
3. **Erreurs utilisateur = `DBGardenError`** (message français), affichées avec `notify_error`.
4. **Interface en français** ; dates via `ui_kit.fmt_date`, nombres via `ui_kit.fr_num`.
5. **Logique pure dans `monbeaujardin/logic/parcel_logic.py`** (sans base ni NiceGUI), l'UI ne fait que l'appeler.
6. **Chaque étape se termine par `pytest` vert puis un commit.** Ne pas enchaîner deux étapes sans commit.
7. **Pas de nouvelle dépendance.**
8. Information manquante : ne pas deviner, l'écrire dans `docs/QUESTIONS.md` et choisir l'option la plus simple et réversible.

### Leçons de la phase 2 (erreurs déjà commises, ne pas les refaire)

| Problème rencontré | Règle |
|---|---|
| Libellés de gauche décalés par rapport aux barres du SVG | Toute liste à gauche d'un SVG utilise **exactement** `ROW_HEIGHT` par ligne et un espaceur de `plan_logic.HEADER_HEIGHT` en haut. **Aucune ligne de titre de groupe en plus.** SVG en largeur fixe (`width="900"`), jamais `100%`. |
| L'édition écrasait des champs absents du formulaire (`finished`, longueurs par emplacement) | Un `UPDATE` ne touche que les colonnes **présentes** dans les valeurs reçues. Tester « modifier puis relire » pour chaque champ non affiché. |
| Seule la création était testée | Pour chaque fonction d'écriture : tests de **création, modification, suppression, refus en lecture seule**, puis `PRAGMA integrity_check` et `foreign_key_check`. |
| Le helper `rows()` de `tests/test_store.py` ne valide pas la transaction | Pour écrire dans une base de test, utiliser `run(db, sql, *args)` (déjà dans `tests/test_store.py`). |
| Texte de la base échappé deux fois dans le SVG | `html.escape` **une seule fois**, au moment d'écrire dans le SVG. |
| Code non mis à jour en Docker (volume `dbgarden_source`) | À la fin, rappeler dans le README comment mettre à jour le code déployé. |

### Environnement de test

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt -r requirements-dev.txt
.venv/bin/python -m pytest -q      # état actuel : 44 tests verts
```

Les tests copient `dbgarden.db` dans un dossier temporaire (`tests/conftest.py`). **Ne jamais écrire dans le `dbgarden.db` du dépôt.**

---

## 1. Ce que contient la base (vérifié sur `dbgarden.db`)

### Tables

| Table | Rôle |
|---|---|
| `location` | Un emplacement. Colonnes : `name`, `bed_length` (m, entier), `bed_width` (m), `path_width` (**cm**), `surface` (m²), `parent_id`, `greenhouse` (0/1). |
| `planting_location` | Série ↔ emplacement : `length` (m occupés), `surface` (m²). Clé primaire `(planting_id, location_id)`. |
| `location_task`, `location_note`, `location_expense` | Tâches, notes, dépenses rattachées à un emplacement (**vides** sur `dbgarden.db`). |
| `family.interval` | Rotation minimale en **années** (0 = aucune contrainte). Sur `dbgarden.db` : Alliacées 4, Apiacées 3, Astéracées 2, Chénopodiacées 3, Cucurbitacées 4, Fabacées 2, Solanacées 4 ; Brassicacées, Valérianacées, Lamiacée 0. |
| `planting_view` (vue, lecture seule) | Dates calculées d'une série : `planting_date`, `end_harvest_date`, `family`, `family_id`, `family_interval`, `crop`, `crop_color`. |

### Hiérarchie

`location.parent_id` forme un arbre de profondeur libre (24 emplacements, 2 niveaux sur `dbgarden.db`) :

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
  la surface d'un groupe = somme des surfaces de ses feuilles. Sur `dbgarden.db` : 19 feuilles, **89,8 m²** au total.
- Surface d'une planche : `bed_length × bed_width` (m²). « Avec allées » : `bed_length × (bed_width + path_width/100)`
  (même règle que `dbgarden_db.load_surfaces`). Si `bed_length` ou `bed_width` est NULL : surface inconnue (`None`), jamais 0.
- Seules **7 séries sur 38** ont un emplacement (6 emplacements) : tolérer des séries sans emplacement.
- Aucune série n'est posée sur un groupe sur `dbgarden.db`, mais c'est permis par le schéma : le code doit le tolérer.
- Les clés étrangères en cascade : supprimer un emplacement supprime **ses enfants** et ses lignes
  `planting_location`, `location_task`, `location_note`, `location_expense`. Les **séries ne sont pas supprimées**
  (elles perdent seulement leur emplacement).

### Requête d'arbre validée (testée sur `dbgarden.db`, 24 lignes)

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

### Saisons (état de l'interface, **pas** dans la base)

DBGarden navigue par année et par saison ; `dbgarden.db` ne contient pas de table de saisons. Ce projet définit 4 saisons fixes de 3 mois :
0 = janv.–mars, 1 = avr.–juin, 2 = juil.–sept., 3 = oct.–déc.
`parcel_logic.season_range(year, index) -> (debut_iso, fin_iso)` (fin = dernier jour du mois, années bissextiles comprises).
Une série appartient à la saison si son intervalle d'occupation chevauche cette plage.
Saison par défaut à l'ouverture : celle qui contient la date du jour **si** des séries la chevauchent, sinon la saison de
`Store.default_plan_year()` ayant le plus de séries.

### Intervalle d'occupation d'une série

`[planting_date, end_harvest_date]` de `planting_view` (pour un semis direct, `planting_date` = date de semis).
Les séries sans dates sont ignorées pour l'occupation et la rotation (elles restent listées « à placer »).
Deux intervalles **se chevauchent** si `a.debut <= b.fin and b.debut <= a.fin` (bornes incluses).

### Emplacements « liés »

Deux emplacements sont **liés** s'ils sont identiques, ou si l'un est ancêtre de l'autre.
Une série posée sur un groupe occupe donc tous ses descendants.

### Longueurs (toutes en **mètres entiers** dans `planting_location`)

- `planting.length` est un réel (4.0) ; `planting_location.length` est un **entier**. Toute répartition travaille en mètres entiers :
  le dernier emplacement reçoit `ceil(reste)`.
- Longueur à placer d'une série = `planting.length − somme(planting_location.length)` (jamais négative).
- **Place libre** d'une planche pour une série (intervalle `[d, f]`, planche de longueur `L`, on exclut la série elle-même) :
  `L − max(occupation(t))` pour `t` dans `{d}` ∪ `{début des autres séries qui commencent dans [d, f]}`,
  où `occupation(t)` = somme des `length` des séries liées à la planche dont l'intervalle contient `t`.
  `L` inconnu (`None`) → place libre **infinie** (pas de limite).

### Affectation d'une série à un emplacement (comportement de DBGarden)

`distribute(rows, occupations, planting, target_id, following=False) -> list[{location_id, length}]` :
1. `cibles` = planches (feuilles) sous `target_id`, dans l'ordre de l'arbre ; si `target_id` est lui-même une planche : `[target_id]`.
2. Si `following` (équivalent de `Ctrl`) : ajouter, après, les planches des **frères suivants** de `target_id` (même parent, ordre de l'arbre), groupes développés.
3. Parcourir `cibles` ; pour chaque planche, allouer `min(place_libre, reste)` (entier, > 0) ; s'arrêter quand `reste == 0`.
4. S'il reste une longueur après la dernière cible : `DBGardenError("Pas assez de place : il manque N m.")` et **rien n'est écrit**.
5. Sans `following` et cible = planche : la série entière doit tenir, sinon erreur (équivalent du curseur « interdit »).
6. Si la série a déjà une affectation sur une planche de la cible, la réutiliser (cumuler) plutôt que dupliquer la ligne.

### Alerte 1 : sur-occupation d'une planche

Pour une planche de `bed_length` connue, il y a **conflit** si `max(occupation(t)) > bed_length` pour un instant `t`
(début d'une série). Une alerte **par planche** (le premier instant le plus chargé), avec la date, les séries présentes,
la longueur totale et `bed_length`.

### Alerte 2 : rotation (assolement)

La page DBGarden dit seulement qu'un conflit apparaît quand une série « ne respecte pas l'intervalle de rotation de sa famille ».
**La formule n'est pas donnée** ; règle retenue ici (à confirmer, voir `docs/QUESTIONS.md`) :

Pour une série affichée `S` et une série `A` de **même famille**, sur des emplacements **liés**, avec `family_interval > 0` :
conflit si `A` est **antérieure** à `S` (ou la même année, `A` démarrant avant) et
`0 <= annee(S.planting_date) − annee(A.planting_date) < family_interval`.
Exemple : Solanacées (intervalle 4) en 2022 puis 2025 → conflit (3 < 4) ; en 2026 → pas de conflit (4).
Le conflit est porté par la série **la plus récente** (celle qui s'affiche dans la saison). Il n'existe que dans `parcel_logic.rotation_conflicts`.

### Nommage automatique (comme DBGarden)

`parcel_logic.generate_names(base: str, count: int) -> list[str]` :
- `base` entièrement numérique (`"3"`, `count=6`) → `3, 4, 5, 6, 7, 8` ;
- 1 ou 2 lettres (`"SA"`, 6) → `SA, SB, SC, SD, SE, SF` (on incrémente la **dernière** lettre, casse conservée ;
  dépasser `Z` → `DBGardenError("Pas assez de lettres pour numéroter.")`) ;
- sinon (nom libre, `"Planche"`) → `Planche 1, Planche 2, …` (espace avant le chiffre : choix de ce projet) ;
- `count` entre 1 et 100 ; nom vide → `DBGardenError`.

---

## 3. Périmètre

### Inclus

Page `/parcellaire` avec **trois onglets** :

1. **Parcellaire** (vue principale, calquée sur DBGarden) :
   - barre : case « Séries à placer », recherche, flèches année/saison, bouton « Mode édition » ;
   - **panneau des emplacements** : arbre avec, pour chaque emplacement, les séries de la saison (pastilles couleur d'espèce),
     la place restante, l'icône de **conflit** (survol = liste) et l'icône d'**historique** ;
   - **panneau des séries à placer** : séries de la saison avec la longueur **restant à placer** ;
   - **mode édition** : ajouter des emplacements, ajouter des sous-emplacements, dupliquer, modifier, déplacer, supprimer ;
   - **affectation** : sélectionner une série puis « Placer ici » / « Placer ici et suivants » (glisser-déposer en étape bonus).
2. **Occupation** (amélioration) : diagramme des planches sur 12 mois pour une année.
3. **Assolement** (amélioration) : tableau planches × années, cases colorées par famille, bordure rouge si alerte.

Aussi : sélecteur d'emplacements du plan de culture avec chemin complet et alertes dans le dialogue de série.

### Exclu (autres phases)

Calendrier des tâches liées aux emplacements (phase 4), dépenses et notes par emplacement, plan dessiné du jardin,
import/export, photos.

---

## 4. Architecture cible

```
monbeaujardin/logic/parcel_logic.py      NOUVEAU   fonctions pures : arbre, noms, saisons, place libre, répartition, alertes, SVG
monbeaujardin/views/views_parcellaire.py NOUVEAU   page /parcellaire (3 onglets)
monbeaujardin/logic/plan_logic.py        MODIFIÉ   extraction de la grille des mois réutilisable (étape 8)
monbeaujardin/core/store.py             MODIFIÉ   emplacements (lecture + écriture), affectation, alertes
monbeaujardin/views/views_plan.py        MODIFIÉ   sélecteur d'emplacements + alertes dans le dialogue (étape 7)
main.py              MODIFIÉ   route /parcellaire ; retirer "parcellaire" de PLACEHOLDERS et de la boucle
tests/test_parcel_logic.py NOUVEAU
tests/test_store.py, tests/test_ui.py MODIFIÉS
README.md            MODIFIÉ
docs/QUESTIONS.md    NOUVEAU (si absent)
```

---

## 5. Étapes

### Étape 1 : logique pure (`monbeaujardin/logic/parcel_logic.py`)

Entrées = dictionnaires/listes simples, **aucun accès base**.

```python
def generate_names(base: str, count: int) -> list[str]: ...                   # section 2
def season_range(year: int, season: int) -> tuple[str, str]: ...              # section 2
def build_tree(rows: list[dict]) -> list[dict]:
    """rows = requête d'arbre (section 1). Retourne les lignes enrichies de `children` (ids),
    `area` et `area_with_paths` (m²), dans l'ordre d'affichage. Groupe : somme des feuilles (None si inconnu)."""
def leaf_area(row: dict, with_paths: bool = False) -> float | None: ...
def descendants(rows, location_id) -> set[int]: ...                            # sans lui-même
def ancestors(rows, location_id) -> set[int]: ...                              # sans lui-même
def leaves_under(rows, location_id) -> list[int]: ...                          # planches, ordre de l'arbre
def following_siblings(rows, location_id) -> list[int]: ...                    # même parent, après lui
def linked(rows, a: int, b: int) -> bool: ...
def overlaps(a: tuple[str, str], b: tuple[str, str]) -> bool: ...              # bornes incluses
def free_length(rows, occupations, location_id, start, end, exclude_planting_id=None) -> float: ...   # section 2
def distribute(rows, occupations, planting: dict, target_id: int, following: bool = False) -> list[dict]: ...
def capacity_conflicts(rows, occupations) -> list[dict]: ...
def rotation_conflicts(rows, occupations) -> list[dict]: ...
```

Formes des données :
- `occupations` : `{planting_id, location_id, length, start, end, crop, family_id, family, interval}` (une ligne par couple série/emplacement).
- `planting` (pour `distribute`) : `{planting_id, length, start, end}` + `existing` (affectations actuelles de la série).
- `capacity_conflicts` → `[{location_id, date, planting_ids, total_length, bed_length}]`.
- `rotation_conflicts` → `[{location_id, planting_id, previous_planting_id, family, interval, years_apart}]`.

Contraintes :
- Aucune division par zéro ; dimensions `None` → surface `None`, place libre infinie.
- `distribute` ne modifie rien et **lève `DBGardenError` sans résultat partiel**.
- Une série n'est jamais en conflit avec elle-même ; chaque conflit n'est signalé qu'une fois.
- Détecter les **cycles** dans `parent_id` (base corrompue) : `build_tree` ignore un nœud déjà visité au lieu de boucler.

**Tests** (`tests/test_parcel_logic.py`, sans base), avec un petit arbre en dur :
- `generate_names("3", 6) == ["3","4","5","6","7","8"]`, `generate_names("SA", 6)` → `SA…SF`, `generate_names("A", 3)`,
  `generate_names("Planche", 2) == ["Planche 1","Planche 2"]`, dépassement de `Z`, `count` 0 et 101, nom vide ;
- `season_range(2024, 0) == ("2024-01-01","2024-03-31")`, `season_range(2024, 1) == ("2024-04-01","2024-06-30")`, `season_range(2024, 3)` finit le `2024-12-31` ;
- surface d'un groupe = somme des feuilles, **différente** de `bed_length × bed_width` du groupe (le piège) ;
- `linked` : même planche, parent/enfant, frères (non liés) ; `following_siblings` ;
- `free_length` : planche de 4 m avec une série de 3 m qui chevauche → 1 m ; qui ne chevauche pas → 4 m ; `bed_length=None` → infini ;
- `distribute` : série de 6 m sur un groupe de 3 planches de 4 m libres → `[4, 2]` ; planche 1 déjà pleine → `[0 ignoré, 4, 2]` ;
  série de 20 m sur 3 planches de 4 m → `DBGardenError` ; cible = planche trop petite → `DBGardenError` ; `following=True` continue chez les frères ;
  longueur 4.5 → dernier emplacement `ceil` ;
- capacité : 2 séries de 3 m qui se chevauchent sur 4 m → 1 alerte ; non chevauchantes → aucune ; série sur le groupe parent compte pour ses planches ;
- rotation : Solanacées 2022/2025 → conflit sur la série de 2025 ; 2022/2026 → aucun ; intervalle 0 → aucun ; même année → conflit ;
  série posée sur le groupe parent d'une planche → conflit avec une série de la planche.

Commit : `parcellaire: logique pure (arbre, noms, saisons, répartition, alertes)`

---

### Étape 2 : lecture (`Store`)

Dans `monbeaujardin/core/store.py`, à côté de `list_locations` :

```python
def location_rows(self) -> list[dict]: ...      # requête d'arbre de la section 1
def location_tree(self) -> list[dict]: ...      # parcel_logic.build_tree(self.location_rows())
def get_location(self, location_id: int) -> dict | None:
    """Ligne de l'arbre + `children` + `usage` : séries directes, séries dans les descendants, tâches, notes."""
def location_occupations(self, year: int | None = None, season: int | None = None) -> list[dict]:
    """Une ligne par (série, emplacement) : planting_id, location_id, length (repli sur planting.length),
    start (= planting_date), end (= end_harvest_date), crop, crop_color, variety, family_id, family, interval, finished.
    year/season : ne garder que les séries dont l'intervalle chevauche la plage (season_range)."""
def plantings_to_place(self, year: int, season: int | None = None, search: str = "",
                       include_placed: bool = False) -> list[dict]:
    """Séries de la saison (planting_view) avec `to_place` = longueur restant à placer et `assigned` = liste des affectations.
    Par défaut seulement celles où to_place > 0. `search` : espèce, variété, famille (insensible à la casse/accents)."""
def location_history(self, location_id: int) -> list[dict]:
    """Toutes les séries passées/présentes de l'emplacement ET de ses descendants, triées par date de plantation décroissante :
    planting_id, crop, variety, family, planting_date, end_harvest_date, location_name."""
```

`list_locations()` **existe déjà et est utilisée par `monbeaujardin/views/views_plan.py`** : la conserver compatible
(clés `location_id`, `name`, `parent_name`) et **ajouter** `path`, `depth`, `is_leaf`. Ne rien retirer.

⚠️ `planting_view` regroupe par série : lire la longueur **par emplacement** directement dans `planting_location`, jamais via la vue.
Pour `to_place`, utiliser `COALESCE(SUM(pl.length), 0)` en sous-requête.

**Tests** (fixture `db`) :
- 24 lignes d'arbre ; « Parcelle Centre › T1R4 » : `depth == 1`, `is_leaf` ; surface totale des feuilles = 89,8 ;
- `get_location(28)["usage"]` compte 2 séries ; `get_location(99999) is None` ;
- `location_occupations(2022)` contient la laitue et l'aubergine de T1R4 avec leurs dates ;
  en ne gardant que l'emplacement 28 : avec `season=0` seule la laitue (mars) apparaît, avec `season=2` seule l'aubergine ;
- `plantings_to_place(2022)` contient les séries non placées avec `to_place == length` et **pas** la série 1 (déjà placée en entier) ;
  `include_placed=True` la montre ; `search="tomate"` filtre ;
- `location_history(28)` : 2 lignes, la plus récente d'abord ;
- `list_locations()` garde ses clés historiques.

Commit : `parcellaire: lecture des emplacements, occupations et séries à placer`

---

### Étape 3 : écriture des emplacements (`Store`)

```python
def create_locations(self, parent_ids: list[int | None], base_name: str, count: int,
                     bed_length: int | None, bed_width: float | None) -> list[int]: ...
def save_location(self, values: dict, location_id: int) -> int: ...
def duplicate_location(self, location_id: int) -> int: ...
def move_location(self, location_id: int, new_parent_id: int | None) -> None: ...
def delete_location(self, location_id: int) -> None: ...
def location_delete_impact(self, location_id: int) -> dict: ...
```

**`create_locations`** (équivalent des boutons « Ajouter des emplacements » et « Ajouter des sous-emplacements » de DBGarden) :
- `parent_ids = [None]` → emplacements de premier niveau ; plusieurs parents → **les mêmes sous-emplacements sous chacun** (sélection multiple).
- Noms = `generate_names(base_name, count)`, calculés **par parent** ; si un nom existe déjà chez ce parent : `DBGardenError("Ce nom existe déjà ici : « X ».")`
  et **rien n'est créé** (une seule transaction pour tous les parents).
- `bed_length` entier ≥ 0, `bed_width` ≥ 0, vides → NULL. Les enfants héritent de `greenhouse` du parent.
- Retourne tous les ids créés.

**`save_location(values, location_id)`** (champs : `name`, `bed_length`, `bed_width`, `path_width` (cm), `surface`, `greenhouse`) :
nom non vide et unique chez ses frères ; valeurs ≥ 0 ; **ne met à jour que les clés présentes** (leçon n°2). `parent_id` ne change que par `move_location`.

**`duplicate_location`** : copie l'emplacement **et tout son sous-arbre** (dimensions, serre), pas les séries, tâches ni notes ;
nom = `"<nom> (copie)"`, puis `"(copie 2)"`… si déjà pris chez le même parent. Retourne l'id de la racine copiée.

**`move_location`** : refuser un déplacement sous lui-même ou sous un descendant ; vérifier l'unicité du nom chez le nouveau parent.

**`location_delete_impact`** : `{"locations", "plantings", "tasks", "notes", "expenses"}` (compte l'emplacement et ses descendants).
L'UI l'affiche avant de confirmer.

**`delete_location`** : une transaction, `DELETE FROM location WHERE location_id=?` (la cascade supprime enfants et liaisons ;
`PRAGMA foreign_keys=ON` est déjà activé par `Store.write()`). Supprimer ensuite les **tâches orphelines** (plus présentes dans `location_task`
**ni** dans `planting_task`) ; jamais une tâche encore liée ailleurs. Les séries et récoltes ne sont **jamais** supprimées.

**Tests** (création, **modification**, suppression, lecture seule, intégrité) :
- `create_locations([None], "J", 3, 8, 4)` → trois emplacements racine nommés `J`, `K`, `L` ;
- `create_locations([13, 49], "1", 3, 4, 0.8)` → « 1, 2, 3 » sous **chacun** des deux parents ;
- nom en double chez un frère → erreur **et aucune ligne créée** (compter avant/après) ;
- `save_location` : renommer **sans** envoyer les dimensions → dimensions conservées ;
- `duplicate_location(13)` : 5 emplacements copiés (groupe + 4 planches), noms `Parcelle Centre (copie)` ; une 2e copie → `(copie 2)` ;
- `move_location` valide, puis refusé sous un descendant ;
- `delete_location(13)` : enfants supprimés, séries **conservées** sans emplacement, récoltes intactes ;
- tâche liée à deux emplacements : reste après suppression d'un seul ;
- `store.read_only = True` → `DBGardenError` pour chaque écriture ;
- `_assert_db_ok(db)` (déjà dans `tests/test_store.py`) après chaque scénario.

Commit : `parcellaire: création, duplication, déplacement, suppression des emplacements`

---

### Étape 4 : affectation des séries (`Store`)

```python
def assign_planting(self, planting_id: int, location_id: int, following: bool = False) -> list[dict]: ...
def unassign_planting(self, planting_id: int, location_id: int | None = None) -> None: ...
```

**`assign_planting`** : lit la série (`get_planting`), ses affectations actuelles et `location_occupations()`, appelle
`parcel_logic.distribute(...)`, puis **dans une seule transaction** écrit les lignes `planting_location` (`INSERT` ou `UPDATE` de `length` si la
paire existe déjà). Retourne la liste `[{location_id, length}]` ajoutée. Erreur de place → `DBGardenError` et **rien n'est écrit**.
Une série sans dates (donc sans intervalle) → `DBGardenError("Cette série n'a pas de dates : impossible de la placer.")`.

**`unassign_planting(planting_id, location_id=None)`** : supprime la liaison pour cet emplacement (et ses descendants), ou **toutes**
les liaisons de la série si `location_id` est `None`.

> `Store.save_planting` (phase 2) écrit aussi `planting_location` : ne pas le modifier, mais vérifier par un test que les deux chemins
> d'écriture restent cohérents (une série affectée ici puis éditée dans le plan **garde** ses longueurs par emplacement).

**Tests** :
- série de 6 m **datée de 2022** (créée par `save_planting`) sur « Parcelle Gauche » : ses 7 planches sont libres en 2022 (les séries déjà placées y sont en 2026) → 2 liaisons (4 + 2) ; relire avec `get_planting` ;
- deuxième série qui chevauche, sur la même planche déjà pleine → `DBGardenError("Pas assez de place…")`, base inchangée ;
- `following=True` à partir de T2R6 : 8 m → T2R6 (4) + T2R7 (4) ; 10 m → `DBGardenError("… il manque 2 m.")` et base inchangée ;
- `unassign_planting(pid)` retire tout ; `unassign_planting(pid, 28)` retire seulement T1R4 ;
- lecture seule → `DBGardenError` ; intégrité de la base ;
- éditer une série affectée via `save_planting` sans toucher aux emplacements → longueurs inchangées.

Commit : `parcellaire: affectation et retrait des séries`

---

### Étape 5 : alertes (`Store`)

```python
def location_alerts(self, year: int, season: int | None = None) -> dict:
    """{"capacity": [...], "rotation": [...]}.
    capacity : calculée sur les occupations de la plage.
    rotation : calculée sur TOUTES les occupations (l'historique compte), mais ne garde que les conflits
    portés par une série de la plage (la plus récente, section 2)."""

def alerts_for_planting(self, values: dict, planting_id: int | None = None) -> list[str]:
    """Phrases françaises prêtes à afficher pour une série en cours de saisie (dialogue du plan) :
    values = {location_ids, planting_date, end_harvest_date, length, family_id}. Ne lit que la base, n'écrit rien."""
```

Messages (formes exactes) :
- `« Solanacées : déjà cultivée sur T1R4 en 2022 (rotation de 4 ans). »`
- `« T1R4 : 7 m prévus pour 4 m de planche autour du 2022-05-15. »`

**Tests** : scénario avec `save_planting` + `assign_planting` :
- aubergine (Solanacées) 2022 sur la planche 28 ; ajouter une série Solanacées en 2024 sur 28 → 1 alerte de rotation ; en 2026 → aucune ;
- deux séries de 3 m qui se chevauchent sur 4 m → 1 alerte de capacité ;
- `alerts_for_planting` renvoie les mêmes problèmes **avant** l'enregistrement ;
- `location_alerts(2022, 0)` ne contient pas l'alerte portée par une série d'été.

Commit : `parcellaire: alertes de capacité et de rotation`

---

### Étape 6 : page `/parcellaire`, onglet « Parcellaire » (`monbeaujardin/views/views_parcellaire.py`)

`render()` calquée sur `views_plan.render()` : `with page_frame("parcellaire")`, `require_db()`, `ui.refreshable`.
Les vues « Parcellaire » et « Assolement » se choisissent dans les sous-entrées du menu latéral.
État : `view = {"year", "season", "search", "show_plantings": True, "edit": False, "selected": None, "picked": None}`.

**Barre** (comme DBGarden) : case « Séries à placer » ; champ de recherche ; flèches `«` `‹` `›` `»` = année précédente, saison précédente,
saison suivante, année suivante (libellé « 2022 · Printemps ») ; bouton « Mode édition » (désactivé si `not store.writable`).

**Panneau des emplacements** (gauche) :
- une ligne par emplacement, indentée selon `depth`, **fond coloré selon le niveau pour les groupes** (jaune pâle niveau 0, puis plus clair),
  **fond blanc pour les planches** ;
- à droite de chaque ligne : place restante (« 1 m libres » ou « complet »), icône ⚠ **conflit** (infobulle = liste des alertes de l'emplacement
  pour la saison), icône 🕘 **historique** (ouvre un dialogue avec `location_history`) ;
- sous le nom : pastilles des séries de la saison (couleur `crop_color`, texte « Espèce — variété · n m », clic = désaffecter avec confirmation) ;
- clic sur une ligne = la sélectionne (utile pour le mode édition) ;
- **chaque ligne fait la même hauteur** et reste lisible : pas de table imbriquée (les groupes pliables ne sont pas requis).

**Panneau des séries à placer** (droite, masquable par la case) :
- `store.plantings_to_place(year, season, search)` ; chaque carte : « Espèce — variété », dates, `reste X m`, couleur d'espèce ;
- clic sur une carte = la **choisit** (`view["picked"]`, surbrillance) ; clic à nouveau = annule ;
- quand une série est choisie, chaque ligne d'emplacement affiche deux boutons : **« Placer ici »** et **« Placer ici et suivants »** ;
  les boutons sont **grisés** avec l'infobulle « Pas de place » si `parcel_logic.free_length(...) <= 0` sur toutes les planches cibles ;
- clic sur un bouton → `store.assign_planting(...)` dans `try/except DBGardenError` → `notify_error(e)` ou `ui.notify(...)` puis `content.refresh()`.

**Mode édition** (barre d'outils en plus) :
- « Ajouter des emplacements » (racine) et « Ajouter des sous-emplacements » (sous l'emplacement **ou les emplacements cochés**) →
  dialogue : nom, longueur, largeur, nombre + **aperçu des noms générés** (`generate_names`) ; erreurs en rouge dans le dialogue ;
- « Dupliquer », « Modifier » (nom, longueur, largeur, allée en cm, serre ; aperçu de la surface), « Déplacer » (select du nouveau parent, racine possible),
  « Supprimer » (`ui_kit.confirm` affichant `location_delete_impact`) ;
- les cases à cocher n'apparaissent qu'en mode édition (`ui.checkbox` par ligne, état dans `view["checked"]`).

**Branchement `main.py`** :
- supprimer la clé `"parcellaire"` de `PLACEHOLDERS` **et** de la boucle `for _key, _route in (...)` ;
- ajouter `@ui.page("/parcellaire") @secured def parcellaire(): views_parcellaire.render()` et l'import.

**Tests UI** (`tests/test_ui.py`, utilisateur NiceGUI) :
- `/parcellaire` s'ouvre et affiche « Parcelle Centre », « Zone Bois » ; en saison 1 de 2022 la laitue de T1R4 apparaît ;
- changer d'année/saison met à jour les pastilles ;
- choisir une série puis « Placer ici » sur une planche libre crée la liaison (vérifier en base avec `q(db, ...)`) ;
- placer sur une planche pleine : message d'erreur, base inchangée ;
- « Placer ici » sur un groupe répartit sur plusieurs planches ;
- mode édition : ajouter 3 sous-emplacements « 1 » à deux parents cochés → 6 lignes en base ; dupliquer ; supprimer avec message d'impact ;
- lecture seule : boutons d'écriture désactivés ;
- `/taches` et `/semences` affichent toujours « Module prévu en phase… ».

Commit : `parcellaire: page /parcellaire (vue parcellaire, affectation, édition)`

---

### Étape 7 : lien avec le plan de culture (`monbeaujardin/views/views_plan.py`)

Dans le dialogue de série :
1. Le sélecteur « Emplacements » propose **les planches uniquement** (`is_leaf`), libellé = `path`, groupé par racine ;
   **conserver** la sélection existante même si elle pointe sur un groupe (ne pas la perdre à l'édition).
2. Sous l'aperçu des dates, afficher en orange les phrases de `store.alerts_for_planting(...)`, recalculées à chaque changement de date, de durée,
   de longueur ou d'emplacement. Les alertes **informent** : elles n'empêchent pas l'enregistrement.
3. Afficher « Libre sur la planche : X m » quand un seul emplacement est choisi (`parcel_logic.free_length`).
4. Conserver les longueurs par emplacement (`locations_from_form` existe déjà) : ne pas réintroduire la régression de la phase 2.

**Tests** : le dialogue propose T1R1 et pas « Parcelle Centre » ; une alerte de rotation apparaît pour le scénario de l'étape 5 ;
enregistrer malgré l'alerte réussit.

Commit : `plan: emplacements (planches) et alertes dans le dialogue de série`

---

### Étape 8 : onglets « Occupation » et « Assolement » (améliorations)

1. **Refactor minimal de `plan_logic.build_plan_svg`** : extraire « mois + grille verticale » dans
   `month_grid_svg(year: int, width: int, height: int) -> list[str]`, appelée par `build_plan_svg`. Sortie identique : les tests SVG existants restent verts.
2. Dans `monbeaujardin/logic/parcel_logic.py` :

```python
def build_occupation_svg(beds: list[dict], occupations: list[dict], year: int, today: str,
                         width: int = 900, row_height: int = 22) -> str: ...
```
- une ligne par planche (ordre de `beds`), une barre par série (couleur `crop_color`) bornée à l'année ;
- **une planche = exactement `row_height` px**, même si plusieurs séries s'y chevauchent (sous-lignes de `row_height / n`) ;
- hauteur totale = `plan_logic.HEADER_HEIGHT + len(beds) * row_height` ; contour rouge si alerte de capacité ;
- `<title>` par barre ; texte échappé **une seule fois** ; ligne « aujourd'hui » `#d32f2f`.
3. **Onglet Occupation** : sélecteur d'année + filtre de groupe ; colonne de gauche = **une ligne par planche, `ROW_HEIGHT` px,
   espaceur `plan_logic.HEADER_HEIGHT` en haut, rien d'autre** (leçon n°1) ; SVG à droite en largeur fixe dans un conteneur `overflow-x:auto`.
4. **Onglet Assolement** : tableau planches × années (de la plus ancienne occupation à l'année suivante la plus récente) ; cellule = espèces,
   fond = couleur de famille (clair), **bordure rouge** si alerte de rotation/capacité, infobulle = texte ; légende des familles ; compteur d'alertes.

**Tests** : hauteur du SVG ; deux séries chevauchantes sur une planche = deux `rect` dans la même ligne ; série hors année → aucune barre ;
échappement de `<script>` ; planche vide = ligne présente ; test UI : l'onglet Assolement montre une bordure d'alerte après le scénario de rotation.

Commit : `parcellaire: onglets occupation et assolement`

---

### Étape 9 (bonus) : glisser-déposer

À ne faire que si les étapes 1 à 8 sont **vertes et fusionnées**. Même comportement que le cliquer-placer, sans nouvelle logique serveur :
- cartes de séries : `.props("draggable=true")` ; `on("dragstart", ...)` mémorise `view["picked"]` côté serveur ;
- lignes d'emplacements : `.on("dragover.prevent", ...)` et `.on("drop", handler, args=["ctrlKey"])` ;
- le gestionnaire appelle `store.assign_planting(picked, location_id, following=e.args["ctrlKey"])` ;
- survol : afficher en infobulle les dates de plantation et de fin de récolte (équivalent des « deux barres » de DBGarden).
Tester par appel direct du gestionnaire (le glisser réel n'est pas testable avec l'utilisateur simulé).

Commit : `parcellaire: glisser-déposer des séries`

---

### Étape 10 : finitions

1. **Raccourcis** (comme DBGarden, dans la vue Parcellaire uniquement) : `Ctrl+F` recherche, `Ctrl+←/→` saison, `Ctrl+↓/↑` année
   (`ui.keyboard`, voir `monbeaujardin/views/ui_kit.py` ligne ~138 pour le motif ; ne pas entrer en conflit avec `Ctrl+1…6` déjà utilisés). Mettre à jour le texte de `ui_kit.about()`.
2. README : section « Parcellaire et assolement » (5 à 8 lignes) **et** rappel pour le déploiement Docker : le code vit dans le volume
   `dbgarden_source`, initialisé une seule fois ; après une mise à jour, remplacer les fichiers par SFTP puis redémarrer `app`
   (ne jamais utiliser `docker compose down -v`, il efface aussi la base).
3. Impression : `@media print` existe déjà ; masquer les boutons avec `no-print`.
4. `docs/QUESTIONS.md` : consigner la règle de rotation (section 2), les saisons de 3 mois, le nommage libre avec espace, et toute autre hypothèse.

Commit : `parcellaire: raccourcis, finitions, README, questions ouvertes`

---

## 6. Critères d'acceptation globaux

- [ ] `pytest` entièrement vert (anciens et nouveaux tests).
- [ ] `PRAGMA integrity_check` = `ok` et `PRAGMA foreign_key_check` vide après chaque scénario d'écriture.
- [ ] `user_version` inchangé, aucun changement de schéma ; la base reste ouvrable dans DBGarden.
- [ ] `/parcellaire` : 24 emplacements, surface totale des planches **89,8 m²** sur `dbgarden.db`.
- [ ] **Comme dans DBGarden** : navigation année/saison ; panneau des séries à placer avec recherche ; affectation d'une série à une planche,
  à un groupe (répartition automatique) et « et suivants » ; impossibilité de placer sans place libre ; icônes de conflit et d'historique.
- [ ] Ajouter des emplacements et des sous-emplacements (plusieurs parents à la fois), nommage automatique numérique / lettres / libre,
  dupliquer, modifier, déplacer, supprimer ; la suppression ne supprime jamais de série ni de récolte.
- [ ] Une alerte de rotation et une de capacité sont produites sur les scénarios de test ; elles s'affichent dans la vue Parcellaire,
  l'onglet Assolement et le dialogue de série du plan.
- [ ] **Alignement vérifié** : dans l'onglet Occupation, chaque libellé est en face de sa ligne d'occupation
  (même hauteur de ligne, même espaceur d'en-tête).
- [ ] Interface entièrement en français ; texte de la base échappé une seule fois dans les SVG.
- [ ] `docs/QUESTIONS.md` consigne la règle de rotation (non vérifiée) et les hypothèses de saisons.

## 7. Pièges à éviter (rappel)

- Les dimensions d'un **groupe** ne servent à rien : calculer depuis les feuilles.
- `path_width` est en **centimètres**, `bed_width` en **mètres**.
- `bed_length` et `planting_location.length` sont des **entiers** ; `planting.length` est un réel : arrondir au mètre supérieur sur le dernier emplacement.
- `planting_view` est en lecture seule et regroupe par série : ne pas l'utiliser pour `planting_location.length`.
- Les **saisons** n'existent pas dans la base : état de l'interface uniquement, ne rien écrire.
- Une écriture d'affectation est **tout ou rien** : une erreur de place ne doit laisser aucune ligne partielle.
- Supprimer un emplacement supprime ses descendants : toujours afficher l'impact avant de confirmer.
- Un `ON DELETE CASCADE` ne supprime pas les **tâches** liées, seulement la liaison : nettoyer les orphelines avec prudence.
- Cycles dans `parent_id` possibles sur une base corrompue : la lecture ne doit jamais boucler.
- Les noms d'emplacements ne sont pas uniques dans le schéma : l'unicité chez un même parent est une règle **de l'application**.
- NiceGUI : `.refresh()` après chaque écriture ; les dialogues se détruisent sur `hide`.

---

## Mise à jour : la saison n'est plus un filtre

Dans l'onglet « Parcellaire », les barres d'occupation, la liste « Séries à placer » et les alertes couvrent **toute l'année**.
Les flèches `‹` `›` déplacent une **bande grisée** (`parcel_logic.season_shade`, dessinée dans l'en-tête et dans chaque ligne du calendrier).
La mention « m libres » d'une planche reste calculée sur la saison grisée (info-bulle).
