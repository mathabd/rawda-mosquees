"""Les récitateurs proposés par Rawda répondent-ils encore ? Trois fichiers par récitateur, 1 Ko chacun.

Usage : python outils/recitateurs.py recitateurs/adresses.tsv
Un fichier est bon si le serveur en donne le début et annonce la taille attendue. Trois essais espacés : une coupure d'un instant n'est pas
une panne. Code de sortie 1 si un récitateur ne va pas : GitHub prévient alors le propriétaire par e-mail.
"""
import sys
import time
import urllib.request

ESSAIS, ATTENTE_S, DELAI_S = 3, 20, 20


def essayer(adresse, taille):
    """None si le fichier va bien, sinon ce qui ne va pas."""
    demande = urllib.request.Request(adresse, headers={"User-Agent": "Rawda", "Range": "bytes=0-1023"})
    try:
        with urllib.request.urlopen(demande, timeout=DELAI_S) as r:
            annoncee = r.headers.get("Content-Range", "/").rsplit("/", 1)[-1] if r.status == 206 else r.headers.get("Content-Length")
            if not r.read(1024):
                return "réponse vide"
    except OSError as e:
        return str(e)[:80]
    return None if annoncee == taille else f"taille {annoncee}, attendue {taille}"


def main(liste):
    lignes = [l.rstrip("\n").split("\t") for l in open(liste, encoding="utf-8") if l.strip()]
    if len({l[0] for l in lignes}) < 10:
        sys.exit("Liste des récitateurs incomplète : contrôle impossible.")
    reste = {tuple(l): None for l in lignes}
    for essai in range(ESSAIS):
        if essai:
            time.sleep(ATTENTE_S)
        reste = {l: motif for l in reste if (motif := essayer(l[2], l[3]))}
        if not reste:
            break
    for (_, nom, adresse, _), motif in reste.items():
        print(f"EN PANNE  {nom} : {motif}\n          {adresse}")
    pannes = {l[0] for l in reste}
    print(f"{len({l[0] for l in lignes}) - len(pannes)} récitateur(s) sur {len({l[0] for l in lignes})} répondent.")
    return 1 if pannes else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
