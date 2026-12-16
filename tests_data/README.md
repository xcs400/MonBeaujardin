# Jeu de données des tests

`dbgarden_test.db` est une copie **figée** de l'ancienne base d'exemple DBGarden. Les tests (`conftest.py`, fixture `db`)
en font une copie jetable et vérifient ses chiffres (nombre de séries, récoltes, etc.).

- **Ne pas** la remplacer par `dbgarden.db` : la vraie base évolue avec les saisies et casserait les tests.
- Elle n'est pas copiée dans l'image Docker (`.dockerignore`).
- Le fichier est versionné malgré `*.db` dans `.gitignore` (`git add -f tests_data/dbgarden_test.db`).
