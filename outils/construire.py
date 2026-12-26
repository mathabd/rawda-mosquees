#!/usr/bin/env python3
"""Construit la liste des mosquées de Rawda à partir de deux bases ouvertes, OpenStreetMap et Overture Maps.

  construire.py --osm DOSSIER --overture FICHIER.tsv --sortie v2 --date AAAA-MM-JJ

OpenStreetMap dit où sont les mosquées ; Overture complète (nom, adresse, téléphone, site) et ajoute les lieux sûrs qui manquent.
Rien n'est deviné : ce que les sources ne disent pas reste vide, et une information douteuse est écartée.

Format 2 (petit-boutiste) :
  en-tête : "RMSQ" u16 version(2), u16 nCases, u32 nLieux, u8 longueur + date
  cases   : nCases x { u16 clé = (floor(lat) + 90) * 360 + floor(lon) + 180, u32 début }, triées, puis u32 fin ; débuts depuis le premier bloc
  bloc    : « deflate » brut, une colonne après l'autre (elles se compressent bien mieux ainsi) : u16 nombre ; latitudes croissantes, en écarts
            de 7 bits par octet (128 = la suite vient) ; octets bas des longitudes ; octets hauts ; drapeaux (1 nom, 2 arabe, 4 français,
            8 anglais, 16 quartier ou rue, 32 adresse, 64 téléphone, 128 site) ; puis les textes présents, lieu par lieu : u8 longueur + UTF-8.
            Positions en 1/8192 de degré dans la case.
"""
import argparse, collections, hashlib, itertools, json, math, re, shutil, struct, subprocess, sys, unicodedata, zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

COLONNES = "type id lat lon name name:ar name:fr name:en addr:street addr:suburb addr:city building access disused abandoned amenity office religion shop historic landuse addr:housenumber phone contact:phone website contact:website".split()
SUR, TRES_SUR = 0.6, 0.9  # confiance donnée par Overture : pour compléter un lieu connu ; pour ajouter un lieu, ou donner un téléphone ou un site
MOSQUEE = re.compile(r"mosq|masjid|mesjid|masjed|masgid|musall?a|mushol|musoll|surau|langgar|cami|xhami|d[zž]amij|moschee|moskee|mezquita|moschea|moské|moske|мечеть|мәчет|мешіт|мешит|მეჩეთ|мэчэт|jame|juma|islam|مسجد|جامع|مصل|مسجِد|মসজিদ|মসজিদ|मस्जिद|মাসজিদ|清真寺|มัสยิด|מסגד|τζαμί", re.I)
AUTRE = re.compile(r"ضريح|مقام |مزار|قبة |زاوية|حسينية|إمامبارگاہ|امام ?بارگاہ|امامباڑہ|امامزاده|حسینیه|درگاه|درگاہ|مقبرة|مقبره|marabout|mausol|zaou?[iï]|szauia|zawi[ay]|zawiy|مدرسة|مدرسه|m[ée]dersa|madras|medres|school|[ée]cole|shrine|dargah|darg[aā]h|mazar|tomb|t[uü]rbe|tekke|imam ?bar|imam ?bargah|imamzade|hus+ain?iy|jama[' ]?a?t? ?khana|cemev|cimeti|cemetery|makam |মাজার|দরগা|мавзолей", re.I)
SAINT = re.compile(r"^(sidi|lalla|moulay|سيدي|لالة|لالا|مولاي)\b", re.I)
MOT_SUR = re.compile(r"mosqu|mosk|masjid|mesjid|masjed|musall?a|mushol|surau|cami[i ]|cami$|moschee|mezquita|moschea|мечеть|مسجد|جامع |جامع$|清真寺|มัสยิด|salle de pri|prayer (room|hall)", re.I)
MUSULMAN = re.compile(r"musulm|muslim|moslem|islami|إسلامي|اسلامي", re.I)
PAS_MOSQUEE = re.compile(r"\b(eid|idgah|eidgah)\b|العيد|عیدگاه|عيدگاہ|عیدگاہ|school|[ée]cole|colleg|universi|academ|madras|medres|m[ée]dersa|bank|banque|cimeti|cemet|hospital|h[ôo]pital|rsud|магазин|shop|conseil|council|youth|jugend|darbar|jama[' ]?a?t ?khan|imam ?bar|دفتر|دربار|تکیه|صحن|گلزار|музей|müzesi|медресе|madarsa|madrsa|janaza|maqbara|majar|khankha|maison individuelle|makham|maqam|ashram|house|هیئت|آرامگاه|زینبیه|تعزیه|ماتم|مدرس|دانشگاه|حوزه|مكتب|مقبر|مغتسل", re.I)
PAS_OUVERTE = re.compile(r"under construction|en construction|en travaux|in aanbouw|\bformer\b|\bdemolished\b|\bruins?\b|السابق|سابقا|قيد الإنشاء|تحت الإنشاء|در دست احداث|در حال ساخت|مهدم", re.I)
PAS = 8192  # une case d'un degré est divisée en 8192 : environ 14 m, bien assez pour ouvrir la carte au bon endroit
GENERIQUE = {"mosquée", "mosquee", "mosque", "masjid", "mesjid", "cami", "camii", "camii", "مسجد", "المسجد", "جامع", "moschee", "moskee", "mezquita", "moschea", "musholla", "mushola", "musalla", "salle de prière", "мечеть", "xhamia", "džamija", "مسجد جامع", "mosque prayer hall", "prayer room", "مصلى"}
L, A, S = r"[^\u0600-\u06FF]*[A-Za-zÀ-ɏ]{3}[^\u0600-\u06FF]*", r"[\u0600-\u06FF][\u0600-\u06FF\s\d]*[\u0600-\u06FF]", r"[\s\-–/|,(]*"
DEUX = re.compile(f"^(?:({L}?){S}({A})[)]?|({A}){S}({L}))$")
LIANTS = "\u200c\u200d"  # signes invisibles nécessaires à l'écriture (persan, ourdou, bengali)


def propre(texte):
    """Une ligne, sans signe invisible, 60 octets au plus sans couper un mot (« … » dit que la fin manque)."""
    texte = unicodedata.normalize("NFC", texte or "")
    texte = "".join(" " if unicodedata.category(c) in ("Cc", "Zs", "Zl", "Zp") else c for c in texte if c in LIANTS or unicodedata.category(c) not in ("Cf", "Cs", "Co", "Cn", "So"))
    texte = " ".join(texte.split(";")[0].split()).strip(" -–,،.")
    if len(texte.encode()) <= 80:
        return texte
    mots = texte.split(" ")
    while len(mots) > 1 and len(" ".join(mots).encode()) > 77:
        mots.pop()
    texte = " ".join(mots)
    return texte + "…" if len(texte.encode()) <= 77 else ""


def nom(texte):
    texte = propre(texte)
    return "" if texte.casefold() in GENERIQUE or not any(c.isalpha() for c in texte) or "http" in texte else texte


def metres(a, b):
    return 111_195 * math.hypot(a[0] - b[0], (a[1] - b[1]) * math.cos(math.radians(a[0])))


def complement_retenu(r):
    """Un bâtiment dessiné comme mosquée, un lieu nommé « mosquée », ou une association musulmane, sous le nom que la source lui donne."""
    if r["religion"] not in ("", "muslim") or r["shop"] or r["amenity"] not in ("", "community_centre", "social_centre"):
        return False
    if r["landuse"] not in ("", "religious") or r["historic"] not in ("", "mosque", "building", "yes"):
        return False
    tous = " | ".join(r[k] for k in ("name", "name:ar", "name:fr", "name:en"))
    if PAS_MOSQUEE.search(tous) or AUTRE.search(tous) and not MOT_SUR.search(tous):
        return False
    if r["building"] == "mosque" or MOT_SUR.search(tous):
        return r["office"] in ("", "association", "religion")
    return bool(MUSULMAN.search(tous)) and (r["office"] == "association" or r["amenity"] != "")


def adresse(numero, rue, ville):
    rue, ville = propre(rue), propre(ville)
    if not any(c.isalpha() for c in rue):
        return ""
    if numero and re.fullmatch(r"\d{1,4} ?[A-Za-z]{0,3}", numero) and not rue.startswith(numero):
        rue = f"{numero} {rue}"
    return propre(f"{rue}, {ville}" if ville and ville.casefold() not in rue.casefold() else rue)


def telephone(texte):
    """Un seul numéro, au format international : sans indicatif, il ne serait juste que dans son pays."""
    n = re.sub(r"[^\d+]", "", re.split(r"[;,/]", texte or "")[0]).replace("(0)", "")
    n = "+" + n[2:] if n.startswith("00") else n
    return n if re.fullmatch(r"\+[1-9]\d{7,14}", n) else ""


def site(texte):
    """Une adresse web ordinaire ; ni collecte d'argent, ni adresse trop longue."""
    t = (texte or "").split(";")[0].strip()
    t = t if re.match(r"https?://", t, re.I) else "https://" + t if re.match(r"[\w-]+(\.[\w-]+)+(/|$)", t) else ""
    return "" if not t or len(t.encode()) > 120 or re.search(r"[\s<>\"'\\]|@|cotizup|leetchi|gofundme|helloasso|launchgood|paypal|donat|bit\.ly|tinyurl|list-manage|/click", t, re.I) else t


def lire(dossier, compte):
    """Les lieux sûrs (« lieu de culte »), puis le complément."""
    surs, complement, vus = [], [], set()
    for fichier in sorted(Path(dossier).glob("*.tsv")):
        for ligne in fichier.read_text("utf-8", "replace").split("\n"):
            champs = ligne.split("\t")
            if len(champs) != len(COLONNES):
                compte["ligne illisible"] += bool(ligne)
                continue
            r = dict(zip(COLONNES, champs))
            if (r["type"], r["id"]) in vus:
                continue
            vus.add((r["type"], r["id"]))
            culte = r["amenity"] == "place_of_worship" and r["religion"] == "muslim"
            if not culte and not complement_retenu(r):
                compte["complément écarté"] += 1
                continue
            compte["lus"] += 1
            if r["disused"] not in ("", "no") or r["abandoned"] not in ("", "no") or r["access"] in ("no", "private"):
                compte["fermé ou privé"] += 1
                continue
            tous = " | ".join(r[k] for k in ("name", "name:ar", "name:fr", "name:en"))
            if PAS_OUVERTE.search(tous):
                compte["en travaux ou disparue"] += 1
                continue
            if not MOSQUEE.search(tous) and r["building"] != "mosque" and (AUTRE.search(tous) or any(SAINT.match(r[k].strip()) for k in ("name", "name:ar", "name:fr", "name:en"))):
                compte["autre lieu qu'une mosquée"] += 1
                continue
            try:
                lat, lon = float(r["lat"]), (float(r["lon"]) + 180) % 360 - 180
            except ValueError:
                compte["ligne illisible"] += 1
                continue
            base, ar, fr, en = (nom(r[k]) for k in ("name", "name:ar", "name:fr", "name:en"))
            lieu = propre(r["addr:suburb"]) or propre(r["addr:street"])
            # « Mosquée X مسجد س » : chaque écriture rejoint sa langue, sauf si la source la donne déjà à part.
            if deux := DEUX.match(base):
                latin, arabe = (nom(t.strip(" ()")) for t in ((deux[1], deux[2]) if deux[1] else (deux[4], deux[3])))
                if latin and arabe:
                    base, ar = latin, ar or arabe
            # Un nom déjà lisible dans son écriture n'est pas répété.
            if ar == base: ar = ""
            if fr == base: fr = ""
            if en in (base, fr): en = "" if en == base else en
            textes = [base, ar, fr, en, lieu if any(c.isalpha() for c in lieu) else "", adresse(r["addr:housenumber"], r["addr:street"], r["addr:city"]) if r["addr:housenumber"] or r["addr:city"] else "",
                      telephone(r["phone"] or r["contact:phone"]), site(r["website"] or r["contact:website"])]
            (surs if culte else complement).append(((lat, lon), textes))
    return surs, complement


def mots(textes):
    """Ce qui distingue un nom : sans « mosquée », sans accents."""
    plat = "".join(c for c in unicodedata.normalize("NFKD", " ".join(textes).casefold()) if not unicodedata.combining(c))
    return {m for m in re.findall(r"[^\W\d_]{3,}", plat) if m not in MOTS_COMMUNS}


MOTS_COMMUNS = set("mosquee mosque masjid mesjid mosquée moschee moskee mezquita moschea cami camii jami jame jamia islamic islamique islamisch center centre centrum association culturelle cultuelle musulmane des les the and der grande musholla mushola musalla surau مسجد جامع المسجد الجامع مصلى".split())


def croiser(lieux, fichier, compte):
    """Overture complète le lieu d'OpenStreetMap où il se trouve ; loin de tout, il n'est ajouté que s'il est très sûr."""
    grille = collections.defaultdict(list)
    for i, (p, _) in enumerate(lieux):
        grille[round(p[0] * 250), round(p[1] * 250)].append(i)
    pris, ajouts = set(), []
    lignes = [l.split("\t") for l in Path(fichier).read_text("utf-8").split("\n") if l]
    for _, nom_o, conf, lat, lon, rue, ville, _, tel, web in sorted(lignes, key=lambda l: (-float(l[2]), l[0])):
        conf, p = float(conf), (float(lat), float(lon))
        titre = nom(nom_o)
        if conf < SUR or PAS_MOSQUEE.search(nom_o) or PAS_OUVERTE.search(nom_o) or AUTRE.search(nom_o) and not MOT_SUR.search(nom_o):
            compte["Overture écarté"] += 1
            continue
        case, portee = (round(p[0] * 250), round(p[1] * 250)), 1 + int(1 / max(0.2, math.cos(math.radians(p[0]))))
        proches = sorted((metres(p, lieux[i][0]), i) for a in (-1, 0, 1) for b in range(-portee, portee + 1) for i in grille[case[0] + a, case[1] + b])
        details = [adresse("", rue, ville), telephone(tel) if conf >= TRES_SUR else "", site(web) if conf >= TRES_SUR else ""]
        # Le même lieu : tout près et sans nom contraire, ou un peu plus loin avec un nom qui se ressemble.
        cible = next((i for d, i in proches if i not in pris and (d <= 75 and (not mots(lieux[i][1][:4]) or not mots([titre]) or mots(lieux[i][1][:4]) & mots([titre])) or d <= 300 and mots(lieux[i][1][:4]) & mots([titre]))), None)
        if cible is not None:
            pris.add(cible)
            t = lieux[cible][1]
            if titre and not any(t[:4]):
                t[1 if re.search(r"[\u0600-\u06FF]", titre) else 0] = titre
                compte["noms donnés par Overture"] += 1
            for k, v in enumerate(details, 5):
                if v and not t[k]:
                    t[k] = v
                    compte[("adresses", "téléphones", "sites")[k - 5] + " donnés par Overture"] += 1
        elif not proches or proches[0][0] > 300:
            if conf >= TRES_SUR and titre and details[0] and (MOT_SUR.search(nom_o) or MUSULMAN.search(nom_o)) and not any(metres(p, q) < 300 for q, _ in ajouts[-400:]):
                ajouts.append((p, [titre, "", "", "", ""] + details))
                compte["lieux ajoutés par Overture"] += 1
            else:
                compte["Overture isolé, pas assez sûr"] += 1
        else:
            compte["Overture ambigu, laissé"] += 1
    return lieux + ajouts


def sans_doublons(lieux, complement, compte):
    """Le même lieu est souvent dessiné deux fois (un point et un bâtiment) : le mieux renseigné reste. Le complément passe après, et seulement loin de tout lieu connu."""
    grille, gardes = collections.defaultdict(list), []
    ordre = lambda l: (-sum(map(bool, l[1])), l[0])
    for sur, (p, textes) in [(True, l) for l in sorted(lieux, key=ordre)] + [(False, l) for l in sorted(complement, key=ordre)]:
        case = (round(p[0] * 500), round(p[1] * 500))
        portee = 1 + int(1 / max(0.2, math.cos(math.radians(p[0]))))
        proches = [g for i in (-1, 0, 1) for j in range(-portee, portee + 1) for g in grille[case[0] + i, case[1] + j]]
        noms = {t.casefold() for t in textes[:4] if t}
        if any(metres(p, q) < (150 if noms & n or not sur else 40 if not noms or not n else 0) for q, n in proches):
            compte["doublon"] += 1
            continue
        grille[case].append((p, noms))
        gardes.append((p, textes))
        compte["venus du complément"] += not sur
    return gardes


def serrer(brut):
    """« deflate » brut, au plus court : « pigz -11 » (zopfli) s'il est installé gagne 7 %, sans rien changer pour qui lit."""
    c = zlib.compressobj(9, zlib.DEFLATED, -15, 9)
    bloc = c.compress(brut) + c.flush()
    if shutil.which("pigz"):
        petit = subprocess.run(["pigz", "-11", "-n", "-c", "-p", "1"], input=brut, stdout=subprocess.PIPE, check=True).stdout[10:-8]
        if len(petit) < len(bloc) and zlib.decompress(petit, -15) == brut:
            return petit
    return bloc


def ecrire(lieux, date):
    cases = collections.defaultdict(list)
    for (lat, lon), textes in lieux:
        la, lo = min(89, math.floor(lat)), math.floor(lon)
        cases[(la + 90) * 360 + lo + 180].append((min(PAS - 1, round((lat - la) * PAS)), min(PAS - 1, round((lon - lo) * PAS)), textes))
    blocs, index = [], []
    for cle in sorted(cases):
        rangs = sorted(cases[cle])
        ecarts, avant = bytearray(), 0
        for la, _, _ in rangs:
            ecart, avant = la - avant, la
            while ecart > 127:
                ecarts.append(ecart & 127 | 128); ecart >>= 7
            ecarts.append(ecart)
        brut = struct.pack("<H", len(rangs)) + ecarts + bytes(lo & 255 for _, lo, _ in rangs) + bytes(lo >> 8 for _, lo, _ in rangs)
        brut += bytes(sum(1 << i for i, t in enumerate(textes[:8]) if t) for _, _, textes in rangs)
        brut += b"".join(bytes([len(t.encode())]) + t.encode() for _, _, textes in rangs for t in textes if t)
        index.append(cle); blocs.append(brut)
    with ThreadPoolExecutor() as ouvriers:
        blocs = list(ouvriers.map(serrer, blocs))
    debuts = list(itertools.accumulate(map(len, blocs), initial=0))
    index, debut = list(zip(index, debuts)), debuts[-1]
    d = date.encode()
    tete = b"RMSQ" + struct.pack("<HHI", 2, len(index), len(lieux)) + bytes([len(d)]) + d
    return tete + b"".join(struct.pack("<HI", k, o) for k, o in index) + struct.pack("<I", debut) + b"".join(blocs)


def controler(donnees, lieux, ancien):
    """Une liste abîmée ne part jamais vers les téléphones."""
    if not 1_000_000 < len(donnees) < 8_000_000:
        sys.exit(f"Taille anormale : {len(donnees)}")
    if ancien and not 0.97 * ancien["count"] <= len(lieux) <= 1.15 * ancien["count"]:
        sys.exit(f"Nombre anormal : {len(lieux)} contre {ancien['count']}")
    for ou, p in {"La Mecque": (21.4225, 39.8262), "Médine": (24.4672, 39.6112), "Al-Aqsa": (31.7761, 35.2358), "Casablanca": (33.6085, -7.6327), "Paris": (48.8420, 2.3551), "Istanbul": (41.0054, 28.9768), "Jakarta": (-6.1700, 106.8311)}.items():
        if not any(metres(p, q) < 600 for q, _ in lieux if abs(q[0] - p[0]) < 0.01):
            sys.exit(f"Aucune mosquée à {ou}")


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--osm", required=True); a.add_argument("--overture"); a.add_argument("--sortie", required=True); a.add_argument("--date", required=True)
    a = a.parse_args()
    compte, sortie = collections.Counter(), Path(a.sortie)
    lieux = sans_doublons(*lire(a.osm, compte), compte)
    if a.overture:
        lieux = croiser(lieux, a.overture, compte)
    donnees = ecrire(lieux, a.date)
    fiche = sortie / "mosques.json"
    controler(donnees, lieux, json.loads(fiche.read_text()) if fiche.exists() else None)
    sortie.mkdir(parents=True, exist_ok=True)
    (sortie / "mosques.rmsq").write_bytes(donnees)
    fiche.write_text(json.dumps({"format": 2, "date": a.date, "count": len(lieux), "bytes": len(donnees), "sha256": hashlib.sha256(donnees).hexdigest()}, indent=1) + "\n")
    compte.update({"gardés": len(lieux), "avec un nom": sum(any(t[:4]) for _, t in lieux), "avec une adresse": sum(bool(t[5]) for _, t in lieux), "avec un téléphone": sum(bool(t[6]) for _, t in lieux), "avec un site": sum(bool(t[7]) for _, t in lieux), "octets": len(donnees)})
    texte = json.dumps(compte, ensure_ascii=False, indent=1)
    print(texte); (sortie / "chiffres.json").write_text(texte + "\n")


if __name__ == "__main__":
    main()
