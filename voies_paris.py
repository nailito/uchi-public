"""Géométrie des voies de l’index BAN local, pour les chambres localisées à la rue."""

import math
import re
import unicodedata

RAYON_TERRE = 6_371_000
# Premiers mots des noms BAN retenus quand une voie est cherchée dans un texte libre.
TYPES_VOIE = frozenset(("rue", "avenue", "boulevard", "quai", "place", "square", "villa", "passage", "impasse",
                        "allee", "cite", "cours", "chemin", "sentier", "port", "parvis", "esplanade", "hameau",
                        "cour", "galerie", "faubourg", "rond"))
ABREVIATIONS = {"bd": "boulevard", "bld": "boulevard", "boul": "boulevard", "av": "avenue", "ave": "avenue",
                "fg": "faubourg", "fbg": "faubourg", "st": "saint", "ste": "sainte", "pl": "place"}


def cle_voie_ban(code_postal, nom):
    """Clé d’une voie, identique dans les catalogues, les trajets et l’interface."""
    return f"{code_postal}|{nom}"


def distance_m(a, b):
    """Distance de haversine entre deux points (latitude, longitude), en mètres."""
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * RAYON_TERRE * math.asin(math.sqrt(h))


def points_voie(ligne):
    """Points des numéros d’une entrée `streets`, ou son point de référence s’il n’y a aucun numéro."""
    _, _, latitude, longitude, numeros = ligne
    if not numeros:
        return [(latitude / 1e6, longitude / 1e6)]
    return [((latitude + numeros[i + 1]) / 1e6, (longitude + numeros[i + 2]) / 1e6)
            for i in range(0, len(numeros), 3)]


def echantillon(points, pas=75.0):
    """Les deux extrémités de la voie, puis un point au moins tous les `pas` mètres."""
    points = list(dict.fromkeys(points))
    if len(points) < 2:
        return points
    a = max(points, key=lambda p: distance_m(points[0], p))
    b = max(points, key=lambda p: distance_m(a, p))
    gardes = [a, b]
    for point in sorted(points, key=lambda p: distance_m(a, p)):
        if all(distance_m(point, garde) >= pas for garde in gardes):
            gardes.append(point)
    return gardes


def _voies(index):
    return {cle_voie_ban(ligne[1], ligne[0]): ligne for ligne in (index or {}).get("streets", [])}


def voie_par_repere(index, code_postal, lat, lon):
    """Clé de l’unique voie du code postal dont le point de référence est (lat, lon)."""
    repere = (round(lat * 1e6), round(lon * 1e6))
    cles = [cle_voie_ban(cp, nom) for nom, cp, latitude, longitude, _ in (index or {}).get("streets", [])
            if cp == code_postal and (latitude, longitude) == repere]
    return cles[0] if len(cles) == 1 else None


def points_avec_trajet(voies, trajets):
    """Points de chaque voie ayant au moins un trajet : un point hors du réseau piéton n’est pas un point éloigné.

    Une voie sans aucun point raccordé reste présente, vide, pour ne pas relancer le calcul à chaque relevé.
    """
    return {voie: [cle for cle in cles if trajets.get(cle)] for voie, cles in voies.items()}


def texte_normalise(valeur):
    """Minuscules sans accents ni ponctuation, abréviations de voies développées, bordé d’espaces."""
    valeur = unicodedata.normalize("NFD", str(valeur or "").casefold().replace("œ", "oe"))
    valeur = "".join(char for char in valeur if unicodedata.category(char) != "Mn")
    mots = re.sub(r"[^a-z0-9]+", " ", valeur).split()
    return " " + " ".join(ABREVIATIONS.get(mot, mot) for mot in mots) + " "


def repertoire_voies(index):
    """Noms normalisés des voies BAN par code postal, les plus longs d’abord."""
    par_code = {}
    for ligne in (index or {}).get("streets", []):
        nom = texte_normalise(ligne[0]).strip()
        if nom.split(" ", 1)[0] in TYPES_VOIE:
            par_code.setdefault(ligne[1], []).append((nom, ligne))
    for noms in par_code.values():
        noms.sort(key=lambda entree: -len(entree[0]))
    return par_code


def voies_citees(texte, code_postal, repertoire):
    """Voies du code postal citées dans le texte, dans l’ordre de leur première mention.

    Les noms les plus longs passent d’abord : « rue de la Villa X » n’est pas lue aussi comme « Villa X ».
    """
    corps = texte_normalise(texte)
    prises = []
    for nom, ligne in repertoire.get(code_postal, ()):
        debut = corps.find(f" {nom} ")
        while debut >= 0:
            span = (debut + 1, debut + 1 + len(nom))
            if all(span[1] <= a or span[0] >= b for a, b, _ in prises):
                prises.append((*span, ligne))
            debut = corps.find(f" {nom} ", debut + 1)
    resultat = []
    for _, _, ligne in sorted(prises, key=lambda prise: prise[0]):
        if ligne not in resultat:
            resultat.append(ligne)
    return resultat


def voies_a_calculer(listings, index, pas=75.0):
    """Échantillon de chaque voie à calculer et voie de chaque fiche localisée à la rue."""
    voies = _voies(index)
    echantillons, par_fiche = {}, {}
    for item in listings:
        if item.get("exact") is True or item.get("locationPrecision") != "street":
            continue
        cle = item.get("street")
        if cle not in voies:
            lat, lon = item.get("lat"), item.get("lon")
            if type(lat) not in (int, float) or type(lon) not in (int, float):
                continue
            cle = voie_par_repere(index, item.get("postalCode"), lat, lon)
        if cle is None:
            continue
        par_fiche[item["id"]] = cle
        if cle not in echantillons:
            echantillons[cle] = echantillon(points_voie(voies[cle]), pas)
    return echantillons, par_fiche
