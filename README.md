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

Renseignez les mots de passe Docker dans le fichier local `.env`, puis construisez et démarrez les services :

```bash
docker compose up --build -d
```

Le fichier `.env` contient les mots de passe de l'application et du compte SFTP `admin`. Il est exclu de Git ; ne le partagez pas.

L'interface est disponible sur <http://localhost:8080>. SFTP est disponible sur le port `3333`, avec l'utilisateur `admin` ; le dossier `/data` du volume `qrop_data` est accessible depuis le dossier `data` en SFTP. Utilisez par exemple `sftp -P 3333 admin@localhost`. Le service accepte l'authentification par mot de passe : choisissez un mot de passe robuste et ne publiez pas ce port sur Internet sans protections supplémentaires.

Au premier démarrage, le volume Docker `qrop_data` est initialisé avec `qrop.db` ; il conserve ensuite la base active, `config.json` et les sauvegardes automatiques sous `/data/backups`. Le service SFTP utilise le même volume pour accéder aux fichiers et un volume séparé `sftp_config` pour sa configuration.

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
