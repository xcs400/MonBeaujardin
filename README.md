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

L'interface locale est disponible sur <http://localhost:8080>. Les fichiers `config.json` et SQLite sont locaux et ne sont pas versionnés. Sélectionnez une base depuis l'application ou définissez son chemin dans les paramètres.

## Tests

Installez les dépendances de développement puis lancez les tests :

```bash
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest test_store.py test_ui.py
```

Les tests utilisent une copie de `qrop.db` comme base de données de test. Cette base n'est pas incluse dans le dépôt ; placez une base de test locale `qrop.db` à la racine avant de les lancer.
