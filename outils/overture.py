#!/usr/bin/env python3
"""Mosquées d'Overture Maps, dernière édition : overture.py <sortie.tsv>. Seules les colonnes utiles sont lues sur le stockage public."""
import csv, re, sys, urllib.request
import duckdb

SEAU = "https://overturemaps-us-west-2.s3.amazonaws.com/?list-type=2&delimiter=/&prefix=release/"
edition = sorted(re.findall(r"<Prefix>release/([0-9.\-]+)/</Prefix>", urllib.request.urlopen(SEAU, timeout=60).read().decode()))[-1]
c = duckdb.connect()
c.execute("install httpfs; load httpfs; set s3_region='us-west-2'; set preserve_insertion_order=false")
lignes = c.execute(f"""select id, names.primary, confidence, bbox.ymin, bbox.xmin, addresses[1].freeform, addresses[1].locality, addresses[1].country, phones[1], websites[1]
    from read_parquet('s3://overturemaps-us-west-2/release/{edition}/theme=places/type=place/*')
    where taxonomy.primary = 'muslim_place_of_worship' and coalesce(operating_status, 'open') = 'open'""").fetchall()
with open(sys.argv[1], "w", encoding="utf-8", newline="") as f:
    s = csv.writer(f, delimiter="\t", quoting=csv.QUOTE_NONE, escapechar=None, quotechar=None)
    for l in sorted(lignes):
        s.writerow([" ".join(str(x if x is not None else "").split()) for x in l])
print("Overture", edition, len(lignes))
