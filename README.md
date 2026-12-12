# MonBeaujardin

Application locale de suivi des récoltes et des paramètres du jardin, construite avec Python et NiceGUI.

## Prérequis

- Python 3.12 ou plus récent
- `venv` disponible dans l'installation Python

## Installation et lancement

Sous Linux :

```bash
./install.sh
./lancer.sh
```

`install.sh` crée ou met à jour l'environnement `.venv` et installe les dépendances. `lancer.sh` vérifie l'environnement et les bibliothèques nécessaires avant de lancer `main.py`. Les options de `main.py` peuvent lui être transmises, par exemple :

```bash
./lancer.sh --port 8081
```

Sous Windows, lancez `lancer_saisie.bat`.

L'interface locale est disponible sur <http://localhost:8080>. `config.json` et les bases SQLite personnelles restent locales et ne sont pas versionnés ; `qrop.db` est la base initiale incluse dans le dépôt. Sélectionnez votre base depuis l'application ou définissez son chemin dans les paramètres.

Dans **Paramètres → Familles, espèces, variétés**, les images des variétés sont proposées à partir des noms de fichiers du dossier `illustrations_potager`. Les propositions affichées et les choix manuels sont stockés dans `variety_images.json`, avec `source: "automatique"` ou `source: "User"` (sans changement de base de données). L’écran permet aussi d’importer une image ou de la télécharger depuis une URL HTTPS publique. Avec Docker Compose, les illustrations initiales et les images ajoutées sont conservées dans le volume persistant `/data/illustrations_potager`.

## Docker Compose

Docker Engine et le plugin Docker Compose doivent être installés. L'image est construite depuis le `Dockerfile` avec Python 3.12 ; les dépendances sont installées pendant la construction. Au premier démarrage, le point d'entrée initialise le volume Docker `qrop_source` avec toutes les sources nécessaires, puis l'application est exécutée depuis ce volume. La base et sa configuration sont également initialisées si le volume `qrop_data` est vide.

Pour un déploiement Portainer, créez une Stack depuis le dépôt Git et indiquez `docker-compose.yml` comme fichier Compose. Portainer ne crée pas de fichier `.env` pendant un déploiement Git ; le Compose utilise donc `1234` si les variables ne sont pas définies. Définissez `QROP_UI_PASSWORD` et `SFTP_USER_PASSWORD` dans les variables d'environnement de la Stack pour choisir d'autres mots de passe.

```bash
docker compose up --build -d
```

Le mot de passe `1234` est faible : remplacez-le avant d'exposer les ports sur un réseau. L'interface est disponible sur <http://localhost:9090>. SFTP est disponible sur le port `3333`, avec l'utilisateur `admin`. Les dossiers `source` et `data` en SFTP donnent accès respectivement aux sources et aux données. Utilisez par exemple `sftp -P 3333 admin@localhost`.

Au premier démarrage, le volume Docker `qrop_data` est initialisé avec `qrop.db` ; il conserve ensuite la base active, `config.json` et les sauvegardes automatiques sous `/data/backups`. En SFTP, `qrop_source` est visible sous `source`, `qrop_data` sous `data` et `sftp_config` conserve la configuration SSH.

Les modifications de code faites par SFTP sont persistantes ; redémarrez le service `app` pour les appliquer. Si `requirements.txt` change, reconstruisez l'image pour installer les nouvelles dépendances. Les sources du volume sont initialisées une seule fois : les redéploiements Git ne remplacent pas les modifications faites dans `qrop_source`.

Commandes utiles :

```bash
docker compose logs -f app  # suivre les journaux
docker compose down         # arrêter le service sans supprimer les données
```

`docker compose down -v` supprime aussi les volumes : base, configuration, sauvegardes, sources et modifications faites en SFTP seront perdus.

## Tests

Installez les dépendances de développement puis lancez les tests :

```bash
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest test_store.py test_ui.py
```

Les tests utilisent une copie de `qrop.db` comme base de données de test.

## Cumul des récoltes

La page **Récoltes** a deux onglets : **Saisie** (liste, ajout, modification) et **Cumul**.
Le cumul reprend l'analyse de l'ancienne appli Streamlit (`app.py`) : totaux par famille
botanique ou par culture avec sous-totaux, **chiffre d'affaires**, **rendement au m²** et
**évolution** par mois ou par semaine. Les filtres (période, familles, cultures) et les options de
calcul (prix par kg ou par unité de la plantation, allées dans la surface) sont dans l'onglet ;
les totaux sont à droite, avec l'export Excel et CSV. Les unités différentes (kg, botte, pièce…)
ne sont jamais additionnées. Le calcul est dans `cumul.py` (testable sans interface) et s'appuie
sur `qrop_db.py` ; la base est lue en lecture seule.

## Analyses : prix du marché bio

La page **Analyses** compare les prix de vente saisis dans Qrop (champ « prix moyen » des
plantations) aux cotations **bio** du RNM FranceAgriMer (<https://rnm.franceagrimer.fr>).
On associe chaque culture à son produit RNM (code `M3027` ou nom), puis « Récupérer les prix en
direct » lit les pages, une par culture, avec une barre de progression. Résultat : prix de
référence (médiane des variantes bio vendues au kg, au stade choisi : expédition, grossistes…),
écart en € et en %, et une suggestion selon l'écart toléré. Le détail par légume permet d'exclure
des variantes, d'afficher le conventionnel et de charger l'historique sur 12 mois.

- Les pages lues sont gardées 6 h dans `.rnm_cache` (ignoré par Git) ; à l'ouverture de la page,
  les prix encore frais s'affichent sans accès au site.
- La correspondance est enregistrée dans `rnm_mapping.json` (variable `QROP_RNM_MAP` pour le
  déplacer). Elle ne perd plus les cultures qui n'ont plus de prix.
- Le site n'a pas d'API : si son HTML change, `rnm.parse_prices` est le seul endroit à adapter.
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
dupliquer ou supprimer une série et d'ajouter des notes, sans modifier le schéma Qrop.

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


## Parcellaire et assolement

La page **Parcellaire** affiche l'arbre des emplacements, les séries de chaque saison,
les séries restant à placer, ainsi que l'historique et les alertes de capacité et de rotation.
Une série peut être répartie sur un groupe de planches ou sur les emplacements suivants.
Le mode édition permet d'ajouter, modifier, déplacer, dupliquer et supprimer des emplacements.
Les onglets **Occupation** et **Assolement** montrent respectivement le calendrier annuel et
les cultures par planche et par année. Le schéma SQLite Qrop n'est pas modifié.

Dans Docker, le code est conservé dans `qrop_source`, initialisé une seule fois.
Après une mise à jour, remplacez les fichiers via SFTP puis redémarrez le service `app` ;
ne lancez pas `docker compose down -v`, qui supprimerait aussi la base et les volumes.
