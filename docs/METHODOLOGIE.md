# Méthodologie

## Prix à la pompe

- Source : fichier XML officiel `prix-carburants.gouv.fr` (DGCCRF).
- Le flux quotidien contient les prix de la veille (J-1). Les archives
  annuelles contiennent l’historique des changements par station.
- Pour chaque station et chaque jour, on reporte le dernier prix connu
  (maximum 30 jours), puis on calcule la **médiane** des stations.
- Une station compte pour une voix : les volumes vendus par station ne sont pas
  publics, donc aucune pondération par les volumes n’est possible.
- `essence` = E10 si disponible, sinon SP95. Ce choix évite de mélanger SP95,
  SP98 et E10 dans une même série.
- Le nombre de stations, les quartiles et les bornes sont conservés pour audit.

## Fioul domestique

- Source : Fioulmarket, prix commerciaux indicatifs pour les particuliers.
- La courbe publique fournit une série **hebdomadaire** sur douze mois.
- Le prix du jour est relevé sur la page nationale et sur la page du
  Val-de-Marne.
- Le dashboard privilégie le point quotidien ; à défaut, il affiche le point
  hebdomadaire.
- Ce n’est pas un indice officiel : les prix peuvent varier selon le volume,
  le département, le délai de livraison et les promotions.

## Électricité day-ahead

- Source : Energy-Charts (Bundesnetzagentur / SMARD), zone `FR`.
- Les prix horaires sont moyennés sur le jour civil `Europe/Paris`.
- Il s’agit du prix spot day-ahead, pas du prix payé par le consommateur final.

## Pétrole et gaz

- Brent et WTI : dernier contrat à terme, Yahoo Finance, USD/baril.
- TTF : dernier contrat à terme, Yahoo Finance, EUR/MWh.
- Henry Hub : dernier contrat à terme, USD/MMBtu.
- Le roulement de contrat peut créer un saut ponctuel : ce n’est pas une série
  de rendements continus.
- Le graphique compare les trois marchés en **base 100** sur la période, car
  leurs unités ne sont pas comparables.

## Mix électrique

- Source : RTE éCO2mix, télémesures au quart d’heure.
- Les puissances sont des MW moyens sur le pas de temps.
- Agrégat journalier : `MW × 0,25 h / 1000 = GWh`.
- Les filières sont : nucléaire, gaz, charbon, fioul, hydraulique, éolien,
  solaire, bioénergies.
- Le pompage et les batteries sont stockés séparément (valeurs négatives en
  charge).
- Les échanges sont des flux physiques par frontière ; l’Allemagne et la
  Belgique sont agrégées par RTE.

## Parc nucléaire

Le référentiel EDF contient 18 centrales et 57 tranches en service, pour
environ 63,3 GW.

Le nombre de réacteurs **effectivement couplés** à un instant donné n’est pas
publié dans éCO2mix. Le dashboard affiche donc :

- le nombre de centrales et de tranches du parc en service ;
- la puissance nucléaire observée ;
- le taux de charge `production observée / capacité du parc`.

Une estimation fiable du nombre de tranches à l’arrêt nécessiterait les
publications unitaires EDF/REMIT ou une source commerciale.

## Bourse

- Yahoo Finance, cours ajustés (dividendes et splits).
- Les performances sont comparées en base 100 sur la période sélectionnée.
- Les devises locales sont conservées : Shell et BP en pence (GBp), Equinor en
  NOK, Ørsted en DKK.
- EDF a été retiré de la cote en juin 2023 : aucune série actuelle n’est
  disponible. EDF reste présent dans le référentiel avec `is_listed = false`.

## Imports

Voir [`IMPORTS.md`](IMPORTS.md). Électricité au quart d’heure par frontière ;
gaz et pétrole annuels par pays (Eurostat).

## Fraîcheur

`scripts/verify_freshness.py` vérifie :

- la présence de chaque famille de données ;
- l’âge des prix à la pompe (seuil 5 jours) ;
- l’âge du fioul (seuil 10 jours) ;
- l’âge des marchés et des actions (seuil 7 jours) ;
- l’âge du mix électrique (seuil 2 jours) ;
- la présence d’au moins une année d’imports.

Les seuils sont surchargeables par variables d’environnement.
