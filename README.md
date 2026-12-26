# Mosquées — données ouvertes pour Rawda

Liste mondiale des mosquées, lisible sans Internet par l'application Rawda (روضة). Elle est refaite chaque mois, automatiquement.

- `v2/mosques.rmsq` : la liste (format décrit au début de `outils/construire.py`) ;
- `v2/mosques.json` : date, nombre de lieux, taille et empreinte SHA-256, vérifiées avant usage ;
- `v2/chiffres.json` : ce qui a été lu, écarté et gardé.

**Une mosquée manque ou a changé ?** Ajoutez-la sur [OpenStreetMap](https://www.openstreetmap.org) : elle arrivera ici le mois suivant.

La liste est incomplète et peut contenir des erreurs : ouverture et horaires sont à vérifier auprès de la mosquée.

## Récitateurs

Chaque lundi, `outils/recitateurs.py` vérifie que les récitateurs proposés par Rawda répondent encore : trois fichiers chacun, 1 Ko par fichier
(`recitateurs/adresses.tsv`). Aucun son n'est copié ici ; les récitations appartiennent à leurs auteurs et restent chez leurs éditeurs.

## Sources et licence

- © les contributeurs d'[OpenStreetMap](https://www.openstreetmap.org/copyright), Open Database License (ODbL) 1.0 ;
- [Overture Maps Foundation](https://docs.overturemaps.org/attribution/), thème *places* : CDLA Permissive 2.0 ; données Foursquare © Foursquare Labs, Inc., Apache 2.0, transformées ; AllThePlaces, CC0 1.0.

La liste est une base dérivée, distribuée sous [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) : réutilisation libre, avec ce crédit et aux mêmes conditions. Les outils (`outils/`) sont sous licence MIT.
