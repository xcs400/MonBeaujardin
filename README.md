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

## Docker Compose

Docker Engine et le plugin Docker Compose doivent être installés. L'image est construite depuis le `Dockerfile` avec Python 3.12 et l'application tourne sans privilèges root dans le conteneur.

Définissez un mot de passe obligatoire pour l'accès à l'application, puis construisez et démarrez le service :

```bash
export QROP_UI_PASSWORD='choisir-un-mot-de-passe'
docker compose up --build -d
```

L'interface est disponible sur <http://localhost:8080>. Le port est publié uniquement sur la machine locale. Au premier démarrage, le volume Docker `qrop_data` est initialisé avec `qrop.db` ; il conserve ensuite la base active, `config.json` et les sauvegardes automatiques sous `/data/backups`.

Commandes utiles :

```bash
docker compose logs -f app  # suivre les journaux
docker compose down         # arrêter le service sans supprimer les données
```

`docker compose down -v` supprime aussi le volume et donc la base, la configuration et les sauvegardes persistantes.

## Tests

Installez les dépendances de développement puis lancez les tests :

```bash
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest test_store.py test_ui.py
```

Les tests utilisent une copie de `qrop.db` comme base de données de test.
