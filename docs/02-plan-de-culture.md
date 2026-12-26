# 2. Plan de culture

[Sommaire](index.md) · Précédent : [Démarrage](01-demarrage.md) · Suivant : [Calendrier des tâches](03-calendrier-des-taches.md)


*[Vue complète de la page](images/02-plan-complet.png)*

La page **Plan de culture** (raccourci 1) présente les séries sur un **calendrier annuel**,
avec leurs périodes de pépinière, de croissance et de récolte. Elle permet de créer, modifier,
dupliquer ou supprimer une série et d'ajouter des notes.

Trois sous-onglets : **Série** (le calendrier), **Tableur** et **Achat** (liste des courses).

## Sous-onglet « Série » : le calendrier annuel

![Sous-onglet Série — calendrier annuel](images/02-plan-serie.png)

Chaque série apparaît sur une ligne de calendrier, sous le nom de la culture et de la variété,
avec des filtres par année. Les barres distinguent la pépinière, la croissance et la récolte.

**Préremplissage d'une nouvelle série** : l'unité, le prix et le rendement reprennent la
dernière série connue de la même variété (la plus récente ayant prix et rendement, sinon
prix ou rendement), à défaut de la même espèce. Une valeur manquante n'est complétée que par
une série de la même unité (un rendement en kg/m ne se recopie jamais sur une série en g).
Une phrase sous le prix indique l'origine. Un champ modifié à la main n'est plus écrasé quand
on change de variété ; à la modification d'une série existante, rien n'est prérempli.

Le **calendrier et l'implantation** sont préremplis de la même façon : type (semis direct,
plant élevé, plant acheté), serre, jours en pépinière, jours jusqu'à récolte, fenêtre de
récolte, rangs, espacements, perte et graines par trou. On part de la série la plus récente
ayant jours, fenêtre et espacement renseignés. Si le type ou la serre est choisi à la main,
seules les séries du même type (ou mode) sont consultées : un semis direct ne prête jamais ses
durées à un plant. Les durées manquantes ne sont complétées que par une série de même type et
de même mode.

### Aide « calendrier de référence »

L'icône **?** du formulaire de série ouvre l'aide « calendrier de référence » : les lignes du
calendrier de l'espèce (étapes, fenêtres, durées, semaines et petit graphique ; voir
[Paramètres → Familles, espèces, variétés](07-parametres.md) pour l'édition de ce calendrier),
les données de semis et de germination, puis les prix de référence du marché : un prix bio au kg
par stade de cotation (médiane des variantes), avec le min–max, le nombre de variantes et la date
de cotation. Ces prix viennent de la dernière recherche enregistrée dans
[Paramètres → Prix du marché](07-parametres.md) : aucun accès au site n'a lieu à l'ouverture, et un
message l'indique quand la culture n'a pas encore de produit RNM associé ou de relevé.

Le bouton **Utiliser** applique la ligne choisie à la série en cours de saisie (rien n'est
enregistré avant « Enregistrer ») :

- la **date de plantation** devient le début de la fenêtre de l'étape (la prochaine occurrence ;
  l'année de la série quand on la modifie) ;
- le **type** suit l'étape (semis en pleine terre → semis direct, semis sous abri → mes plants
  avec la plantation décalée des jours de pépinière, mise en place des plants → mes plants si la
  série était en semis direct, plantation → inchangé) ;
- le **délai jusqu'à récolte** et la **fenêtre de récolte** sont calculés pour que le début et
  la fin de récolte de la série tombent exactement sur la fenêtre de la ligne. Une récolte qui
  tombe avant la plantation dans l'année (ail planté en octobre, récolté en juin) est placée
  l'année suivante.

Un message résume ce qui a été appliqué.

### Graphique du formulaire de série

Sous les dates calculées, un calendrier de 12 colonnes de mois montre en barres grises la
pépinière (mes plants), la culture (plantation → début de récolte) et la récolte de la série.
Sous le calendrier, en consultation, les **dates réelles** (semis, repiquage, plantation, début
et fin de récolte) des séries existantes de cette espèce, pour les comparer à
la théorie.

## Sous-onglet « Tableur »

![Sous-onglet Tableur](images/02-plan-tableur.png)

Les séries filtrées en tableau triable, exportable, éditable au clic.

## Sous-onglet « Achat » : la liste des courses

![Sous-onglet Achat — liste des courses](images/02-plan-achat.png)

**Achat** liste ce qu'il faut acheter pour une année, en trois tableaux regroupés par culture et
variété :

- **Plants à acheter** : séries « Plant acheté » (nombre de plants, à avoir à la plantation) ;
- **Graines — semis direct** : séries « Semis direct » (plants × graines par trou, à semer sur
  la planche) ;
- **Graines — semis en pépinière** : séries « Mes plants » (graines à semer en pépinière, perte
  comprise, avec le nombre de plants à produire).

Chaque ligne donne la quantité totale, le nombre de séries et, dans la colonne « À planter à »
(« À semer à » pour les graines), le détail « date : quantité » de chaque série. Pour les graines
s'ajoutent le PMG (en g pour 1000 graines) et la fourchette du poids total (quantité × PMG / 1000,
en g), d'après les fiches de semis du calendrier de référence ; ces deux colonnes restent vides si la
culture n'a pas de PMG connu. L'année proposée est celle du prochain achat ; la
case « Seulement à partir d'aujourd'hui » masque ce qui est déjà passé. Les quantités sont
celles du plan de culture, arrondies au supérieur (on n'achète pas 0,6 graine).
