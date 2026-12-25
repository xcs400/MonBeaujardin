# Informations développeur

Document de référence technique : structure de la base de données, champs réellement
utilisés par l'application, candidates à la suppression, et formats des fichiers JSON annexes.
Documentation utilisateur : [`docs/index.md`](../docs/index.md).

---

## 1. Base de données (`data/dbgarden.db`, SQLite, schéma version 19)

### 1.1 Vues SQL

| Vue | Statut |
|-----|--------|
| `planting_view` | **Cœur de l'application** — presque toutes les lectures de séries passent par elle (jointures variety/crop/family/unit/seed_company/keyword/task, dates planifiées vs réelles, `planting_rank`) |
| `variety_view`, `harvest_view`, `seed_list_view`, `transplant_list_view` | Définies dans la base mais **jamais interrogées par le code** — le code écrit ses propres jointures. Candidates à la suppression. |

### 1.2 Tables réellement utilisées

**Plan de culture** (via `planting_view` et SQL direct) :

| Table | Colonnes exploitées |
|-------|--------------------|
| `planting` | `planting_id`, `code`, `planting_type`, `in_greenhouse`, `dtt`, `dtm`, `harvest_window`, `length`, `rows`, `surface`, `spacing_rows`, `spacing_plants`, `plants_needed`, `estimated_gh_loss`, `plants_to_start`, `seeds_per_hole`, `seeds_number`, `variety_id`, `unit_id`, `yield_per_bed_meter`, `average_price`, `finished`, `perennial_end` |
| `planting_location` | les 4 colonnes (série ↔ planche) |
| `variety` | les 5 colonnes |
| `crop` | `crop_id`, `crop`, `color`, `family_id` |
| `family` | les 4 colonnes (`interval` sert à l'alerte de rotation) |
| `seed_company` | les 3 colonnes |
| `unit` | les 4 colonnes (`conversion_rate` : conversions kg/g/pièce) |
| `harvest` | les 5 colonnes |

**Tâches** :

| Table | Colonnes exploitées |
|-------|--------------------|
| `task` | toutes **sauf** `template_date_type`, `template_task_id` |
| `planting_task` | les 2 colonnes |
| `location_task` | les 2 colonnes |
| `task_type`, `task_method`, `task_implement` | toutes leurs colonnes (référentiels éditables) |
| `template_task` | **seulement `task_type_id`** (comptage lors de la fusion de deux types de tâches). Les 14 lignes présentes ne génèrent aucune tâche : `duration`, `description`, `link_days`, etc. ne sont jamais lues. |

**Parcelles** : `location`, `location_year`, `aisle`, `plan_year` — toutes leurs colonnes sont utilisées (vues Assolement/Parcellaire).

**Notes et mots-clés** : `note`, `planting_note`, `location_note`, `keyword`, `planting_keyword` — utilisées (notes de séries et de planches, filtres par mot-clé).

### 1.3 Tables **non utilisées** — candidates à la suppression

Aucune ligne, aucune requête dans le code — modules hérités de Qrop jamais portés :

| Groupe | Tables |
|--------|--------|
| Dépenses | `expense`, `expense_category`, `expense_file`, `input`, `planting_expense`, `location_expense` |
| Semoirs | `seeder`, `seeder_front_gear`, `seeder_rear_gear`, `seeder_plate` |
| Utilisateurs | `user`, `role` (l'app est mono-utilisateur : mot de passe dans `config.json`) |
| Affectations / pièces jointes | `task_assignment`, `task_note`, `note_file`, `file` |
| Divers | `task_template` (modèles, 0 ligne), `finished_reason` (0 ligne) |

### 1.4 Colonnes **non utilisées** dans des tables vivantes

| Table | Colonnes jamais lues |
|-------|----------------------|
| `planting` | `tray_size`, `trays_to_start`, `yield_per_hectare`, `seeds_per_gram`, `seeds_quantity`, `seeds_percentage`, `seeder_id`, `seeder_front_gear_id`, `seeder_rear_gear_id`, `seeder_plate_id`, `finished_reason_id` |
| `task` | `template_date_type`, `template_task_id` |
| `template_task` | tout sauf `task_type_id` |
| `user`/`role` | tout (tables mortes) |

Corollaire : dans `planting_view`, les expressions calculées `bed_revenue` (utilise `yield_per_bed_meter`, **utilisé**) et `surface_revenue` (utilise `yield_per_hectare`, **jamais lu après calcul**) — seule `bed_revenue` sert.

### 1.5 Si on supprime : précautions

1. **Version de schéma** : le store vérifie `PRAGMA user_version == 19` ; toute suppression impose une migration (bump de version + `ALTER TABLE … DROP COLUMN` / `DROP TABLE` sur les bases existantes, sinon lecture seule).
2. **Archive** : la sauvegarde complète restaure une base **telle quelle** ; une base d'une version de schéma plus ancienne/plus récente est refusée ou protégée — prévoir le migrant dans les deux sens.
3. **Fusion des référentiels** (`store.py`) : écrit des `SELECT COUNT(*) FROM …` sur plusieurs tables ci-dessus — nettoyer en même temps.
4. Recommandation : supprimer d'abord les tables mortes (§1.3) — zéro impact — puis les colonnes (§1.4) dans un second temps.

---

## 2. Fichiers JSON annexes (`data/`)

### 2.1 `plants_de_reference.json` — calendrier de référence

Lu par `logic/plants_reference.py` (`semis_data()`, `germination_data()`, `lines_for()`…), éditable
depuis **Paramètres → Familles, espèces, variétés → Calendrier de référence**. Réécrit par
`save_crop()` (format : JSON indenté, **sans newline final**, ordre des clés préservé).

```
{
  "source": "…", "localisation": {"nom", "departement", "altitude_m"}, "notes": [ … ],
  "codes": {"etape": {"0": "semis_sous_abri", "1": "semis_en_pleine_terre",
                      "2": "mise_en_place_des_plants", "3": "plantation"}, …},
  "parametres_source": {"l": [int], "f": [int]},
  "cultures": {
    "<Culture>": [
      {"id": 1, "etape": "semis_sous_abri", "etape_code": 0,
       "fenetre_etape": {"debut": {"jour_mois": "26-02", "decalage_annee": 0},
                          "fin":  {"jour_mois": "30-04", "decalage_annee": 0}},
       "fenetre_recolte": {"debut": null, "fin": null},
       "indicateur_final": 0, "indicateur_final_libelle": "…"}
    ]
  },
  "source_semis":  {"source", "unites", "avertissement"},
  "semis": {
    "<Culture>": {"correspondance": "directe|approchee", "donnees": [
      {"nom_catalogue", "variante"?, "pmg_g"?,        // PMG en g, texte "min-max" tolérant
       "semis_direct_g_m2": {"min", "max"}?, "pepiniere_g_m2"?, "semis_precision_graines_m2"?,
       "plants_m2"?, "plants_par_g"?, "distances_cm"?, "remarques"?}
    ]}
  },
  "source_germination": {"source", "url", "unites", "avertissement", "cultures_sans_donnees": [ … ]},
  "germination": {
    "<Culture>": {"correspondance", "donnees": [
      {"nom_source", "germination_minimale_pct", "temperature_germination_c":
        {"minimum", "optimum", "maximum"}, "jours_germination": {"min", "max"},
       "longevite_graines_annees", "graines_par_g": {"min", "max"}, "graines_par_once": {"min", "max"}}
    ], "notes": [ … ]}
  }
}
```

- Clé de culture = **nom exact de l'espèce dans la base** (correspondance par `normalize()` :
  minuscules sans accents).
- `pmg_g` alimente l'onglet Achat (`achat.parse_pmg`) : `"40"` → (40, 40) ; `"1,5-1,8"` → (1,5 ; 1,8).

### 2.2 `variety_images.json` — images des variétés

```
{"mappings": [
  {"espece": "Ail", "variete": "Ail blanc", "image": "ail.png", "source": "User|automatique"}
]}
```

Fichier image dans `data/illustrations_potager/`. Sert à la colonne image des séries et à
l'aide à la saisie.

### 2.3 `rnm_mapping.json` — correspondance espèce → produits RNM

```
{"<Culture>": "<produit RNM>", …}     // ex. "Betterave": "betterave-rouge"
```

Codes multiples séparés par des virgules (`"M3027, carotte"`). Enregistré par
**Paramètres → Prix du marché → Enregistrer la correspondance** ; les correspondances des
cultures absentes de l'écran sont conservées lors d'un enregistrement.

### 2.4 `rnm_produits_reference.json` — catalogue RNM fruits et légumes

```
{"source": "https://rnm.franceagrimer.fr/prix?FRUITS-ET-LEGUMES",
 "note": "…", "produits": ["ABRICOT", "AIL", … ]}    // 161 codes de pages
```

Alimente les choix des listes de correspondance (`marche.full_catalog()` : produits déjà
lus + ce catalogue). Régénérable depuis la page RNM citée en source.

### 2.5 `rnm_derniere_recherche.json` — cache des cotations lues

```
{"version": …, "products": {
  "ail": {"code", "url", "name", "when": "ISO datetime",
          "rows": [{"libelle", "marche", "stade", "date", "unite", "taxe",
                    "prix_moyen", "variation", "mini", "maxi", "qte", "bio"}]}
}}
```

Écrit après chaque « Actualiser les prix du marché » ; relu à l'ouverture de l'onglet pour
éviter de solliciter le site. Une actualisation ratée conserve le relevé précédent.

### 2.6 `config.json` (racine) — réglages d'installation

```
{"db_path", "date_display": "week|full", "show_supplier", "read_only",
 "secret", "password_enabled", "password_hash"}
```

Jamais dans les sauvegardes complètes (propre à chaque installation). Volume Docker :
`dbgarden_data`.

### 2.7 Ignorés par Git

`config.json`, `rnm_derniere_recherche.json`, les bases et sauvegardes sont ignorés
(`.gitignore`) : ce sont des données d'exécution, pas des données livrées.

---

## 3. Où modifier quoi

| Sujet | Fichier(s) |
|-------|------------|
| Schéma, requêtes, référentiels | `monbeaujardin/core/store.py`, `core/dbgarden_db.py` |
| Parcelles (vues Assolement) | `core/parcel_store.py` |
| Calendrier de référence, PMG | `logic/plants_reference.py`, `logic/achat.py` |
| Prix du marché RNM | `logic/rnm.py` (parsing), `logic/marche.py` (correspondance, cache) |
| Pages NiceGUI | `monbeaujardin/views/views_*.py`, `views/ui_kit.py` |
| Tests | `tests/` (base de test figée : `tests/data/`) |
