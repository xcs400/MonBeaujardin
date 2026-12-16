# Hypothèses à confirmer — parcellaire

- **Rotation** : faute de formule publiée par DBGarden, le conflit est signalé sur la série la
  plus récente lorsque la même famille a été cultivée sur un emplacement lié moins de
  `family.interval` années civiles auparavant. Les séries de la même année sont comparées
  par date de plantation ; les dates égales ne sont pas considérées comme antérieures.
- **Saisons** : l'interface utilise quatre périodes fixes de trois mois (janvier–mars,
  avril–juin, juillet–septembre, octobre–décembre). Elles sont un état d'affichage, pas des
  données persistées dans SQLite.
- **Nommage libre** : un nom qui n'est ni entièrement numérique ni composé d'une ou deux
  lettres reçoit un espace puis un numéro (`Planche 1`, `Planche 2`, …).
- **Capacité inconnue** : une planche sans longueur connue est considérée sans limite pour
  la répartition ; sa surface reste inconnue plutôt que d'être ramenée à zéro.
