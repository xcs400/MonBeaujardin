# Informations développeur

Document de référence technique : structure de la base de données (schéma 20), migrations,
et formats des fichiers JSON annexes.
Documentation utilisateur : [`docs/index.md`](../docs/index.md).

---

## 1. Base de données (`data/dbgarden.db`, SQLite, schéma version 20)

### 1.1 Vues SQL

| Vue | Statut |
|-----|--------|
| `planting_view` | **Cœur de l'application** — presque toutes les lectures de séries passent par elle (jointures variety/crop/family/unit/seed_company/keyword/task, dates planifiées vs réelles, `planting_rank`, `bed_revenue`) |

C'est la seule vue de la base depuis le schéma 20 (les 11 autres, sans lecteur, ont été supprimées).

### 1.2 Tables

**Plan de culture** (via `planting_view` et SQL direct) :

| Table | Rôle |
|-------|------|
| `planting` | les séries (23 colonnes : dates théoriques, quantités, prix, unité, variété) |
| `planting_location` | série ↔ planche |
| `variety`, `crop`, `family`, `seed_company`, `unit` | référentiels (l'`interval` de family sert à l'alerte de rotation ; `conversion_rate` d'unit aux conversions kg/g/pièce) |
| `harvest` | récoltes |

**Tâches** : `task` (11 colonnes), `planting_task`, `location_task`, `task_type`,
`task_method`, `task_implement`, `task_note` (notes des tâches).

**Parcelles** : `location`, `location_year`, `aisle`, `plan_year` — toutes leurs colonnes sont
utilisées (vues Assolement/Parcellaire).

**Notes et mots-clés** : `note`, `planting_note`, `location_note`, `keyword`, `planting_keyword`.

### 1.3 Migrations (`core/schema.py`)

Le schéma attendu est **20** (`store.EXPECTED_SCHEMA`). Une base d'une version antérieure est
**mise à jour automatiquement** à son activation (`Store._migrate_if_needed`) : sauvegarde
« avant-migration » d'abord, migration en transaction, échec = base en lecture seule.

**19 → 20** : suppression des modules hérités de Qrop jamais portés :

- **Tables supprimées** : dépenses (`expense`, `expense_category`, `expense_file`, `input`,
  `planting_expense`, `location_expense`), semoirs (`seeder` et 3 tables de pignons),
  utilisateurs (`user`, `role` — l'app est mono-utilisateur), affectations et pièces jointes
  (`task_assignment`, `note_file`, `file`), modèles de tâches (`task_template`,
  `template_task`), `finished_reason`.
- **Colonnes supprimées** : `planting` (11 : tray_size, trays_to_start, yield_per_hectare,
  seeds_per_gram, seeds_quantity, seeds_percentage, les 4 seeder_*, finished_reason_id),
  `task` (2 : template_date_type, template_task_id).
- **Vues supprimées** : les 11 vues sans lecteur ; `planting_view` recréée sans
  `surface_revenue` (utilise yield_per_hectare, supprimé).
- Les tables `planting` et `task` sont **reconstruites** (le DDL d'origine contient des
  commentaires qui rendent `DROP COLUMN` invalide) : `PRAGMA legacy_alter_table` pour ne pas
  réécrire les FK des tables enfants pendant le renommage, triggers recréés, colonnes
  manquantes tolérées (bases plus anciennes).
- `tests/data/dbgarden_test_v19.db` : copie figée v19 servant au test de migration
  (`test_v19_base_is_migrated_to_the_current_schema`).

**Compatibilité des sauvegardes** : une ancienne sauvegarde complète contenant une base v19
se restaure sans erreur ; la base restaurée (posée dans `imports/`) est migrée en v20 à son
activation, comme pour toute base ouverte.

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
