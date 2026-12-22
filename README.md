# MonBeaujardin

<p align="center">
  <img src="splash.png" alt="Capture d'écran de MonBeaujardin" width="800">
</p>

Application locale de suivi des récoltes et des paramètres du jardin, construite avec Python et NiceGUI.

Ce logiciel est inspiré de 'Grop' https://qrop.frama.io/ , et d'un moindre mesure Brinjel (son evolution), mais s'adresse plutôt à des jardiniers qu'a des maraichés, donc certain modules sont supprimés.

L'interface UI est votre browser (PC ou mobile).
La base de donnée est sqlite.

L'application s'affiche sous le nom **« 🥕 MonBeauJardin — saisie et suivi »** (version 1.0).

---

# Partie 1 — Installation

## Prérequis

- Python 3.12 ou plus récent
- `venv` disponible dans l'installation Python

ou

- Docker

Les trois modes d'installation sont décrits ci-dessous :

| Mode | Plateforme | Accès |
|---|---|---|
| Scripts | Linux / Windows | <http://localhost:8080> |
| Manuel | Tous (Python seul) | <http://localhost:8080> |
| Docker | Serveur | <http://serveur:9090> |

## Mode 1 — Linux (scripts fournis)

```bash
./scripts/install.sh
./scripts/lancer.sh
```

- `install.sh` crée ou met à jour l'environnement `.venv` et installe les dépendances.
- `lancer.sh` vérifie l'environnement et les bibliothèques nécessaires avant de lancer `main.py`.
- Les scripts peuvent être appelés depuis n'importe quel dossier : ils se placent à la racine du dépôt.

Les options de `main.py` peuvent être transmises à `lancer.sh`, par exemple :

```bash
./scripts/lancer.sh --port 8081
```

L'interface locale est disponible sur <http://localhost:8080>.

## Mode 2 — Windows

Lancez `scripts\lancer_saisie.bat` : il crée l'environnement virtuel et installe les dépendances au
premier lancement, puis lance l'application.

L'interface locale est disponible sur <http://localhost:8080>.

## Mode 3 — Installation manuelle (sans les scripts)

```bash
python -m venv .venv
.venv/bin/python -m pip install -r requirements.txt   # Windows : .venv\Scripts\python
.venv/bin/python main.py
```

`main.py` doit être lancé depuis la racine du dépôt. L'interface locale est disponible sur
<http://localhost:8080>.

## Mode 4 — Docker Compose

Docker Engine et le plugin Docker Compose doivent être installés. L'image est construite depuis le
`Dockerfile` avec Python 3.12 ; les dépendances et le code (`main.py`, `monbeaujardin/` et `data/`)
sont intégrés dans l'image. Les tests, `legacy/`, `docs/` et `scripts/` n'y sont pas copiés
(voir `.dockerignore`). Le script de démarrage est `docker/docker-entrypoint.sh`.

```bash
docker compose up --build -d
```

L'interface est disponible sur <http://localhost:9090>.

Le mot de passe `1234` est faible : remplacez-le avant d'exposer les ports sur un réseau.

### Déploiement Portainer

Pour un déploiement Portainer, créez une Stack depuis le dépôt Git et indiquez
`docker-compose.yml` comme fichier Compose. Portainer ne crée pas de fichier `.env` pendant un
déploiement Git ; le Compose utilise donc `1234` si les variables ne sont pas définies. Définissez
`DBGARDEN_UI_PASSWORD` et `SFTP_USER_PASSWORD` dans les variables d'environnement de la Stack pour
choisir d'autres mots de passe.

### Volumes persistants

- `dbgarden_data` : au premier démarrage, il est initialisé depuis `data/` (`dbgarden.db`,
  correspondances JSON, illustrations) et avec un `config.json` minimal. Il conserve ensuite la
  base active, les bases importées depuis Paramètres sous `/data/imports`, les paramètres
  d'images, les correspondances RNM, les sauvegardes sous `/data/backups`, le cache RNM sous
  `/data/rnm_cache` et les fichiers à importer.
- `sftp_config` : conserve la configuration SSH.

L'application s'exécute depuis `/opt/dbgarden`, pas depuis un volume : les mises à jour GitOps
remplacent donc bien le code. Git est la source du code et chaque redéploiement utilise celui de
la nouvelle image.

- Les fichiers JSON existants de `dbgarden_source` sont récupérés au premier démarrage dans
  `dbgarden_data` s'ils n'y existent pas déjà ; le volume historique est monté en lecture seule
  sous `/legacy-source` pour cette migration et n'est pas exposé en SFTP.
- Les correspondances modifiées ensuite dans l'application restent dans `dbgarden_data` et ne sont
  pas écrasées par les mises à jour Git.
- Les nouvelles dépendances sont installées à la reconstruction de l'image.

### Serveur SFTP

Un serveur SFTP est disponible sur le port `3333`, avec l'utilisateur `admin`. Le dossier `data`
en SFTP donne accès aux données persistantes ; déposez les images dans `data/illustrations_potager`.
Utilisez par exemple :

```bash
sftp -P 3333 admin@localhost
```

### Commandes utiles

```bash
docker compose logs -f app  # suivre les journaux
docker compose down         # arrêter le service sans supprimer les données
```

`docker compose down -v` supprime aussi les volumes déclarés : base, configuration, sauvegardes,
images et fichiers déposés en SFTP seront perdus. Ne supprimez pas les volumes lors de la mise à
jour de la Stack ; après une mise à jour, vérifiez que Portainer a reconstruit l'image depuis le
dépôt Git.

## Installation des dépendances de développement et tests

```bash
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest                       # toute la suite (dossier tests/)
.venv/bin/python -m pytest tests/test_store.py tests/test_ui.py
```

Les tests utilisent une copie jetable de `tests/data/dbgarden_test.db`, une base figée distincte
de `data/dbgarden.db` (voir `tests/data/README.md`). Aucun test n'écrit dans `data/`.

## Structure du dépôt

```
main.py                   point d'entrée NiceGUI (déclare les pages ; lancé par scripts, Docker et tests)
monbeaujardin/            paquet Python de l'application
  paths.py                chemins de référence (PROJECT_ROOT, DATA_DIR)
  core/                   config, auth, appstate, store (accès SQLite), parcel_store, dbgarden_db
  logic/                  logique métier sans interface : plan_logic, parcel_logic, task_logic, plan_sheet,
                          parcel_drag, cumul, marche, rnm, hortaplan, variety_images
  views/                  interface NiceGUI : ui_kit (composants communs) et une page par module views_*.py
  tools/                  utilitaires en ligne de commande (import_calendrier)
data/                     données livrées : dbgarden.db (base initiale), variety_images.json,
                          rnm_mapping.json, calendrier_hortaplan.json, illustrations_potager/
legacy/                   anciennes applications Streamlit (app.py, dbvue.py)
tests/                    tests pytest, conftest.py, rnm_fixtures.py et tests/data/ (base de test figée)
scripts/                  install.sh, lancer.sh, lancer_saisie.bat
docker/                   docker-entrypoint.sh
docs/                     documentation utilisateur par module (sommaire : docs/index.md)
Dockerfile, docker-compose.yml
```

Les pages (`views/`) s'appuient sur `core/` et `logic/`. `logic/` et `core/` ne dépendent ni de
`views/` ni de NiceGUI : la logique métier se teste sans interface (seule exception d'import :
`core/store.py` charge `logic/parcel_logic.py` au moment de l'appel, pas à l'import). Les fichiers
créés à l'exécution (`config.json`, `backups/`, `imports/`, `.rnm_cache/`, `.nicegui/`) sont à la
racine du dépôt et ignorés par Git.

`data/dbgarden.db` est la base initiale incluse dans le dépôt. Sélectionnez votre base depuis
l'application ou définissez son chemin dans les paramètres.

---

# Partie 2 — Notice : prise en main et description des fonctions

> 📖 **Documentation utilisateur complète** : chaque module est détaillé dans
> [`docs/`](docs/index.md) — [Démarrage](docs/01-demarrage.md),
> [Plan de culture](docs/02-plan-de-culture.md), [Calendrier des tâches](docs/03-calendrier-des-taches.md),
> [Assolement](docs/04-assolement.md), [Récoltes](docs/05-recoltes.md), [Analyses](docs/06-analyses.md),
> [Paramètres](docs/07-parametres.md). Cette partie du README en est le résumé.

## Démarrage, mot de passe

- L'application est **mono-utilisateur** : il n'y a pas de nom d'utilisateur, seulement un mot de
  passe.
- Le mot de passe initial est `DBGARDEN_UI_PASSWORD` (`1234` par défaut avec Docker). Dans
  **Paramètres → User**, tu peux le changer ; le nouveau mot de passe est enregistré **haché**
  dans `config.json` (donc conservé dans le volume `dbgarden_data` avec Docker) et remplace celui
  de l'environnement. Les sessions ouvertes avec l'ancien mot de passe doivent se reconnecter.
- La case **« Protéger l'application par un mot de passe »** (même onglet) permet de le désactiver :
  l'application démarre alors directement, sans page de connexion. Pour la réactiver il faut qu'un
  mot de passe existe.
- Au lancement (adresse `/`), l'application s'ouvre sur le **Calendrier des tâches** (onglet « Liste »).

## Menu et navigation

Le menu latéral comporte cinq pages (raccourcis clavier 1–5) plus le bouton **Paramètres**. Certaines
pages ont des sous-onglets, affichés directement dans le menu :

| Page | Sous-onglets |
|---|---|
| **Plan de culture** (raccourci 1) | **Série** (calendrier annuel), **Tableur**, **Achat** (liste des courses) |
| **Calendrier des tâches** (raccourci 2) | **Liste**, **Calendrier** |
| **Assolement** (raccourci 3) | **Parcellaire**, **Assolement** (historique), **Vue** |
| **Récoltes** (raccourci 4) | liste de la saison, ajout (multi-séries) et édition |
| **Analyses** (raccourci 5) | **Cumul**, **Financier**, **Rendement au m²**, **Évolution** |

L'onglet ouvert dans chaque page est mémorisé pour la session.

## Paramètres : vue d'ensemble

La page **Paramètres** est organisée en 8 onglets (le dernier ouvert est mémorisé par session) :

| Onglet | Contenu |
|---|---|
| **Général** | base de données, verrou lecture seule, format des dates (voir ci-dessous) |
| **Familles, espèces, variétés** | référentiels éditables, calendrier de référence, images (sections dédiées plus bas) |
| **Tâches** | types de tâches et méthodes (listes de référence éditables) |
| **Unités** | unités éditables avec taux de conversion (ex. `1 = 0,3 kg`) ; les analyses reconnaissent les unités « g » et « kg » |
| **Plan des parcelles** | voir section dédiée |
| **Prix du marché** | voir section dédiée |
| **Sauvegardes** | voir section dédiée |
| **User** | mot de passe de l'application (voir « Démarrage ») |

## Paramètres → Général : base de données et réglages

L'onglet **Général** gère la base de données et deux réglages :

- **Base à utiliser** : une liste déroulante propose la base par défaut (`data/dbgarden.db`), la base
courante et les fichiers `.db`/`.sqlite`/`.sqlite3` du dossier des imports (`imports/`). Seuls les
fichiers qui ressemblent à une base DBGarden (tables `planting`, `harvest`, `crop`, `family`
présentes) y figurent. Choisir une base la rend active : le chemin est mémorisé dans `config.json`
et des corrections de données sont appliquées à l'ouverture.
- **Importer une base** : téléversez un fichier `.db`, `.sqlite` ou `.sqlite3` (100 Mo max) ; il est
posé dans le dossier des imports sous un nom dédoublonné, puis il suffit de le sélectionner dans
la liste.
- **Copier la sélection dans `data/dbgarden.db`** : recopie la base choisie par-dessus la base par
défaut (écrasement) pour la remettre au centre du dépôt.
- **Version du schéma** : affichée sous la liste (✓ si elle vaut 19, la version attendue). Une base
dont le schéma est différent passe automatiquement en **lecture seule par sécurité**.
- **Verrou lecture seule** : bloque toute écriture dans la base (saisie, modifications, restauration) ;
la lecture reste possible.
- **Format des dates** : « Semaine (S41) » ou « Complète (31-12-2026) » (voir la section « Format
des dates »).

Ces réglages sont enregistrés dans `config.json` à la racine (conservé dans le volume Docker
`dbgarden_data`).

## Format des dates

Partout dans l'interface (formulaires, tableaux, infobulles, exports CSV et Excel), les dates se
saisissent et s'affichent en **`JJ-MM-AAAA`** (par exemple `31-12-2026`). La base de données garde
l'ISO (`2026-12-31`) : la conversion est faite à un seul endroit, `monbeaujardin/logic/dates.py`,
et tous les champs de saisie utilisent le même composant `DateInput` (`monbeaujardin/views/ui_kit.py`).

- Le champ accepte aussi `31/12/2026`, `31.12.2026` et l'ISO ; le calendrier flottant (icône à
  droite) remplit le champ.
- Dans le formulaire de série, la date de plantation accepte aussi une semaine : `S41` donne le
  lundi de la semaine 41.
- **Paramètres → Format des dates** : « Semaine (S41) » affiche les dates des listes et des
  calendriers sous forme de numéro de semaine, « Complète (31-12-2026) » affiche la date entière.
  Les champs de saisie restent toujours en `JJ-MM-AAAA`.

## Plan de culture

La page **Plan de culture** présente les séries sur un calendrier annuel (sous-onglet **Série**),
avec leurs périodes de pépinière, de croissance et de récolte. Elle permet de créer, modifier,
dupliquer ou supprimer une série et d'ajouter des notes. Le sous-onglet **Tableur** affiche les
séries filtrées en tableau triable, exportable et éditable au clic ; le sous-onglet **Achat**
est décrit plus bas.

**Préremplissage d'une nouvelle série** : l'unité, le prix et le rendement reprennent la dernière
série connue de la même variété (la plus récente ayant prix **et** rendement, sinon prix ou
rendement), à défaut de la même espèce. Une valeur manquante n'est complétée que par une série de
**la même unité** (un rendement en kg/m ne se recopie jamais sur une série en g). Une phrase sous
le prix indique l'origine. Un champ modifié à la main n'est plus écrasé quand on change de
variété ; à la modification d'une série existante, rien n'est prérempli.

Le **calendrier et l'implantation** sont préremplis de la même façon : type (semis direct, plant
élevé, plant acheté), serre, jours en pépinière, jours jusqu'à récolte, fenêtre de récolte, rangs,
espacements, perte et graines par trou. On part de la série la plus récente ayant jours, fenêtre
et espacement renseignés. Si tu choisis toi-même le type ou la serre, seules les séries du même
type (ou mode) sont consultées : un semis direct ne prête jamais ses durées à un plant. Les durées
manquantes ne sont complétées que par une série de même type et de même mode.

## Paramètres : familles, espèces, variétés

- **Filtre** : la case en haut de l'onglet « Familles, espèces, variétés » ne garde que les
  familles, espèces et variétés utilisées par au moins une série (toutes années confondues). Le
  choix est mémorisé.
- **Calendrier de référence** : quand une espèce est sélectionnée, une carte affiche et permet de
  modifier ses lignes de `data/calendrier_hortaplan.json` (étape, fenêtre de l'étape, fenêtre de
  récolte, « récolte tardive possible », variante). Les dates sont des jour-mois `JJ-MM` sans
  année ; « année suivante » reporte une date sur l'année d'après. Sous chaque fenêtre, la
  **durée en jours** (bornes comprises) et les **semaines** de début et de fin sont recalculées en
  direct (`du 01-03 (S9) au 31-03 (S14) · 31 jours` ; les numéros de semaine sont ceux de l'année
  en cours). Un **petit graphique** par ligne montre les périodes en barres grises sur 12 colonnes
  (une par mois) ; une fenêtre qui passe le 31 décembre est dessinée en deux morceaux. Rien n'est
  écrit avant « Enregistrer » ; tout est validé d'abord, et le fichier garde la même mise en forme
  (pas de diff parasite). « Ajouter une ligne » permet aussi de créer le calendrier d'une espèce
  qui n'en a pas. Les modifications alimentent l'aide « calendrier de référence » (icône ? du
  formulaire de série), qui affiche aussi les durées, les semaines et le graphique.
- **Utiliser une ligne pour une série** : dans cette aide, le bouton **Utiliser** applique la ligne
  choisie à la série en cours de saisie (rien n'est enregistré avant « Enregistrer »). La
  **date de plantation** devient le début de la fenêtre de l'étape (la prochaine occurrence ;
  l'année de la série quand on la modifie) ; le **type** suit l'étape (semis en pleine terre →
  semis direct, semis sous abri → mes plants avec la plantation décalée des jours de pépinière,
  mise en place des plants → mes plants si la série était en semis direct, plantation →
  inchangé) ; le **délai jusqu'à récolte** et la **fenêtre de récolte** sont calculés pour que le
  début et la fin de récolte de la série tombent exactement sur la fenêtre de la ligne. Une
  récolte qui tombe avant la plantation dans l'année (ail planté en octobre, récolté en juin) est
  placée l'année suivante. Un message résume ce qui a été appliqué.
- **Graphique du formulaire de série** : sous les dates calculées, le même calendrier de 12
  colonnes de mois montre en barres grises la pépinière (mes plants), la culture (plantation →
  début de récolte) et la récolte de la série.
- **Séries existantes** : sous le calendrier, en consultation, les dates réelles (semis,
  repiquage, plantation, début et fin de récolte, en `JJ-MM-AAAA`) des séries de cette espèce,
  pour les comparer à la théorie.

Le calendrier de référence n'est pas dans la base DBGarden : il suit le fichier JSON. Sous
Docker, il est copié dans le volume (`/data/calendrier_hortaplan.json`, variable
`DBGARDEN_HORTAPLAN`) au premier démarrage et n'est plus écrasé ensuite, ce qui garde vos
modifications d'une mise à jour à l'autre.

## Assolement (page parcellaire)

L'entrée **Assolement** du menu présente trois onglets :

- **Parcellaire** : l'arbre des emplacements, les séries de chaque saison, les séries restant à
  placer, ainsi que l'historique et les alertes de capacité et de rotation. Une série peut être
  répartie sur un groupe de planches ou sur les emplacements suivants. Le mode édition permet
  d'ajouter, modifier, déplacer, dupliquer et supprimer des emplacements.
- **Assolement** : l'historique des cultures par planche et par année (rotations).
- **Vue** : une vue visuelle des planches avec les séries en place.

Le schéma SQLite DBGarden n'est pas modifié.

## Paramètres : plan des parcelles

L'onglet **Plan des parcelles** dessine, année par année, les parcelles, leurs sous-parcelles
(planches) et leurs allées, puis une **vue d'ensemble** qui les place les unes par rapport aux
autres. Le plan d'une année reprend celui de la précédente tant qu'il n'est pas modifié ; modifier
un plan fige les années passées pour que les séries déjà faites ne changent pas.

- **Dupliquer vers une autre année** : le bouton de chaque parcelle copie la parcelle, ses
  sous-parcelles et leurs allées (dimensions, positions, orientation, place dans la vue
  d'ensemble) du plan affiché vers l'année choisie. **Si la parcelle existe déjà cette année-là,
  elle est remplacée.** La fenêtre montre d'abord ce qui va se passer : ce qui est ajouté ou
  remplacé, et un avertissement si des sous-parcelles du plan de destination n'existent pas dans
  la source (elles en sont retirées, et les séries de cette période qui y étaient placées
  redeviennent « à placer »). Les autres parcelles de l'année de destination ne sont pas touchées ;
  une année sans plan propre en reçoit un. Les emplacements gardent leur identité d'une année à
  l'autre (nom, historique des séries) : seule leur géométrie est copiée. Désactivé en lecture
  seule. Voir `monbeaujardin/core/parcel_store.py` (`duplicate_plot`).
- **Vue d'ensemble** : elle montre les planches et les allées de chaque parcelle dès l'ouverture
  (avant, les planches n'apparaissaient qu'après avoir modifié un terrain).

## Récoltes

La page **Récoltes** (raccourci 4) gère la saisie : liste des récoltes de la saison, ajout
(multi-séries) et modification.

## Analyses : cumul des récoltes

La page **Analyses** (raccourci 5) regroupe quatre sous-onglets : **Cumul**, **Financier**,
**Rendement au m²** et **Évolution**.
Le cumul reprend l'analyse de l'ancienne appli Streamlit (`legacy/app.py`) : totaux par famille
botanique ou par culture avec sous-totaux, **chiffre d'affaires**, **rendement au m²** et
**évolution** par mois ou par semaine. Les filtres (période, familles, cultures) et les options de
calcul (prix par kg ou par unité de la plantation, allées dans la surface) sont dans la page ;
les totaux sont à droite, avec l'export Excel et CSV. Les unités différentes (kg, botte,
pièce…) ne sont jamais additionnées. Le calcul est dans `monbeaujardin/logic/cumul.py` (testable
sans interface) et s'appuie sur `monbeaujardin/core/dbgarden_db.py` ; la base est lue en lecture
seule.

## Plan de culture → Achat : la liste des courses

Le sous-onglet **Achat** de la page **Plan de culture** (raccourci 1) liste ce qu'il faut acheter
pour une année, en trois tableaux regroupés par culture, variété et fournisseur :

- **Plants à acheter** : séries « Plant acheté » (nombre de plants, à avoir à la plantation) ;
- **Graines — semis direct** : séries « Semis direct » (plants × graines par trou, à semer sur la
  planche) ;
- **Graines — semis en pépinière** : séries « Mes plants » (graines à semer en pépinière, perte
  comprise, avec le nombre de plants à produire).

Chaque ligne donne la quantité totale, le nombre de séries, la date la plus proche et le détail
« date : quantité » de chaque série. L'année proposée est celle du prochain achat ; la case
« Seulement à partir d'aujourd'hui » masque ce qui est déjà passé. Les quantités sont celles du
plan de culture, toujours arrondies au supérieur (on n'achète pas 0,6 graine). La logique est dans
`monbeaujardin/logic/achat.py`.

## Prix du marché bio (Paramètres)

L'onglet **Paramètres → Prix du marché** compare les prix de vente saisis dans DBGarden (champ
« prix moyen » des plantations) aux cotations **bio** du RNM FranceAgriMer
(<https://rnm.franceagrimer.fr>). On associe chaque culture à son produit RNM (code `M3027` ou
nom), puis « Récupérer les prix en direct » lit les pages, une par culture, avec une barre de
progression. Résultat : prix de référence (médiane des variantes bio vendues au kg, au stade
choisi : expédition, grossistes…), écart en € et en %, et une suggestion selon l'écart toléré. Le
détail par légume permet d'exclure des variantes, d'afficher le conventionnel et de charger
l'historique sur 12 mois.

- Les pages lues sont gardées 6 h dans `.rnm_cache` à la racine (ignoré par Git) ; à l'ouverture
  de la page, les prix encore frais s'affichent sans accès au site.
- La correspondance est enregistrée dans `data/rnm_mapping.json` (variable `DBGARDEN_RNM_MAP` pour
  la déplacer). Elle ne perd plus les cultures qui n'ont plus de prix.
- Le site n'a pas d'API : si son HTML change, `monbeaujardin/logic/rnm.py` (`parse_prices`) est le
  seul endroit à adapter.
- Les prix exprimés en pièce ou en botte ne sont pas comparés (seulement les prix au kg).

**Modifier un prix** : clique sur une ligne du tableau de comparaison. Le dialogue montre le prix
actuel et celui du marché ; « Appliquer le prix du marché » le recopie dans le champ, qu'on peut
aussi saisir librement. On choisit d'appliquer le prix à **toutes les séries** de la variété ou à
celles d'**une année** (année de la date de plantation). Le prix est enregistré dans le champ
« Prix moyen » de chaque série (il n'existe pas de prix par variété dans la base), reconverti dans
l'unité de la série : avec l'option « par unité de la plantation », un prix en g vaut le prix au
kg ÷ 1000. Seules les séries vendues au kg ou au g sont concernées. Une sauvegarde de la base est
faite avant la première écriture.

## Paramètres → Sauvegardes

L'onglet **Sauvegardes** propose deux niveaux de sauvegarde : la **base seule** (automatique) et la
**sauvegarde complète** (base + fichiers, manuelle).

### Sauvegardes de la base seule

- Une copie de la base (copie cohérente via l'API SQLite, base lisible même pendant une écriture)
est faite **automatiquement avant la première écriture de chaque session** — donc sans rien
faire, chaque session de travail commence par une sauvegarde. Le bouton **« Sauvegarder
maintenant »** en crée une à la demande.
- Les fichiers sont posés dans le dossier `backups/` (variable `DBGARDEN_BACKUP_DIR`) sous la forme
`<base>-AAAAMMJJ-HHMMSS-<marque>.db` (marque `avant-ecriture` ou `manuelle`). **Les 15 plus
récentes sont conservées** pour chaque base ; les anciennes sont supprimées.
- La liste (date, nom, taille) offre un bouton de téléchargement pour chaque sauvegarde.

### Sauvegarde complète

**« Créer et télécharger la sauvegarde »** crée un seul zip qui contient la base de données
**et** tout ce qui vit en dehors d'elle :

| Contenu | Fichiers |
|---|---|
| Base de données (case « Inclure la base de données ») | copie cohérente de la base |
| Calendrier de référence | `calendrier_hortaplan.json` |
| Correspondances | `variety_images.json` (images des variétés), `rnm_mapping.json` (prix du marché) |
| Illustrations des variétés | le dossier `illustrations_potager/` |
| Réglages d'affichage | format des dates, fournisseur |

Le mot de passe, le secret de session et le chemin de la base ne sont **jamais** inclus : ils sont
propres à chaque installation. Le zip est téléchargé et aussi gardé dans le dossier des
sauvegardes sous la forme `sauvegarde-complete-AAAAMMJJ-HHMMSS.zip` (**les 5 plus récentes**,
ainsi que les 5 dernières sauvegardes de sécurité, sont conservées) ; la liste de l'écran donne la
date, le nom, la taille et un bouton de téléchargement et de restauration pour chacune.

### Restaurer

On restaure depuis la liste (icône de restauration) ou en téléversant un zip quelconque
(**Choisir la sauvegarde (.zip)**). L'application le vérifie d'abord, puis demande **quelles
catégories** restaurer : on peut ne recharger que le calendrier et les illustrations sans toucher
à la base. Un résumé liste ce qui a été restauré et les fichiers éventuellement ignorés.

- **Vérification** (rien n'est écrit avant qu'elle passe) : le zip doit être lisible et contenir un
  `manifest.json` signé MonBeaujardin (une sauvegarde d'une version plus récente est refusée) ;
  chaque fichier est contrôlé par sa **taille et son empreinte SHA-256**, seuls les noms attendus
  sont acceptés (aucun chemin ne peut sortir de son dossier), les JSON doivent être lisibles et
  cohérents, les images reconnues, et le tout est limité à 5 000 fichiers / 600 Mo décompressé.
  Tout zip altéré, incomplet ou fabriqué est refusé avec le motif en clair.
- **Avant toute restauration**, l'état actuel est sauvegardé dans `avant-restauration-….zip` :
  une restauration se défait. Si cette sauvegarde de sécurité échoue, rien n'est restauré.
- Calendrier et correspondances : les fichiers sont remplacés (écriture atomique ; le calendrier
  est rechargé immédiatement). Illustrations : ajoutées ou remplacées, **jamais supprimées**.
  Réglages : appliqués (seuls les réglages connus et plausibles sont repris).
- Base de données (décochée par défaut, sauf s'il n'y en a aucune) : la copie restaurée est posée
  dans le dossier des imports sous un nom du type `<base>-restauree-AAAAMMJJ-HHMMSS.db`, vérifiée
  comme base DBGarden, puis devient la base active ; la base précédente reste intacte sur le
  disque. Le verrou lecture seule désactive la restauration.
- Les zip téléversés puis abandonnés (fenêtre fermée, navigateur quitté) sont supprimés
  automatiquement au bout d'une heure.

La logique est dans `monbeaujardin/core/archive.py` (création, vérification, restauration) et
`monbeaujardin/core/store.py` (sauvegardes de la base seule) ; sous Docker, les zip vont dans
`DBGARDEN_BACKUP_DIR` (le volume `/data`).

## Paramètres et chargement des images

Dans **Paramètres → Familles, espèces, variétés**, les images des variétés sont proposées à partir
des noms de fichiers du dossier `data/illustrations_potager`. Les propositions affichées et les
choix manuels sont stockés dans `data/variety_images.json`, avec `source: "automatique"` ou
`source: "User"` (sans changement de base de données). L'écran permet aussi d'importer une image
ou de la télécharger depuis une URL HTTPS publique. Avec Docker Compose, le fichier de
correspondance et les illustrations sont conservés dans le volume persistant `/data`.
