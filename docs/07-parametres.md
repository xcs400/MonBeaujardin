# 7. Paramètres

[Sommaire](index.md) · Précédent : [Analyses](06-analyses.md)


La page **Paramètres** est organisée en 8 onglets (le dernier ouvert est mémorisé) :
**Général**, **Familles, espèces, variétés**, **Tâches**, **Unités**, **Plan des parcelles**,
**Prix du marché**, **Sauvegardes**, **User**.

Le plan des parcelles est décrit dans [Assolement](04-assolement.md) ; le mot de passe
(onglet **User**) dans la section [User](#user-mot-de-passe-et-protection) ci-dessous.

## Général : base de données et réglages

![Onglet Général](images/07-parametres-general.png)

L'onglet **Général** gère la base de données et deux réglages :

- **Base à utiliser** : une liste déroulante propose la base par défaut (`data/dbgarden.db`),
  la base courante et les fichiers `.db`/`.sqlite`/`.sqlite3` du dossier des imports
  (`imports/`). Seuls les fichiers reconnus comme bases DBGarden valides y figurent.
  Choisir une base la rend active ; le choix est mémorisé pour les prochains lancements.
- **Importer une base** : téléverse un fichier `.db`, `.sqlite` ou `.sqlite3` (100 Mo max) ;
  il est posé dans le dossier des imports sous un nom unique, puis se sélectionne dans la liste.
- **Copier la sélection dans `data/dbgarden.db`** : recopie la base choisie par-dessus la base
  par défaut (écrasement) pour la remettre au centre du dépôt.
- **Version du schéma** : affichée sous la liste (✓ si elle correspond à la version attendue).
  Une base d'une version antérieure est mise à jour automatiquement ; une base
  dont le schéma est différent ou inconnu passe en lecture seule par
  sécurité.
- **Verrou lecture seule** : bloque toute écriture dans la base (saisie, modifications,
  restauration) ; la lecture reste possible.
- **Format des dates** : « Semaine (S41) » ou « Complète (31-12-2026) ».

Ces réglages sont enregistrés dans `config.json` à la racine (conservé dans le volume Docker
`dbgarden_data`).

## Familles, espèces, variétés

![Onglet Familles, espèces, variétés, ligne Oignon sélectionnée](images/07-parametres-familles.png)

Un tableau unique des familles, espèces et variétés, avec le détail de la ligne sélectionnée
en dessous. Chaque colonne a son filtre.

- **Colonnes** : famille, espèce, variété, rotation (années), distances de plantation (cm),
  plants/m², **PMG** (poids de mille graines, en grammes).
- **Filtre** : la case en haut de l'onglet ne garde que les familles, espèces et variétés
  utilisées par au moins une série (toutes années confondues). Le choix est mémorisé.
- **Export Excel** : « Exporter vers Excel » produit le tableau complet (toutes familles,
  espèces, variétés).
- **Rotation** : l'intervalle en années se règle sur chaque famille ; il alimente les
  alertes de rotation de la page [Assolement](04-assolement.md).
- **Familles, espèces, variétés** : sous le tableau, les fiches de la sélection — créer,
  modifier, supprimer, marquer une variété « ★ par défaut » ou la fusionner dans une autre.

Sélectionner une ligne ouvre aussi, sous ces fiches, quatre sous-onglets.

### Calendrier (sous-onglet par défaut)

![Sous-onglet Calendrier, ligne Oignon sélectionnée](images/07-parametres-familles.png)

La carte affiche et permet de modifier les lignes du calendrier de référence de l'espèce
sélectionnée (étape, fenêtre de l'étape, fenêtre de récolte, « récolte tardive possible »,
variante). Les dates sont des jour-mois `JJ-MM` sans année ; « année suivante » reporte une
date sur l'année d'après.

- Sous chaque fenêtre, la **durée en jours** (bornes comprises) et les **semaines** de début
  et de fin sont recalculées en direct (`du 01-03 (S9) au 31-03 (S14) · 31 jours` ; les numéros
  de semaine sont ceux de l'année en cours).
- Un **petit graphique** par ligne montre les périodes en barres grises sur 12 colonnes (une
  par mois) ; une fenêtre qui passe le 31 décembre est dessinée en deux morceaux.
- Rien n'est écrit avant « Enregistrer » ; tout est validé d'abord, et le fichier conserve sa
  mise en forme d'origine. « Ajouter une ligne » permet aussi de créer le
  calendrier d'une espèce qui n'en a pas.
- **Séries existantes** : sous le calendrier, en consultation, les dates réelles des séries de
  cette espèce (semis, repiquage, plantation, début et fin de récolte), pour les comparer à la
  théorie.

### Semis

![Sous-onglet Semis, ligne Oignon sélectionnée](images/07-parametres-familles-semis.png)

La fiche de semis de la variété sélectionnée : **nom de catalogue** (celui du calendrier de
référence), variante, **PMG** (g), plants par gramme, distances (cm), et les densités —
semis direct (g/m²), précision (graines/m²), pépinière (g/m²) — ainsi que les plants/m².

- « **Ajouter une fiche** » crée une entrée de semis pour une variété qui n'en a pas ;
  « **Enregistrer les semis** » écrit dans le calendrier de référence.
- Le PMG alimente l'onglet [Achat](02-plan-de-culture.md) (préparation de la liste de
  graines).

### Germination

![Sous-onglet Germination, ligne Oignon sélectionnée](images/07-parametres-familles-germination.png)

La fiche de germination de la variété sélectionnée : **germination minimale** (%),
**longévité des graines** (années), **température de germination** (min / optimum / max, °C),
**jours de germination** (min/max) et **graines par gramme**. Le nom utilisé dans la source
est indiqué, et la source des données est citée en bas de la carte
(« **Enregistrer la germination** » écrit dans le calendrier de référence).

### Image

![Sous-onglet Image, espèce Oignon](images/07-parametres-familles-image.png)

Les images des variétés de l'espèce sélectionnée : chaque variété reçoit une
**proposition automatique** depuis le dossier `illustrations_potager` (ex. pour Oignon :
`oignon_jaunes.png`), remplaçable par « **Choisir l'image** » (fichier importé ou
téléchargement depuis une URL HTTPS publique). Les propositions et les choix manuels sont
stockés dans `data/variety_images.json`, sans changement de base de données.

Les fiches de ces quatre sous-onglets ne sont pas dans la base DBGarden : calendrier, semis et
germination vivent dans le fichier du calendrier de référence, les images dans
`variety_images.json` — tous inclus dans les sauvegardes complètes. Sous Docker, les
modifications sont conservées d'une mise à jour à l'autre.

L'aide « calendrier de référence » du [formulaire de série](02-plan-de-culture.md) affiche
ces mêmes informations et permet d'appliquer une ligne à une série.

## Tâches

![Onglet Tâches](images/07-parametres-taches.png)

Types de tâches et méthodes : deux listes de référence éditables (le type pilote les en-têtes
et icônes de la page [Calendrier des tâches](03-calendrier-des-taches.md)).

## Unités

![Onglet Unités](images/07-parametres-unites.png)

Unités éditables avec taux de conversion (ex. `1 = 0,3 kg`). Les analyses reconnaissent les
unités « g » et « kg ».

## Plan des parcelles

![Onglet Plan des parcelles](images/07-parametres-plan.png)

La géométrie du jardin se dessine ici, **année par année** : des **parcelles** (les grands
contours), leurs **planches** (sous-parcelles où poussent les séries) et les **allées** entre
elles. Le plan alimente les pages [Assolement](04-assolement.md) (placement des séries,
historique, vue des planches).

### Créer et modifier

- **Année** : les flèches (ou le champ) changent l'année affichée. Le plan d'une année
  **reprend celui de l'année précédente** tant qu'il n'est pas modifié (l'indication
  « Plan 2027 : reprend celui de 2026 » s'affiche alors) ; modifier un plan fige les années
  passées, pour que les séries déjà réalisées ne bougent pas.
- **Ajouter une parcelle** : un nom, une longueur et une largeur (en mètres). La parcelle
  apparaît avec son plan (titre : « Parcelle : L × W m — Surface : N m² ») ; sans dimensions,
  le message « Renseigne la longueur et la largeur de cette parcelle » s'affiche.
- Sur chaque parcelle : **Modifier** (nom, dimensions), **Ajouter une planche** (même
  formulaire), **Dupliquer vers une autre année**, **Supprimer la parcelle** (confirmation :
  les années précédentes ne changent pas).
- **Liste des sous-parcelles** : chaque planche y figure avec ses dimensions
  (« Nom — L × W m »), modifiable ou supprimable.

### Dessiner dans le plan

Le dessin de chaque parcelle est éditable directement à la souris, sur une grille de 5 cm
(les planches s'y alignent) :

- **Cliquer** un élément pour le sélectionner ; **glisser** pour le déplacer. Les champs
  X / Y donnent sa position au centimètre ; **Longueur / Largeur** ne concernent que les
  allées (les dimensions d'une planche viennent de sa fiche).
- **+ Ajouter une allée** : un rectangle gris posé en haut de la parcelle ; sa **poignée**
  en coin le redimensionne.
- **Tourner la planche** (sélection) : rotation à 90° ; **Copier l'allée / Coller**
  (aussi Ctrl+C / Ctrl+V) ; **Supprimer l'allée** ; **Zoom − / +**.
- Un élément qui **sort de la parcelle ou en chevauche un autre** est entouré d'un liseré
  rouge : le plan reste enregistrable, mais le conflit est visible.
- Tout est **sauvegardé automatiquement** au fil des manipulations (« Plan enregistré »).

### Dupliquer vers une autre année

Le bouton de chaque parcelle copie la parcelle, ses planches et leurs allées
(dimensions, positions, orientation) vers l'année choisie. La fenêtre **montre d'abord ce qui
va se passer** : ce qui sera ajouté ou remplacé, et un avertissement si des planches de
l'année de destination n'existent pas dans la source (elles sont retirées, et les séries qui
y étaient placées redeviennent « à placer »). Les autres parcelles de l'année cible ne sont
pas touchées. Les emplacements **gardent leur identité** d'une année sur l'autre (nom,
historique des séries) : seule la géométrie est copiée. Désactivé en lecture seule.

### Vue d'ensemble

Sous les parcelles, la vue d'ensemble les dessine **toutes à la même échelle** :
glisser chaque parcelle pour la placer par rapport aux autres. Les planches et allées
synchronisées avec l'éditeur s'y retrouvent en miniatures.

Le placement des séries sur ces planches se fait depuis la page
[Assolement → Parcellaire](04-assolement.md).

## Prix du marché (RNM FranceAgriMer)

![Onglet Prix du marché](images/07-parametres-prix.png)

L'onglet compare les prix de vente saisis dans DBGarden (champ « prix moyen » des plantations)
aux cotations **bio** du RNM FranceAgriMer (<https://rnm.franceagrimer.fr>). Chaque culture est
associée à un ou plusieurs produits RNM (code `M3027` ou nom) ; après modification, « Enregistrer
la correspondance » sauve les choix, puis « Actualiser les prix du marché » lit les pages, une par
produit, avec une barre de progression.

**Options de calcul** : « Par kg (unité de base) » ou « Par unité de la plantation (ex. par g) » —
si une culture est saisie en grammes avec un prix de 3, c'est presque sûrement 3 €/kg : garde
alors « par kg ». Le curseur **« Écart toléré (%) »** règle le seuil de la suggestion (au-delà, une
flèche invite à relever ou baisser le prix).

- Résultat : prix de référence (médiane des variantes bio vendues au kg, au stade choisi :
  expédition, grossistes…), écart en € et en %, et une suggestion selon l'écart toléré. Le
  détail par légume permet d'exclure des variantes, d'afficher le conventionnel et de charger
  l'historique sur 12 mois. Une culture dont les cotations sont connues mais qui n'a aucun prix
  saisi apparaît sur une ligne sans variété.
- La dernière recherche est enregistrée dans `data/rnm_derniere_recherche.json` (volume
  `dbgarden_data` avec Docker) : l'onglet s'ouvre avec ces cotations, sans accéder au site, et
  indique la date du relevé. Si une actualisation échoue, le relevé précédent est conservé.
- Toutes les cultures de l'application figurent dans la correspondance. Chaque liste propose :
  les produits qui ressemblent à la culture en premier, puis **tout le catalogue des fruits et
  légumes du RNM** (produits déjà lus et catalogue de référence — ail, betterave-rouge, carotte,
  fraise, melon, oignon…). Le champ se filtre en tapant les premières lettres ; un code ou un nom saisi
  librement rejoint la liste dès sa première lecture. Une culture peut avoir plusieurs
  produits (courge : butternut et potimarron, par exemple) ; la correspondance est conservée
  même si un produit n'a plus de prix.
- Le nom du produit RNM peut différer de celui de la culture : « Betterave » correspond au produit
  « betterave-rouge », « Chou pommé » à « chou ». En cas de doute, le site RNM liste tous les
  produits (<https://rnm.franceagrimer.fr/prix?FRUITS-ET-LEGUMES>).
- Seuls les prix au kg sont comparés (pas les prix à la pièce ou à la botte).

**Modifier un prix** : un clic sur une ligne du tableau de comparaison ouvre un dialogue qui montre le
prix actuel et celui du marché ; « Appliquer le prix du marché » le recopie dans le champ,
qu'on peut aussi saisir librement. On choisit d'appliquer le prix à **toutes les séries** de
la variété ou à celles d'**une année** (année de la date de plantation). Le prix est
enregistré dans le champ « Prix moyen » de chaque série (il n'existe pas de prix par variété
dans la base), reconverti dans l'unité de la série : avec l'option « par unité de la
plantation », un prix en g vaut le prix au kg ÷ 1000. Seules les séries vendues au kg ou au g
sont concernées. Une sauvegarde de la base est faite avant la première écriture.

**Exporter la comparaison (Excel)** : le bouton télécharge le tableau de comparaison (prix
saisis, prix du marché, écarts, suggestions) sous la forme d'un classeur `.xlsx`.

## Sauvegardes

![Onglet Sauvegardes](images/07-parametres-sauvegardes.png)

Deux niveaux de sauvegarde : la **base seule** (automatique) et la **sauvegarde complète**
(base + fichiers, manuelle).

### Sauvegardes de la base seule

- Une copie de la base (copie cohérente via l'API SQLite, base lisible même pendant une
  écriture) est faite automatiquement avant la première écriture de chaque session : chaque
  session de travail commence donc par une sauvegarde. Le bouton **« Sauvegarder
  maintenant »** en crée une à la demande.
- Les fichiers sont posés dans le dossier `backups/` (variable `DBGARDEN_BACKUP_DIR`) sous
  la forme `<base>-AAAAMMJJ-HHMMSS-<marque>.db` (marque `avant-ecriture` ou `manuelle`).
  Les 15 plus récentes sont conservées ; les anciennes sont supprimées.
- La liste (date, nom, taille) offre un bouton de téléchargement pour chaque sauvegarde.

### Sauvegarde complète

**« Créer et télécharger la sauvegarde »** crée un seul zip qui contient la base de données
et tout ce qui est stocké en dehors d'elle :

| Contenu | Fichiers |
|---|---|
| Base de données (case « Inclure la base de données ») | copie cohérente de la base |
| Calendrier de référence | `plants_de_reference.json` |
| Correspondances | `variety_images.json` (images des variétés), `rnm_mapping.json` (prix du marché) |
| Illustrations des variétés | le dossier `illustrations_potager/` |
| Réglages d'affichage | format des dates, fournisseur |

Le mot de passe, le secret de session et le chemin de la base ne sont jamais inclus : ils
sont propres à chaque installation. Le zip est téléchargé et aussi gardé dans le dossier des
sauvegardes sous la forme `sauvegarde-complete-AAAAMMJJ-HHMMSS.zip` (les 5 plus récentes,
ainsi que les 5 dernières sauvegardes de sécurité, sont conservées) ; la liste de l'écran
donne la date, le nom, la taille et un bouton de téléchargement et de restauration pour
chacune.

### Restaurer

On restaure depuis la liste (icône de restauration) ou en téléversant un zip quelconque.
L'application le vérifie d'abord, puis demande quelles catégories restaurer : on peut ne
recharger que le calendrier et les illustrations sans toucher à la base. Un résumé liste ce
qui a été restauré et les fichiers éventuellement ignorés.

- **Vérification** (rien n'est écrit avant qu'elle passe) : le zip doit être lisible et
  contenir un `manifest.json` signé MonBeaujardin (une sauvegarde d'une version plus récente
  est refusée) ; chaque fichier est contrôlé par sa taille et son empreinte SHA-256,
  seuls les noms attendus sont acceptés (aucun chemin ne peut sortir de son dossier), les JSON
  doivent être lisibles et cohérents, les images reconnues, et le tout est limité à 5 000
  fichiers / 600 Mo décompressé. Tout zip altéré, incomplet ou fabriqué est refusé avec le
  motif en clair.
- Avant toute restauration, l'état actuel est sauvegardé dans `avant-restauration-….zip` :
  une restauration se défait. Si cette sauvegarde de sécurité échoue, rien n'est restauré.
- Calendrier et correspondances : les fichiers sont remplacés (écriture atomique ; le
  calendrier est rechargé immédiatement). Illustrations : ajoutées ou remplacées, jamais
  supprimées. Réglages : appliqués (seuls les réglages connus et plausibles sont repris).
- Base de données (décochée par défaut, sauf s'il n'y en a aucune) : la copie restaurée est
  posée dans le dossier des imports sous un nom du type
  `<base>-restauree-AAAAMMJJ-HHMMSS.db`, vérifiée comme base DBGarden, puis devient la base
  active ; la base précédente reste intacte sur le disque. Le verrou lecture seule désactive
  la restauration.
- Les zip téléversés puis abandonnés (fenêtre fermée, navigateur quitté) sont supprimés
  automatiquement au bout d'une heure.

Sous Docker, les sauvegardes sont conservées dans le volume des données (`/data`).

## User : mot de passe et protection

![Onglet User — mot de passe et protection](images/07-parametres-user.png)

L'application est mono-utilisateur : il n'y a pas de nom d'utilisateur, seulement un
mot de passe.

- Le mot de passe initial est la valeur de `DBGARDEN_UI_PASSWORD` (`1234` par défaut avec
  Docker). Il se change dans cet onglet (4 caractères au minimum) : le nouveau mot de passe
  est enregistré haché dans `config.json` (conservé dans le volume `dbgarden_data` avec
  Docker) et remplace celui de l'environnement.
- La case **« Protéger l'application par un mot de passe »** permet de désactiver la
  protection : l'application démarre alors directement, sans page de connexion. Pour la
  réactiver, il faut qu'un mot de passe existe.
- La session qui change le mot de passe reste ouverte ; les autres sessions ouvertes avec
  l'ancien mot de passe doivent se reconnecter.
