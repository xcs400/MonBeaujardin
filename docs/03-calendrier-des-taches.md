# 3. Calendrier des tâches

[Sommaire](index.md) · Précédent : [Plan de culture](02-plan-de-culture.md) · Suivant : [Assolement](04-assolement.md)


*[Vue complète de la page](images/03-taches-complet.png)*

La page **Calendrier des tâches** (raccourci 2) a deux onglets : **Liste** et **Calendrier**.

## Onglet « Liste »

![Onglet Liste](images/03-taches-liste.png)

- Vue **hebdomadaire** (semaine ISO, lundi → dimanche) ; saisie directe de la semaine et de
  l'année, bouton « Aujourd'hui ».
- Statuts : **faite** (rangée à sa date de réalisation), **à faire** (date prévue), **en
  retard** (prévue avant aujourd'hui, non faite). Les tâches en retard plus anciennes sont
  rappelées dans la semaine courante.
- **Regroupement par nature** : les tâches sont rangées sous un en-tête par type (Semis direct,
  Semis en pépinière, Planter, puis les autres), dans l'ordre des types de la base ; à
  l'intérieur : en retard, à faire, faites.
- Filtres : recherche texte (type, méthode, outil, description, série/emplacement) et cases
  Faites / À faire / En retard.
- Par tâche : icône de statut (clic = faite aujourd'hui / annuler), calendrier (faite à une
  autre date), `−7` / `+7` (reporter), suppression, détails des séries (si plusieurs).
- Le type de tâche n'est pas répété sur chaque ligne (il figure dans l'en-tête du groupe) :
  on voit la méthode/l'outil, sinon directement la série.

### Ajout / édition d'une tâche

Type, méthode, outil, date prévue, date de réalisation, description, **notes** (ajouter,
modifier, supprimer, en édition), affectation à des **séries** *ou* des **emplacements** (pas
de passage de l'un à l'autre en édition).

- Deux **onglets** dans la boîte de dialogue : *Séries* (liste filtrable) et *Emplacements*
  (**tous** les emplacements, parcelles comprises, filtrables). Une tâche d'emplacement
  s'applique à l'emplacement quel que soit le légume (ex. bâcher une parcelle). En
  modification, l'onglet de l'autre sorte est désactivé.
- Les dates (prévue et de réalisation) se saisissent à la main ou avec le **calendrier
  flottant**.
- Les tâches de semis/plantation définissent les dates d'une série : elles se **reportent** mais
  ne se **suppriment** pas ici. Les tâches liées suivent automatiquement un report.

Les types et méthodes de tâches se gèrent dans [Paramètres → Tâches](07-parametres.md).

## Onglet « Calendrier » (vue globale)

![Onglet Calendrier](images/03-taches-calendrier.png)

## Captures d'écran du calendrier

![Calendrier - Semaine 1](images/03-calendrier-semaine.png)
![Calendrier - Semaine 2](images/03-calendrier-semaine-1.png)
![Calendrier - Semaine 3](images/03-calendrier-semaine-2.png)
![Calendrier - Semaine 4](images/03-calendrier-semaine-3.png)

*Ces captures montrent la vue Semaine du calendrier des tâches sur différentes périodes.*

- Vues **Semaine** (7 jours ; empilés en portrait), **Mois** (grille de semaines complètes) et
  **Année**, navigation ‹ › et « Aujourd'hui ».
- Vue **Année** : une **semaine par ligne** (numéro ISO et dates à gauche), uniquement les
  semaines qui contiennent au moins une tâche, regroupées sous un intitulé de mois. Dans
  chaque semaine, seuls les **jours qui ont une tâche** sont affichés (« lundi 16 », « jeudi 2
  avr. » si le mois change).
- Seules les tâches **planifiées** (non faites) y figurent, à leur date prévue ; celles en
  retard ont un contour rouge.
- Chaque tâche : **icône du type** (arroser, semis, plantation, récolte… couleur par type),
  **photo du légume** (une par variété, 3 max en semaine, 1 en mois, puis `+N`), et en vue
  semaine le nom des cultures. Info-bulle : type, méthode, séries, description.
- **Légende** sous le calendrier : icône ↔ type de tâche, pour les types présents sur la
  période.
- **Glisser-déposer** (souris uniquement) : on glisse une tâche sur un autre jour (vues
  semaine, mois et année) pour changer sa date prévue ; la case cible s'entoure en pointillés
  vert. Les tâches liées suivent automatiquement. **Désactivé sur écran tactile** (le défilement
  ne doit pas décaler les tâches).
- **Simple clic** sur une tâche : formulaire d'édition. Clic sur un numéro de jour (ou « +N
  autres ») : vue semaine de ce jour.
- Sur écran tactile : touche la tâche pour ouvrir le formulaire et change sa date avec le
  calendrier flottant.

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
