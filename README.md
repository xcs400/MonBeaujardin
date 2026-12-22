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

# Fonctionnalités (en bref)

| Module | En bref | Documentation |
|---|---|---|
| **Démarrage** | mono-utilisateur (mot de passe sans nom d'utilisateur), menu à raccourcis 1–5, dates en `JJ-MM-AAAA` partout | [01-demarrage](docs/01-demarrage.md) |
| **Plan de culture** (1) | calendrier annuel des séries (pépinière, croissance, récolte), préremplissage, tableur, liste des courses (Achat), aide « calendrier de référence » | [02-plan-de-culture](docs/02-plan-de-culture.md) |
| **Calendrier des tâches** (2) | liste hebdomadaire (statuts, filtres, regroupement par type) et vue Calendrier (semaine/mois/année, glisser-déposer, raccourcis clavier) | [03-calendrier-des-taches](docs/03-calendrier-des-taches.md) |
| **Assolement** (3) | emplacements et planches, répartition des séries, alertes de rotation, historique, vue visuelle, plan des parcelles | [04-assolement](docs/04-assolement.md) |
| **Récoltes** (4) | saisie de la saison : liste, ajout multi-séries, modification | [05-recoltes](docs/05-recoltes.md) |
| **Analyses** (5) | cumul par famille/culture, chiffre d'affaires, rendement au m², évolution, exports Excel/CSV | [06-analyses](docs/06-analyses.md) |
| **Paramètres** | base de données, familles/espèces/variétés, calendrier de référence, tâches, unités, prix du marché bio (RNM), images des variétés, sauvegardes, mot de passe | [07-parametres](docs/07-parametres.md) |

📖 **Documentation utilisateur complète, par module : [`docs/index.md`](docs/index.md)**

---

# Sauvegarde et restauration

L'onglet **Sauvegardes** propose deux niveaux de sauvegarde : la **base seule** (automatique) et la
**sauvegarde complète** (base + fichiers, manuelle).

## Sauvegardes de la base seule

- Une copie de la base (copie cohérente via l'API SQLite, base lisible même pendant une écriture)
est faite **automatiquement avant la première écriture de chaque session** — donc sans rien
faire, chaque session de travail commence par une sauvegarde. Le bouton **« Sauvegarder
maintenant »** en crée une à la demande.
- Les fichiers sont posés dans le dossier `backups/` (variable `DBGARDEN_BACKUP_DIR`) sous la forme
`<base>-AAAAMMJJ-HHMMSS-<marque>.db` (marque `avant-ecriture` ou `manuelle`). **Les 15 plus
récentes sont conservées** pour chaque base ; les anciennes sont supprimées.
- La liste (date, nom, taille) offre un bouton de téléchargement pour chaque sauvegarde.

## Sauvegarde complète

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

## Restaurer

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


> Détails complets dans la documentation : [Paramètres → Sauvegardes](docs/07-parametres.md).
