# 1. Démarrage et navigation

[Sommaire](index.md) · Suivant : [Plan de culture](02-plan-de-culture.md)

## Démarrer avec l'application

Au premier lancement, l'application demande le mot de passe (variable d'environnement
`DBGARDEN_UI_PASSWORD`, `1234` par défaut avec Docker). Le changement, l'activation et la
désactivation du mot de passe sont décrits dans [Paramètres → User](07-parametres.md).

**Parcours conseillé pour prendre l'application en main :**

1. **Créer des séries au Plan de culture** (raccourci 1) : c'est le cœur de l'application.
   L'aide « calendrier de référence » préremplit les dates de semis et de plantation.
2. **Suivre le Calendrier des tâches** (2) : ce qu'il faut faire semaine par semaine,
   ce qui est en retard, ce qui est fait.
3. **Placer les séries dans l'Assolement** (3) : planches, parcelles et rotations.
4. **Enregistrer les Récoltes** (4) au fil de la saison.
5. **Consulter les Analyses** (5) : cumuls, rendement au m², évolution.

Les données de référence (familles, espèces, variétés, unités, prix du marché…) se règlent
dans **Paramètres**, ainsi que les sauvegardes.

## Menu et navigation

Au lancement (adresse `/`), l'application s'ouvre sur le **Calendrier des tâches** (onglet
« Liste »).

Le menu latéral comporte cinq pages (raccourcis clavier 1–5) plus le bouton **Paramètres**.
Certaines pages ont des sous-onglets, affichés directement dans le menu :

| Page | Sous-onglets |
|---|---|
| **Plan de culture** (raccourci 1) | **Série** (calendrier annuel), **Tableur**, **Achat** (liste des courses) |
| **Calendrier des tâches** (raccourci 2) | **Liste**, **Calendrier** |
| **Assolement** (raccourci 3) | **Parcellaire**, **Assolement** (historique), **Vue** |
| **Récoltes** (raccourci 4) | liste de la saison, ajout (multi-séries) et édition |
| **Analyses** (raccourci 5) | **Cumul**, **Financier**, **Rendement au m²**, **Évolution** |

L'onglet ouvert dans chaque page est mémorisé pour la session. Le pied de page indique l'état de
la base (aucune base, lecture seule, version de schéma inattendue) avec un bouton direct vers
les paramètres.

## État de la base

La barre sous le titre affiche un avertissement en cas de problème :

- **Aucune base sélectionnée** : indique l'emplacement du fichier dans
  [Paramètres → Général](07-parametres.md).
- **Lecture seule** : verrou activé, ou base dont le schéma ne correspond pas à la version
  attendue (sécurité). Aucune écriture n'est possible tant que la base n'est pas conforme.
