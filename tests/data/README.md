# Jeu de données des tests

`dbgarden_test.db` est une copie **figée** de l'ancienne base d'exemple DBGarden. Les tests (`tests/conftest.py`, fixture `db`)
en font une copie jetable et vérifient ses chiffres (nombre de séries, récoltes, etc.).

- **Ne pas** la remplacer par `data/dbgarden.db` : la vraie base évolue avec les saisies et casserait les tests.
- Elle n'est pas copiée dans l'image Docker (le dossier `tests/` est exclu par `.dockerignore`).
- Le fichier est versionné malgré `*.db` dans `.gitignore` (si besoin : `git add -f tests/data/dbgarden_test.db`).
