# 4. Assolement (parcellaire)

[Sommaire](index.md) · Précédent : [Calendrier des tâches](03-calendrier-des-taches.md) · Suivant : [Récoltes](05-recoltes.md)

![Page Assolement (parcellaire)](images/04-parcellaire.png)

*[Vue complète de la page](images/04-parcellaire-complet.png)*

L'entrée **Assolement** du menu (raccourci 3) présente trois onglets : **Parcellaire**,
**Assolement** (historique) et **Vue**.

## Onglet « Parcellaire »

![Onglet Parcellaire](images/04-assolement-parcellaire.png)

L'arbre des emplacements, les séries de chaque saison, les séries restant à placer, ainsi que
l'historique et les alertes de capacité et de rotation.

- Une série peut être répartie sur un **groupe de planches** ou sur les **emplacements
  suivants**.
- Le **mode édition** permet d'ajouter, modifier, déplacer, dupliquer et supprimer des
  emplacements. Le nommage automatique suit le style choisi : numérique (3 → 3, 4, 5…), 1 ou
  2 lettres (SA → SA, SB, SC…), libre (un numéro est ajouté : « Planche 1 », « Planche 2 »…).
- Les **saisons** sont quatre périodes fixes de trois mois (janvier–mars, avril–juin,
  juillet–septembre, octobre–décembre) ; c'est un état d'affichage, pas des données
  persistées.
- **Conflit de rotation** : signalé sur la série la plus récente lorsque la même famille a été
  cultivée sur un emplacement lié trop récemment (moins d'années que l'intervalle de rotation de
  la famille). L'intervalle par famille se règle dans
  [Paramètres → Familles](07-parametres.md).
- Une planche sans longueur connue est considérée **sans limite** pour la répartition ; sa
  surface reste inconnue.

## Onglet « Assolement » (historique)

![Onglet Assolement — historique](images/04-assolement-historique.png)

L'historique des cultures par planche et par année : quelles familles ont occupé chaque
emplacement, pour vérifier les rotations sur la durée.

## Onglet « Vue »

![Onglet Vue — vue des planches](images/04-assolement-vue.png)

Une vue visuelle des planches avec les séries en place (positionnement des plantations sur les
planches, avec repérage des conflits éventuels).

## Plan des parcelles (Paramètres)

La géométrie des parcelles se dessine dans **Paramètres → Plan des parcelles** : parcelles,
sous-parcelles (planches) et allées, année par année, puis une **vue d'ensemble** qui place les
parcelles les unes par rapport aux autres.

- Le plan d'une année reprend celui de la précédente tant qu'il n'est pas modifié ; modifier un
  plan fige les années passées pour que les séries déjà faites ne changent pas.
- **Dupliquer vers une autre année** : le bouton de chaque parcelle copie la parcelle, ses
  sous-parcelles et leurs allées (dimensions, positions, orientation, place dans la vue
  d'ensemble) du plan affiché vers l'année choisie. **Si la parcelle existe déjà cette année-là,
  elle est remplacée.** La fenêtre montre d'abord ce qui va se passer : ce qui est ajouté ou
  remplacé, et un avertissement si des sous-parcelles du plan de destination n'existent pas
  dans la source (elles en sont retirées, et les séries de cette période qui y étaient placées
  redeviennent « à placer »). Les autres parcelles de l'année de destination ne sont pas
  touchées. Les emplacements gardent leur identité d'une année à l'autre (nom, historique des
  séries) : seule leur géométrie est copiée. Désactivé en lecture seule.
- **Vue d'ensemble** : elle montre les planches et les allées de chaque parcelle dès
  l'ouverture.

