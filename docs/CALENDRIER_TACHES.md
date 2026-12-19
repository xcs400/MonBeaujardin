# Module « Calendrier des tâches »

Inspiré de <https://qrop.frama.io/fr/use/task-calendar/>. Route : `/taches` (raccourci `Ctrl`/`Alt` + 2).

## Fonctionnement

- Vue **hebdomadaire** (semaine ISO, lundi → dimanche) ; saisie directe de la semaine et de l'année, bouton « Aujourd'hui ».
- Statuts : **faite** (rangée à sa date de réalisation), **à faire** (date prévue), **en retard** (prévue avant aujourd'hui, non faite).
  Les tâches en retard plus anciennes sont rappelées dans la semaine courante.
- **Regroupement par nature** : les tâches sont rangées sous un en-tête par type (Semis direct, Semis en pépinière, Planter, puis les autres), dans l'ordre des types de la base ; à l'intérieur : en retard, à faire, faites.
- Filtres : recherche texte (type, méthode, outil, description, série/emplacement) et cases Faites / À faire / En retard.
- Par tâche : icône de statut (clic = faite aujourd'hui / annuler), calendrier (faite à une autre date), `−7` / `+7` (reporter), suppression, détails des séries (si plusieurs).
- Ajout / édition : type, méthode, outil, date prévue, date de réalisation, description, **notes** (ajouter, modifier, supprimer, en édition), affectation à des **séries** *ou* des **emplacements** (pas de passage de l'un à l'autre en édition, comme DBGarden).
- Dans la boîte d'ajout / édition, deux **onglets** : *Séries* (liste filtrable) et *Emplacements* (**tous** les emplacements, parcelles comprises, filtrables). Une tâche d'emplacement s'applique à l'emplacement quel que soit le légume (ex. bâcher une parcelle). En modification, l'onglet de l'autre sorte est désactivé. Les dates (prévue et de réalisation) se saisissent à la main ou avec le **calendrier flottant**.
- Les tâches de semis/plantation (types 1, 2, 3) définissent les dates d'une série : elles se **reportent** mais ne se **suppriment** pas ici.
- Les tâches liées de DBGarden (`link_task_id`) suivent automatiquement un report, grâce aux déclencheurs SQL existants.

## Onglet « Calendrier » (vue globale)

Deux onglets sous le titre : **Liste** (vue ci-dessus) et **Calendrier**.

- Vues **Semaine** (7 jours ; empilés en portrait) **Mois** (grille de semaines complètes) et **Année**, navigation ‹ › et « Aujourd'hui ».
- Vue **Année** : une **semaine par ligne** (numéro ISO et dates à gauche), **uniquement les semaines qui contiennent au moins une tâche**, regroupées sous un intitulé de mois. Dans chaque semaine, seuls les **jours qui ont une tâche** sont affichés, en cases plus grandes, avec le **nom du jour** et la date (« lundi 16 », « jeudi 2 avr. » si le mois change) ; ‹ › change d'année. Clic pour modifier ; le glisser-déposer se fait vers un jour affiché (pour viser un autre jour, passe en vue Semaine ou Mois).
- Seules les tâches **planifiées** (non faites) y figurent, à leur date prévue ; celles en retard ont un contour rouge.
- Chaque tâche : **icône du type** (arroser, semis, plantation, récolte… couleur par type), **photo du légume** (une par variété, 3 max en semaine, 1 en mois, puis `+N`), et en vue semaine le nom des cultures. Info-bulle : type, méthode, séries, description.
- **Légende** sous le calendrier : icône ↔ type de tâche, pour les types présents sur la période.
- **Glisser-déposer** (souris uniquement) : on glisse une tâche sur un autre jour (vues semaine, mois et année) pour changer sa date prévue ; la case cible s'entoure en pointillés vert. Les tâches liées de DBGarden suivent grâce aux déclencheurs SQL. **Désactivé sur écran tactile** (le défilement ne doit pas décaler les tâches).
- **Simple clic** sur une tâche : formulaire d'édition. Clic sur un numéro de jour (ou « +N autres ») : vue semaine de ce jour.
- Sur écran tactile : pas de glisser ; touche la tâche pour ouvrir le formulaire et change sa date avec le calendrier flottant.
- Dans la **Liste**, le type de tâche n'est plus répété sur chaque ligne (il figure déjà dans l'en-tête du groupe) : on voit la méthode/l'outil, sinon directement la série.

## Raccourcis (hors champs de saisie)

| Touche | Action |
|---|---|
| `↑` `↓` | tâche suivante / précédente |
| `←` `→` | reporter la tâche de −7 / +7 jours |
| `Espace` / `Ctrl`+`Espace` | faite aujourd'hui / choisir la date |
| `E` / `D` / `Suppr` | éditer / détails / supprimer |
| `Ctrl`+`N` / `Ctrl`+`F` | ajouter / rechercher |
| `Ctrl`+`J` `K` `L` | afficher/cacher faites / à faire / en retard |

(`Alt` fonctionne comme `Ctrl`, utile car les navigateurs réservent certains `Ctrl`+lettre.)

## Code

- `monbeaujardin/logic/task_logic.py` : logique pure (semaines, statuts, filtres, règle de suppression).
- `monbeaujardin/core/store.py` : `list_tasks`, `get_task`, `save_task`, `set_task_done`, `shift_task`, `delete_task` (toutes les écritures via `Store.write()`, schéma inchangé).
- `monbeaujardin/views/views_tasks.py` : interface NiceGUI (liste + calendrier) ; la logique du calendrier (grilles semaine/mois, icônes, légende) est dans `monbeaujardin/logic/task_logic.py`.
- Tests : `tests/test_tasks.py` et la fin de `tests/test_ui.py`.

## Non inclus (suite possible)

Itinéraires / groupes de tâches (`template_task`), affectation à des utilisateurs, temps passé par culture.
