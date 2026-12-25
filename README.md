# MonBeaujardin

<p align="center">
  <img src="splash.png" alt="Capture d'écran de MonBeaujardin" width="800">
</p>

# Fonctionnalités

| Module | En bref | Documentation |
|---|---|---|
| **Démarrage** | démarrage rapide, protection par mot de passe, menu à raccourcis clavier | [01-demarrage](docs/01-demarrage.md) |
| **Plan de culture** (1) | calendrier annuel des séries (pépinière, croissance, récolte), préremplissage, tableur, liste des courses (Achat), aide « calendrier de référence » | [02-plan-de-culture](docs/02-plan-de-culture.md) |
| **Calendrier des tâches** (2) | liste hebdomadaire (statuts, filtres, regroupement par type) et vue Calendrier (semaine/mois/année, glisser-déposer, raccourcis clavier) | [03-calendrier-des-taches](docs/03-calendrier-des-taches.md) |
| **Assolement** (3) | emplacements et planches, répartition des séries, alertes de rotation, historique, vue visuelle, plan des parcelles | [04-assolement](docs/04-assolement.md) |
| **Récoltes** (4) | saisie de la saison : liste, ajout multi-séries, modification | [05-recoltes](docs/05-recoltes.md) |
| **Analyses** (5) | cumul par famille/culture, chiffre d'affaires, rendement au m², évolution, exports Excel/CSV | [06-analyses](docs/06-analyses.md) |
| **Paramètres** | base de données, familles/espèces/variétés, calendrier de référence, tâches, unités, prix du marché bio (RNM), images des variétés, sauvegardes, mot de passe | [07-parametres](docs/07-parametres.md) |

Documentation utilisateur, par module : [`docs/index.md`](docs/index.md)

---

Application locale de suivi des récoltes et des paramètres du jardin, construite avec Python et NiceGUI.

Ce logiciel est inspiré de Qrop (<https://qrop.frama.io/>) et, dans une moindre mesure, de Brinjel (son évolution). Il s'adresse plutôt à des jardiniers qu'à des maraîchers : certains modules ont donc été supprimés.

L'interface est un navigateur web (PC ou mobile).
La base de données est un fichier SQLite.

L'application s'affiche sous le nom **« 🥕 MonBeauJardin — saisie et suivi »** (version 1.0).

---

# Installation

## Prérequis

- Python 3.12 ou plus récent
- `venv` disponible dans l'installation Python

ou

- Docker

Modes d'installation :

| Mode | Plateforme | Accès |
|---|---|---|
| Scripts | Linux / Windows | <http://localhost:8080> |
| Manuel | Tous (Python seul) | <http://localhost:8080> |
| Docker | Serveur | <http://serveur:9090> |

## Linux (scripts fournis)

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

## Windows

Lancer `scripts\lancer_saisie.bat` : il crée l'environnement virtuel et installe les dépendances au
premier lancement, puis démarre l'application.

L'interface locale est disponible sur <http://localhost:8080>.

## Installation manuelle (sans les scripts)

```bash
python -m venv .venv
.venv/bin/python -m pip install -r requirements.txt   # Windows : .venv\Scripts\python
.venv/bin/python main.py
```

`main.py` doit être lancé depuis la racine du dépôt. L'interface locale est disponible sur
<http://localhost:8080>.

## Docker Compose

Docker Engine et le plugin Docker Compose sont nécessaires. Le code et les dépendances sont
intégrés à l'image (Python 3.12).

```bash
docker compose up --build -d
```

L'interface est disponible sur <http://localhost:9090>.

Le mot de passe par défaut (`1234`) est faible : il doit être remplacé avant d'exposer les ports sur un réseau.

### Déploiement Portainer

Sous Portainer, la Stack se crée depuis le dépôt Git, avec `docker-compose.yml` comme fichier Compose.
Portainer ne crée pas de fichier `.env` lors d'un déploiement Git : le Compose utilise donc `1234` tant
que les variables ne sont pas définies. Les mots de passe se choisissent dans les variables
d'environnement de la Stack (`DBGARDEN_UI_PASSWORD`, `SFTP_USER_PASSWORD`). `PI_WEB_PASSWORD` est
obligatoire (service `pi`, voir plus bas) : sans elle, Compose refuse de démarrer la Stack.

### Volumes persistants

- `dbgarden_data` : toutes les données persistantes (base active, bases importées, calendrier de
  référence, correspondances, illustrations, sauvegardes). Il est initialisé au premier démarrage à
  partir des données du dépôt, puis conservé tel quel.
- `sftp_config` : la configuration SSH.
- `pi_agent_data`, `pi_cwd`, `pi_workspace` : l'agent Pi (réglages et clés API, dossiers de session, dépôts de travail).

Le code s'exécute depuis l'image et non depuis un volume : une mise à jour (Stack Portainer,
`docker compose up --build`) remplace le code sans écraser les données. La base, le calendrier et les
correspondances modifiés ainsi que les sauvegardes restent en place.

### Serveur SFTP

Un serveur SFTP est disponible sur le port `3333`, avec l'utilisateur `admin`. Le dossier `data`
en SFTP donne accès aux données persistantes ; les images se déposent dans `data/illustrations_potager`.
Exemple de connexion :

```bash
sftp -P 3333 admin@localhost
```

### Agent Pi (interface web)

Le service `pi` fait tourner l'agent de code [Pi](https://pi.dev) avec son interface web
([Pi Web](https://github.com/agegr/pi-web)), sur <http://serveur:1234>. Elle s'utilise uniquement depuis le navigateur (pas de SSH). L'image (`docker/pi/Dockerfile`) ajoute à l'image officielle Chromium (navigation headless),
curl et ripgrep ; git est déjà présent et l'agent a accès à internet.

- **Connexion** : utilisateur `pi`, mot de passe = variable `PI_WEB_PASSWORD` de la Stack (obligatoire, pas
  de valeur par défaut : l'agent exécute des commandes et lit ses clés API).
- **Modèles et clés API** : *Settings → Models* dans l'interface (fournisseur, OAuth ou clé API).
- **Navigateur** : *Settings* → plugins, installer `npm:pi-puppeteer`. Chromium est `/usr/bin/chromium`,
  déjà lancé sans sandbox et avec `/dev/shm` agrandi (`shm_size`). Sans plugin, l'agent peut aussi lancer
  `chromium --headless --dump-dom <url>` ou `--screenshot` depuis son shell.
- **Git** : dans le terminal web, `git config --global user.name "..."`, `git config --global user.email "..."`,
  puis `git clone https://github.com/xcs400/MonBeaujardin.git /workspace/MonBeaujardin`. La première
  authentification HTTPS (identifiant + jeton d'accès personnel) est mémorisée. La config git et les
  identifiants sont stockés dans le volume `pi_agent_data`, donc conservés d'une mise à jour à l'autre.
  Variables facultatives : `GIT_USER_NAME`, `GIT_USER_EMAIL`.
- **Variables facultatives** : `PI_WEB_PORT` (défaut `1234`), `PI_WEB_ALLOWED_HOSTS` (nom d'hôte exact si
  l'interface est servie sous un nom de domaine ou derrière un proxy), `PI_WEB_VERSION` (version de Pi Web,
  `latest` par défaut ; l'image de base est re-téléchargée à chaque déploiement).

Sécurité : cet agent peut exécuter des commandes, modifier des fichiers et lit les clés API enregistrées.
L'authentification est un simple mot de passe sur HTTP, sans chiffrement : le service ne doit pas être
exposé sur internet. Passer par un VPN ou un proxy HTTPS, ou limiter le port au réseau local. Le service n'a accès à aucun volume
de l'application (`dbgarden_data` n'y est pas monté).

### Commandes utiles

```bash
docker compose logs -f app  # suivre les journaux (de même : sftp, pi)
docker compose down         # arrêter le service sans supprimer les données
```

`docker compose down -v` supprime aussi les volumes déclarés : base, configuration, sauvegardes,
images et fichiers déposés en SFTP seraient perdus. Les volumes ne doivent donc pas être supprimés lors
de la mise à jour de la Stack, qui doit reconstruire l'image depuis le dépôt Git (à vérifier dans
Portainer).

## Développement : tests

```bash
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest                       # toute la suite (dossier tests/)
.venv/bin/python -m pytest tests/test_store.py tests/test_ui.py
```

Les tests travaillent sur une copie jetable d'une base de test figée : ils n'écrivent jamais dans
les données (`data/`).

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
docker/                   docker-entrypoint.sh ; pi/ : image de l'agent Pi (Dockerfile, entrypoint)
docs/                     documentation utilisateur par module (sommaire : docs/index.md)
Dockerfile, docker-compose.yml
```

Les fichiers créés à l'exécution (`config.json`, `backups/`, `imports/`, `.nicegui/`) sont à la
racine du dépôt et ignorés par Git. La dernière recherche de prix du marché
(`data/rnm_derniere_recherche.json`) est enregistrée dans `data/` et ignorée aussi.

`data/dbgarden.db` est la base initiale incluse dans le dépôt. La base à utiliser se choisit
depuis l'application, ou se définit par son chemin dans les paramètres.

---

# Sauvegarde et restauration

L'onglet **Sauvegardes** propose deux niveaux de sauvegarde : la base seule (automatique) et la
sauvegarde complète (base + fichiers, manuelle).

## Sauvegardes de la base seule

- Une copie de la base (copie cohérente via l'API SQLite, base lisible même pendant une écriture)
est faite automatiquement avant la première écriture de chaque session : chaque session de
travail commence donc par une sauvegarde. Le bouton **« Sauvegarder
maintenant »** en crée une à la demande.
- Les fichiers sont posés dans le dossier `backups/` (variable `DBGARDEN_BACKUP_DIR`) sous la forme
`<base>-AAAAMMJJ-HHMMSS-<marque>.db` (marque `avant-ecriture` ou `manuelle`). Les 15 plus
récentes sont conservées pour chaque base ; les anciennes sont supprimées.
- La liste (date, nom, taille) offre un bouton de téléchargement pour chaque sauvegarde.

## Sauvegarde complète

**« Créer et télécharger la sauvegarde »** crée un seul zip qui contient la base de données
et tout ce qui est stocké en dehors d'elle :

| Contenu | Fichiers |
|---|---|
| Base de données (case « Inclure la base de données ») | copie cohérente de la base |
| Calendrier de référence | `calendrier_hortaplan.json` |
| Correspondances | `variety_images.json` (images des variétés), `rnm_mapping.json` (prix du marché) |
| Illustrations des variétés | le dossier `illustrations_potager/` |
| Réglages d'affichage | format des dates, fournisseur |

Le mot de passe, le secret de session et le chemin de la base ne sont jamais inclus : ils sont
propres à chaque installation. Le zip est téléchargé et aussi gardé dans le dossier des
sauvegardes sous la forme `sauvegarde-complete-AAAAMMJJ-HHMMSS.zip` (les 5 plus récentes,
ainsi que les 5 dernières sauvegardes de sécurité, sont conservées) ; la liste de l'écran donne la
date, le nom, la taille et un bouton de téléchargement et de restauration pour chacune.

## Restaurer

On restaure depuis la liste (icône de restauration) ou en téléversant un zip quelconque
(**Choisir la sauvegarde (.zip)**). L'application le vérifie d'abord, puis demande quelles
catégories restaurer : on peut ne recharger que le calendrier et les illustrations sans toucher
à la base. Un résumé liste ce qui a été restauré et les fichiers éventuellement ignorés.

- **Vérification** (rien n'est écrit avant qu'elle passe) : le zip doit être lisible et contenir un
  `manifest.json` signé MonBeaujardin (une sauvegarde d'une version plus récente est refusée) ;
  chaque fichier est contrôlé par sa taille et son empreinte SHA-256, seuls les noms attendus
  sont acceptés (aucun chemin ne peut sortir de son dossier), les JSON doivent être lisibles et
  cohérents, les images reconnues, et le tout est limité à 5 000 fichiers / 600 Mo décompressé.
  Tout zip altéré, incomplet ou fabriqué est refusé avec le motif en clair.
- Avant toute restauration, l'état actuel est sauvegardé dans `avant-restauration-….zip` :
  une restauration se défait. Si cette sauvegarde de sécurité échoue, rien n'est restauré.
- Calendrier et correspondances : les fichiers sont remplacés (écriture atomique ; le calendrier
  est rechargé immédiatement). Illustrations : ajoutées ou remplacées, jamais supprimées.
  Réglages : appliqués (seuls les réglages connus et plausibles sont repris).
- Base de données (décochée par défaut, sauf s'il n'y en a aucune) : la copie restaurée est posée
  dans le dossier des imports sous un nom du type `<base>-restauree-AAAAMMJJ-HHMMSS.db`, vérifiée
  comme base DBGarden, puis devient la base active ; la base précédente reste intacte sur le
  disque. Le verrou lecture seule désactive la restauration.
- Les zip téléversés puis abandonnés (fenêtre fermée, navigateur quitté) sont supprimés
  automatiquement au bout d'une heure.

Sous Docker, les sauvegardes sont conservées dans le volume des données (`/data`).


> Détails complets dans la documentation : [Paramètres → Sauvegardes](docs/07-parametres.md).
