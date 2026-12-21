# MonBeaujardin

Application locale de suivi des récoltes et des paramètres du jardin, construite avec Python et NiceGUI.

Ce logiciel est inspiré de 'Grop' https://qrop.frama.io/  , et d'un moindre mesure Brinjel (son evolution), mais s'adresse plutôt à des jardiniers qu'a des maraichés, donc certain modules sont supprimés.


l'interface UI est votre browser (PC ou mobile).   
la base de donnée est sqllite



## Prérequis 

- Python 3.12 ou plus récent
- `venv` disponible dans l'installation Python

ou

- Docker 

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
docs/                     documents de conception (plan de culture, parcellaire, calendrier des tâches…)
Dockerfile, docker-compose.yml
```

Les pages (`views/`) s'appuient sur `core/` et `logic/`. `logic/` et `core/` ne dépendent ni de `views/` ni de
NiceGUI : la logique métier se teste sans interface (seule exception d'import : `core/store.py` charge
`logic/parcel_logic.py` au moment de l'appel, pas à l'import). Les fichiers créés à l'exécution (`config.json`, `backups/`, `imports/`,
`.rnm_cache/`, `.nicegui/`) sont à la racine du dépôt et ignorés par Git.

## Installation et lancement

Sous Linux :

```bash
./scripts/install.sh
./scripts/lancer.sh
```

`install.sh` crée ou met à jour l'environnement `.venv` et installe les dépendances. `lancer.sh` vérifie l'environnement et les bibliothèques nécessaires avant de lancer `main.py`. Les scripts peuvent être appelés depuis n'importe quel dossier : ils se placent à la racine du dépôt. Les options de `main.py` peuvent être transmises à `lancer.sh`, par exemple :

```bash
./scripts/lancer.sh --port 8081
```

Sous Windows, lancez `scripts\lancer_saisie.bat`.

Sans les scripts : `python main.py` depuis la racine du dépôt (après `pip install -r requirements.txt`).

L'interface locale est disponible sur <http://localhost:8080> sur PC python, ou  http://serveur:9090>  si deployer sur serveur docker. 

`data/dbgarden.db` est la base initiale incluse dans le dépôt. Sélectionnez votre base depuis l'application ou définissez son chemin dans les paramètres.


## Docker Compose

Docker Engine et le plugin Docker Compose doivent être installés. L'image est construite depuis le `Dockerfile` avec Python 3.12 ; les dépendances et le code (`main.py`, `monbeaujardin/` et `data/`) sont intégrés dans l'image. Les tests, `legacy/`, `docs/` et `scripts/` n'y sont pas copiés (voir `.dockerignore`). Le script de démarrage est `docker/docker-entrypoint.sh`. L'application s'exécute depuis `/opt/dbgarden`, pas depuis un volume : les mises à jour GitOps remplacent donc bien le code. Les données persistantes restent dans `dbgarden_data`.

Pour un déploiement Portainer, créez une Stack depuis le dépôt Git et indiquez `docker-compose.yml` comme fichier Compose. Portainer ne crée pas de fichier `.env` pendant un déploiement Git ; le Compose utilise donc `1234` si les variables ne sont pas définies. Définissez `DBGARDEN_UI_PASSWORD` et `SFTP_USER_PASSWORD` dans les variables d'environnement de la Stack pour choisir d'autres mots de passe.

```bash
docker compose up --build -d
```

Le mot de passe `1234` est faible : remplacez-le avant d'exposer les ports sur un réseau. L'interface est disponible sur <http://localhost:9090>. 

### Mot de passe et démarrage

- L'application est **mono-utilisateur** : il n'y a pas de nom d'utilisateur, seulement un mot de passe.
- Le mot de passe initial est `DBGARDEN_UI_PASSWORD` (`1234` par défaut avec Docker). Dans **Paramètres → User**, tu peux le changer ;
  le nouveau mot de passe est enregistré **haché** dans `config.json` (donc conservé dans le volume `dbgarden_data`) et remplace
  celui de l'environnement. Les sessions ouvertes avec l'ancien mot de passe doivent se reconnecter.
- La case **« Protéger l'application par un mot de passe »** (même onglet) permet de le désactiver : l'application démarre alors
  directement, sans page de connexion. Pour la réactiver il faut qu'un mot de passe existe.
- Au lancement (adresse `/`), l'application s'ouvre sur la **liste des tâches**.


Un serveur SFTP est disponible sur le port `3333`, avec l'utilisateur `admin`. Le dossier `data` en SFTP donne accès aux données persistantes. Utilisez par exemple `sftp -P 3333 admin@localhost`.

Au premier démarrage, le volume Docker `dbgarden_data` est initialisé depuis `data/` (`dbgarden.db`, correspondances JSON, illustrations) et avec un `config.json` minimal. Il conserve ensuite la base active, les bases importées depuis Paramètres sous `/data/imports`, les paramètres d'images, les correspondances RNM, les sauvegardes sous `/data/backups`, le cache RNM sous `/data/rnm_cache` et les fichiers à importer. En SFTP, ces données sont accessibles sous `data` ; déposez les images dans `data/illustrations_potager`. Le volume `sftp_config` conserve la configuration SSH.


 Git est la source du code et chaque redéploiement utilise celui de la nouvelle image. Les fichiers JSON existants de `dbgarden_source` sont récupérés au premier démarrage dans `dbgarden_data` s'ils n'y existent pas déjà ; le volume historique est monté en lecture seule sous `/legacy-source` pour cette migration et n'est pas exposé en SFTP. Les correspondances modifiées ensuite dans l'application restent dans `dbgarden_data` et ne sont pas écrasées par les mises à jour Git. Les nouvelles dépendances sont installées à la reconstruction de l'image.

Commandes utiles :

```bash
docker compose logs -f app  # suivre les journaux
docker compose down         # arrêter le service sans supprimer les données
```

`docker compose down -v` supprime aussi les volumes déclarés : base, configuration, sauvegardes, images et fichiers déposés en SFTP seront perdus. Ne supprimez pas les volumes lors de la mise à jour initiale de la Stack.



Dans Docker, le code est livré par l'image et mis à jour avec la Stack GitOps.
Après une mise à jour, vérifiez que Portainer a reconstruit l'image depuis le dépôt Git.
Ne lancez pas `docker compose down -v`, qui supprimerait aussi la base et les volumes.



## Tests

Installez les dépendances de développement puis lancez les tests :

```bash
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest                       # toute la suite (dossier tests/)
.venv/bin/python -m pytest tests/test_store.py tests/test_ui.py
```

Les tests utilisent une copie jetable de `tests/data/dbgarden_test.db`, une base figée distincte de `data/dbgarden.db`
(voir `tests/data/README.md`). Aucun test n'écrit dans `data/`.

## Sauvegarde complète et restauration

**Paramètres → Sauvegardes → Sauvegarde complète** crée un zip qui contient la base de données **et** tout ce qui vit
en dehors d'elle :

| Contenu | Fichiers |
|---|---|
| Base de données (case « Inclure la base de données ») | copie cohérente de la base |
| Calendrier de référence | `calendrier_hortaplan.json` |
| Correspondances | `variety_images.json` (images des variétés), `rnm_mapping.json` (prix du marché) |
| Illustrations des variétés | le dossier `illustrations_potager/` |
| Réglages d'affichage | format des dates, fournisseur |

Le mot de passe, le secret de session et le chemin de la base ne sont **jamais** inclus : ils sont propres à chaque
installation. Le zip est téléchargé et aussi gardé dans le dossier des sauvegardes (les 5 plus récentes, listées dans
l'écran avec un bouton de téléchargement et de restauration).

**Restaurer** : choisir un zip (ou l'icône de restauration d'une sauvegarde de la liste). L'application le vérifie
d'abord, puis demande **quelles catégories** restaurer : on peut ne recharger que le calendrier et les illustrations sans
toucher à la base.

- La vérification refuse tout zip altéré, incomplet, fabriqué ou trop volumineux : `manifest.json` liste chaque fichier
  avec sa taille et son empreinte SHA-256, seuls les noms attendus sont acceptés (aucun chemin ne peut sortir de son
  dossier), les JSON doivent être lisibles et les images reconnues.
- **Avant toute restauration**, l'état actuel est sauvegardé dans `avant-restauration-….zip` : une restauration se
  défait. Si cette sauvegarde de sécurité échoue, rien n'est restauré.
- Calendrier et correspondances : les fichiers sont remplacés. Illustrations : ajoutées ou remplacées, **jamais
  supprimées**. Réglages : appliqués.
- Base de données (décochée par défaut, sauf s'il n'y en a aucune) : la copie restaurée devient la base active ; la base
  précédente reste intacte sur le disque. Le verrou lecture seule désactive la restauration.

La logique est dans `monbeaujardin/core/archive.py` ; sous Docker, les zip vont dans `DBGARDEN_BACKUP_DIR` (le volume `/data`).

## Analyses → Achat : la liste des courses

L'entrée **Achat** du menu Analyses liste ce qu'il faut acheter pour une année, en trois tableaux regroupés par culture,
variété et fournisseur :

- **Plants à acheter** : séries « Plant acheté » (nombre de plants, à avoir à la plantation) ;
- **Graines — semis direct** : séries « Semis direct » (plants × graines par trou, à semer sur la planche) ;
- **Graines — semis en pépinière** : séries « Mes plants » (graines à semer en pépinière, perte comprise, avec le nombre
  de plants à produire).

Chaque ligne donne la quantité totale, le nombre de séries, la date la plus proche et le détail « date : quantité » de
chaque série. L'année proposée est celle du prochain achat ; la case « Seulement à partir d'aujourd'hui » masque ce
qui est déjà passé. Les quantités sont celles du plan de culture, toujours arrondies au supérieur (on n'achète pas
0,6 graine). La logique est dans `monbeaujardin/logic/achat.py`.

## Paramètres : familles, espèces, variétés

- **Filtre** : la case en haut de l'onglet « Familles, espèces, variétés » ne garde que les familles, espèces et
  variétés utilisées par au moins une série (toutes années confondues). Le choix est mémorisé.
- **Calendrier de référence** : quand une espèce est sélectionnée, une carte affiche et permet de modifier ses lignes
  de `data/calendrier_hortaplan.json` (étape, fenêtre de l'étape, fenêtre de récolte, « récolte tardive possible »,
  variante). Les dates sont des jour-mois `JJ-MM` sans année ; « année suivante » reporte
  une date sur l'année d'après. Sous chaque fenêtre, la **durée en jours** (bornes comprises) et les **semaines** de
  début et de fin sont recalculées en direct (`du 01-03 (S9) au 31-03 (S14) · 31 jours` ; les numéros de semaine sont
  ceux de l'année en cours). Un **petit graphique** par ligne montre les périodes en barres grises sur 12 colonnes (une
  par mois) ; une fenêtre qui passe le 31 décembre est dessinée en deux morceaux. Rien n'est écrit avant « Enregistrer » ;
  tout est validé d'abord, et le fichier garde la même mise en forme (pas de diff parasite). « Ajouter une ligne » permet
  aussi de créer le calendrier d'une espèce qui n'en a pas. Les modifications alimentent l'aide « calendrier de
  référence » (icône ? du formulaire de série), qui affiche aussi les durées, les semaines et le graphique.
- **Utiliser une ligne pour une série** : dans cette aide, le bouton **Utiliser** applique la ligne choisie à la série en
  cours de saisie (rien n'est enregistré avant « Enregistrer »). La **date de plantation** devient le début de la
  fenêtre de l'étape (la prochaine occurrence ; l'année de la série quand on la modifie) ; le **type** suit l'étape
  (semis en pleine terre → semis direct, semis sous abri → mes plants avec la plantation décalée des jours de pépinière,
  mise en place des plants → mes plants si la série était en semis direct, plantation → inchangé) ; le **délai jusqu'à
  récolte** et la **fenêtre de récolte** sont calculés pour que le début et la fin de récolte de la série tombent
  exactement sur la fenêtre de la ligne. Une récolte qui tombe avant la plantation dans l'année (ail planté en octobre,
  récolté en juin) est placée l'année suivante. Un message résume ce qui a été appliqué.
- **Graphique du formulaire de série** : sous les dates calculées, le même calendrier de 12 colonnes de mois montre en
  barres grises la pépinière (mes plants), la culture (plantation → début de récolte) et la récolte de la série.
- **Séries existantes** : sous le calendrier, en consultation, les dates réelles (semis, repiquage, plantation, début et
  fin de récolte, en `JJ-MM-AAAA`) des séries de cette espèce, pour les comparer à la théorie.

Le calendrier de référence n'est pas dans la base DBGarden : il suit le fichier JSON. Sous Docker, il est copié dans le
volume (`/data/calendrier_hortaplan.json`, variable `DBGARDEN_HORTAPLAN`) au premier démarrage et n'est plus écrasé
ensuite, ce qui garde vos modifications d'une mise à jour à l'autre.

## Format des dates

Partout dans l'interface (formulaires, tableaux, infobulles, exports CSV et Excel), les dates se saisissent et
s'affichent en **`JJ-MM-AAAA`** (par exemple `31-12-2026`). La base de données garde l'ISO (`2026-12-31`) :
la conversion est faite à un seul endroit, `monbeaujardin/logic/dates.py`, et tous les champs de saisie utilisent
le même composant `DateInput` (`monbeaujardin/views/ui_kit.py`).

- Le champ accepte aussi `31/12/2026`, `31.12.2026` et l'ISO ; le calendrier flottant (icône à droite) remplit le champ.
- Dans le formulaire de série, la date de plantation accepte aussi une semaine : `S41` donne le lundi de la semaine 41.
- **Paramètres → Format des dates** : « Semaine (S41) » affiche les dates des listes et des calendriers sous forme
  de numéro de semaine, « Complète (31-12-2026) » affiche la date entière. Les champs de saisie restent toujours en `JJ-MM-AAAA`.

## Cumul des récoltes

La page **Récoltes** a deux onglets : **Saisie** (liste, ajout, modification) et **Cumul**.
Le cumul reprend l'analyse de l'ancienne appli Streamlit (`legacy/app.py`) : totaux par famille
botanique ou par culture avec sous-totaux, **chiffre d'affaires**, **rendement au m²** et
**évolution** par mois ou par semaine. Les filtres (période, familles, cultures) et les options de
calcul (prix par kg ou par unité de la plantation, allées dans la surface) sont dans l'onglet ;
les totaux sont à droite, avec l'export Excel et CSV. Les unités différentes (kg, botte, pièce…)
ne sont jamais additionnées. Le calcul est dans `monbeaujardin/logic/cumul.py` (testable sans interface) et s'appuie
sur `monbeaujardin/core/dbgarden_db.py` ; la base est lue en lecture seule.

## Prix du marché bio (Paramètres)

L'onglet **Paramètres → Prix du marché** compare les prix de vente saisis dans DBGarden (champ « prix moyen » des
plantations) aux cotations **bio** du RNM FranceAgriMer (<https://rnm.franceagrimer.fr>).
On associe chaque culture à son produit RNM (code `M3027` ou nom), puis « Récupérer les prix en
direct » lit les pages, une par culture, avec une barre de progression. Résultat : prix de
référence (médiane des variantes bio vendues au kg, au stade choisi : expédition, grossistes…),
écart en € et en %, et une suggestion selon l'écart toléré. Le détail par légume permet d'exclure
des variantes, d'afficher le conventionnel et de charger l'historique sur 12 mois.

- Les pages lues sont gardées 6 h dans `.rnm_cache` à la racine (ignoré par Git) ; à l'ouverture de la page,
  les prix encore frais s'affichent sans accès au site.
- La correspondance est enregistrée dans `data/rnm_mapping.json` (variable `DBGARDEN_RNM_MAP` pour le
  déplacer). Elle ne perd plus les cultures qui n'ont plus de prix.
- Le site n'a pas d'API : si son HTML change, `monbeaujardin/logic/rnm.py` (`parse_prices`) est le seul endroit à adapter.
- Les prix exprimés en pièce ou en botte ne sont pas comparés (seulement les prix au kg).

**Modifier un prix** : clique sur une ligne du tableau de comparaison. Le dialogue montre le prix
actuel et celui du marché ; « Appliquer le prix du marché » le recopie dans le champ, qu'on peut
aussi saisir librement. On choisit d'appliquer le prix à **toutes les séries** de la variété ou à
celles d'**une année** (année de la date de plantation). Le prix est enregistré dans le champ
« Prix moyen » de chaque série (il n'existe pas de prix par variété dans la base), reconverti dans
l'unité de la série : avec l'option « par unité de la plantation », un prix en g vaut le prix au kg ÷ 1000.
Seules les séries vendues au kg ou au g sont concernées. Une sauvegarde de la base est faite avant
la première écriture.

## Plan de culture

La page **Plan de culture** présente les séries sur un calendrier annuel, avec leurs
périodes de pépinière, de croissance et de récolte. Elle permet de créer, modifier,
dupliquer ou supprimer une série et d'ajouter des notes.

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


## Paramètres : plan des parcelles

L'onglet **Plan des parcelles** dessine, année par année, les parcelles, leurs sous-parcelles (planches) et leurs allées,
puis une **vue d'ensemble** qui les place les unes par rapport aux autres. Le plan d'une année reprend celui de la
précédente tant qu'il n'est pas modifié ; modifier un plan fige les années passées pour que les séries déjà faites ne
changent pas.

- **Dupliquer vers une autre année** : le bouton de chaque parcelle copie la parcelle, ses sous-parcelles et leurs
  allées (dimensions, positions, orientation, place dans la vue d'ensemble) du plan affiché vers l'année choisie.
  **Si la parcelle existe déjà cette année-là, elle est remplacée.** La fenêtre montre d'abord ce qui va se passer : ce
  qui est ajouté ou remplacé, et un avertissement si des sous-parcelles du plan de destination n'existent pas dans la
  source (elles en sont retirées, et les séries de cette période qui y étaient placées redeviennent « à placer »).
  Les autres parcelles de l'année de destination ne sont pas touchées ; une année sans plan propre en reçoit un.
  Les emplacements gardent leur identité d'une année à l'autre (nom, historique des séries) : seule leur géométrie est
  copiée. Désactivé en lecture seule. Voir `monbeaujardin/core/parcel_store.py` (`duplicate_plot`).
- **Vue d'ensemble** : elle montre les planches et les allées de chaque parcelle dès l'ouverture (avant, les planches
  n'apparaissaient qu'après avoir modifié un terrain).

## Parcellaire et assolement

La page **Parcellaire** affiche l'arbre des emplacements, les séries de chaque saison,
les séries restant à placer, ainsi que l'historique et les alertes de capacité et de rotation.
Une série peut être répartie sur un groupe de planches ou sur les emplacements suivants.
Le mode édition permet d'ajouter, modifier, déplacer, dupliquer et supprimer des emplacements.
Les onglets **Occupation** et **Assolement** montrent respectivement le calendrier annuel et
les cultures par planche et par année. Le schéma SQLite DBGarden n'est pas modifié.


## Paramètres et chargement des images

Dans **Paramètres → Familles, espèces, variétés**, les images des variétés sont proposées à partir des noms de fichiers du dossier `data/illustrations_potager`. Les propositions affichées et les choix manuels sont stockés dans `data/variety_images.json`, avec `source: "automatique"` ou `source: "User"` (sans changement de base de données). L’écran permet aussi d’importer une image ou de la télécharger depuis une URL HTTPS publique. Avec Docker Compose, le fichier de correspondance et les illustrations sont conservés dans le volume persistant `/data`.
