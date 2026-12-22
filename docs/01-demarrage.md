# 1. Démarrage et navigation

[Sommaire](index.md) · Suivant : [Plan de culture](02-plan-de-culture.md)

## Mot de passe

L'application est **mono-utilisateur** : il n'y a pas de nom d'utilisateur, seulement un mot de passe.

- Le mot de passe initial est `DBGARDEN_UI_PASSWORD` (`1234` par défaut avec Docker). Dans
  **Paramètres → User**, tu peux le changer (4 caractères au minimum) ; le nouveau mot de passe est
  enregistré **haché** dans `config.json` (conservé dans le volume `dbgarden_data` avec Docker)
  et remplace celui de l'environnement. Les sessions ouvertes avec l'ancien mot de passe doivent
  se reconnecter.
- La case **« Protéger l'application par un mot de passe »** (même onglet) permet de le
  désactiver : l'application démarre alors directement, sans page de connexion. Pour la
  réactiver il faut qu'un mot de passe existe.
- La session qui change le mot de passe reste ouverte ; les autres sessions doivent se
  reconnecter.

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

## Format des dates

Partout dans l'interface (formulaires, tableaux, infobulles, exports CSV et Excel), les dates se
saisissent et s'affichent en **`JJ-MM-AAAA`** (par exemple `31-12-2026`).

- Le champ accepte aussi `31/12/2026`, `31.12.2026` et l'ISO (`2026-12-31`) ; le calendrier
  flottant (icône à droite) remplit le champ.
- Dans le formulaire de série, la date de plantation accepte aussi une semaine : `S41` donne le
  lundi de la semaine 41.
- **Paramètres → Format des dates** : « Semaine (S41) » affiche les dates des listes et des
  calendriers sous forme de numéro de semaine, « Complète (31-12-2026) » affiche la date entière.
  Les champs de saisie restent toujours en `JJ-MM-AAAA`.

## État de la base

La barre sous le titre affiche un avertissement quand quelque chose ne va pas :

- **Aucune base sélectionnée** : indique l'emplacement du fichier dans
  [Paramètres → Général](07-parametres.md).
- **Lecture seule** : verrou activé, ou version de schéma différente de la version attendue
  (sécurité). Aucune écriture n'est possible tant que la base n'est pas conforme.
