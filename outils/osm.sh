#!/bin/bash
# Lieux musulmans d'OpenStreetMap, zone par zone, par l'interface publique Overpass (une demande à la fois). osm.sh <dossier>
mkdir -p "$1"; cd "$1" || exit 1
C='[out:csv(::type,::id,::lat,::lon,name,"name:ar","name:fr","name:en","addr:street","addr:suburb","addr:city",building,access,disused,abandoned,amenity,office,religion,shop,historic,landuse,"addr:housenumber",phone,"contact:phone",website,"contact:website";false;"\t")][timeout:260][maxsize:900000000];'
S=https://overpass-api.de/api
# Le serveur est public et partagé : on attend son tour, et une zone déjà lue n'est pas redemandée.
f(){ [ -s "$1.tsv" ] && return
  for t in 1 2 3 4 5 6 7 8; do
    curl -s -m 290 -A "Rawda" --data-urlencode "data=$C(nwr[religion=muslim]($2);nwr[building=mosque]($2););out center;" "$S/interpreter" -o "$1.tmp"
    # Une réponse coupée finit au milieu d'une ligne ou par une remarque : elle est refusée.
    if [ -s "$1.tmp" ] && head -c 200 "$1.tmp" | grep -qE "^(node|way|relation)" && [ "$(tail -c 1 "$1.tmp" | xxd -p)" = 0a ]; then mv "$1.tmp" "$1.tsv"; echo "$1 $(wc -l < "$1.tsv")"; sleep 10; return; fi
    echo "$1, essai $t : $(sed 's/<[^>]*>/ /g' "$1.tmp" 2>/dev/null | tr -s ' \n' ' ' | tail -c 260)"; rm -f "$1.tmp"
    [ $t = 8 ] || sleep $((60 * t))
  done; echo "$1 : abandon"; exit 1; }
f ouest "-60,-180,75,-19"; f europe "35.9,-19,72,19"; f maghreb "20,-19,35.9,12"; f afrique_ouest "-40,-19,20,19"; f libye "20,12,35.9,25"; f europe_est "35.9,19,72,45"
f afrique_est "-40,19,20,55"; f orient "20,25,35.9,45"; f golfe "12,45,35.9,63"; f asie_centre "35.9,45,75,180"; f inde "-10,63,35.9,92.7"; f asie_est "-60,92.7,35.9,180"
