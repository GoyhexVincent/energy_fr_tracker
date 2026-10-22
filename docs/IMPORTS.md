# Imports énergétiques par pays — faisabilité et choix retenus

La demande initiale était de connaître la répartition des imports français
(Russie, États-Unis, Émirats arabes unis, etc.). La réponse dépend fortement
du produit et de la fréquence demandée.

## 1. Électricité — faisable au quart d’heure

RTE publie dans éCO2mix les échanges physiques aux frontières :

```text
ech_comm_angleterre
ech_comm_espagne
ech_comm_italie
ech_comm_suisse
ech_comm_allemagne_belgique
ech_physiques (solde net)
```

Convention retenue : une valeur positive est un **import** vers la France.

Deux limites :

- l’Allemagne et la Belgique sont agrégées par RTE dans un même champ ;
- ce sont des **flux physiques**, pas des échanges commerciaux ou des contrats.

Le tracker stocke ces valeurs dans `energy.cross_border_flows` et affiche le
dernier point + la moyenne journalière par frontière.

## 2. Gaz naturel — faisable à l’année, pas au jour

La source retenue est **Eurostat** `nrg_ti_gas` (importations annuelles de gaz
naturel, produit `G3000`, unité `TJ_GCV`). Les données sont converties en TWh
et stockées par pays d’origine dans `energy.imports_annual`.

Exemple de lecture pour 2024 (dernière année disponible au moment de la v0.1) :

| Origine | Volume | Part |
|---|---:|---:|
| Norvège | ~193 TWh | ~40 % |
| États-Unis | ~100 TWh | ~21 % |
| Russie | ~86 TWh | ~18 % |
| Algérie | ~51 TWh | ~11 % |
| Autres | ~50 TWh | ~10 % |

Ce que la source ne permet pas :

- une fréquence quotidienne ou mensuelle ;
- de distinguer le gaz consommé en France de celui réexporté ;
- de suivre l’origine physique exacte d’une molécule (le gaz est fongible) ;
- de connaître les cargaisons de GNL avant leur déchargement.

Les flux physiques d’ENTSOG donnent des **points d’entrée** (Montoir, Fos,
Dunkerque, interconnexions) mais pas le pays d’origine. Le suivi des cargaisons
GNL (Kpler, Vortexa, ICIS) est commercial et coûteux.

## 3. Pétrole — faisable à l’année, pas au jour

La source retenue est **Eurostat** `nrg_ti_oil` :

- produit `O4000` : produits pétroliers totaux ;
- unité `THS_T` : milliers de tonnes, converties en Mt.

Exemple 2024 : environ 82 Mt de produits pétroliers importés, avec comme
premiers pays d’origine les États-Unis, l’Algérie, le Kazakhstan, le Nigeria,
l’Arabie saoudite, les Pays-Bas, la Belgique, l’Espagne et l’Irak.

Ce que la source ne permet pas :

- une fréquence quotidienne ;
- de suivre les cargaisons de brut ;
- de distinguer l’origine de la molécule dans un produit raffiné ou mélangé ;
- de connaître les flux de brut uniquement (il faudrait `O4100_TOT` et une
  analyse plus fine).

Le suivi quotidien des tankers et des cargaisons est un marché commercial
(Kpler, Vortexa, Signal Ocean, ICIS). Les douanes françaises publient des
statistiques mensuelles/annuelles, mais avec un décalage et des nomenclatures
différentes.

## 4. Décision d’architecture

| Question | Réponse dans le tracker |
|---|---|
| Répartition des imports d’électricité en temps réel | Oui, par frontière, quart d’heure |
| Répartition des imports de gaz par pays | Oui, annuelle, Eurostat |
| Répartition des imports de pétrole par pays | Oui, annuelle, Eurostat |
| Répartition quotidienne gaz/pétrole par pays | Non : pas de source ouverte fiable |
| Origine exacte des cargaisons GNL | Non : source commerciale |

Cette séparation est volontaire : mieux vaut afficher une donnée annuelle
honnête qu’un faux temps réel construit à partir de proxies fragiles.

## 5. Pour aller plus loin

Si une fréquence mensuelle ou quotidienne devient indispensable :

1. **Gaz** : combiner ENTSOG Transparency (flux aux points d’entrée), les
   stocks AGSI/GIE et les publications REMIT des opérateurs ;
2. **Pétrole** : acheter un flux de suivi de cargaisons (Kpler/Vortexa) ou
   utiliser les statistiques douanières mensuelles ;
3. **Électricité** : passer à ENTSO-E Transparency pour les échanges
   commerciaux et les prix par zone, avec un jeton API gratuit.
