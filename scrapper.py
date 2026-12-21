#!/usr/bin/env python3
"""Collecte les annonces de La Carte des Colocs pour Uchi.

Découverte
    La page de recherche parisienne ouvre une session anonyme et fournit un
    jeton CSRF et le viewport de la ville. Le catalogue est ensuite lu par
    POST /listing_search/list_results, avec pagination par filters.offset.
    Le tri par défaut est published_at DESC, la date affichée par le site.
    Attention, cette date est réécrite quand une annonce est remontée :
    created_at, lu sur la fiche, reste la date de première publication.

Lecture
    GET de la page publique d'une fiche, puis lecture du bloc
    <div id="listing_data" data-json="...">. Le JSON-LD RealEstateListing
    sert de secours si ce bloc change.

Sortie
    catalogue-colocs.js au format window.UchiColocs, fusionné par identifiant
    avec le relevé précédent. Les fiches déjà connues ne sont pas relues,
    sauf avec --rafraichir.

Exemples
    python3 scrapper.py
    python3 scrapper.py --pages 4 --verbeux
    python3 scrapper.py --complet --limite 200
    python3 scrapper.py --json --tout
"""

from __future__ import annotations

import argparse
from datetime import date, datetime
import fcntl
from html import unescape
from http.client import HTTPException
from http.cookiejar import CookieJar
import json
import math
import os
from pathlib import Path
import re
import sys
import time
from tempfile import NamedTemporaryFile
from typing import NamedTuple
import unicodedata
from urllib.error import HTTPError
from urllib.parse import urljoin
from urllib.request import HTTPCookieProcessor, Request, build_opener
from zoneinfo import ZoneInfo

from conditions_annonce import note_conditions
from dates_diffusion import first_publications
from extraction_logement import normalize, price_details, set_aside_unconfirmed_rent
from voies_paris import cle_voie_ban, distance_m, points_voie

RACINE = Path(__file__).resolve().parent
HOTE = "https://www.lacartedescolocs.com"
VILLE = "/colocations/fr/ile-de-france/paris"
PREFIXE = "window.UchiColocs = "
SOURCE = "La Carte des Colocs"
PARIS = ZoneInfo("Europe/Paris")
AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
TYPES_CHAMBRES = {"chez_habitant", "colocation", "chambre"}
TYPES_CANDIDATS = {"flatshare", "homestay", "coliving", "student_room", "sublet", None}
CODES_PARIS = {str(code) for code in range(75001, 75021)} | {"75116"}
NUMERO = r"\d{1,4}\s*(?:bis|ter|quater)?"
# À augmenter quand la lecture des fiches change : le relevé suivant relit alors tout le catalogue,
# qui ne garde pas les descriptifs.
VERSION_LECTURE = 3
# Distance maximale entre le point du site et une voie homonyme pour la retenir.
RAYON_RUE = 300.0


class Erreur(ValueError):
    """Erreur de collecte ou de format."""


def nombre(valeur):
    """Convertit un champ numérique du site, sinon None."""
    if type(valeur) is bool:
        return None
    if type(valeur) in (int, float):
        return valeur if math.isfinite(valeur) else None
    if isinstance(valeur, str):
        try:
            resultat = float(valeur.replace(",", "."))
            return resultat if math.isfinite(resultat) else None
        except ValueError:
            return None
    return None


def normaliser(valeur):
    valeur = unicodedata.normalize("NFD", str(valeur).casefold().replace("œ", "oe"))
    return "".join(char for char in valeur if char.isalnum())


def normaliser_espaces(valeur):
    valeur = unicodedata.normalize("NFD", str(valeur).casefold().replace("œ", "oe"))
    valeur = "".join(char for char in valeur if unicodedata.category(char) != "Mn")
    return " ".join(valeur.split())


def cle_voie(valeur):
    cle = normaliser(valeur)
    for suffixe in ("bis", "ter", "quater"):
        if cle.endswith(suffixe):
            return cle.removesuffix(suffixe) + suffixe[0]
    return cle


def date_iso(valeur):
    if not isinstance(valeur, str) or len(valeur) < 10:
        return None
    try:
        return date.fromisoformat(valeur[:10]).isoformat()
    except ValueError:
        return None


def texte_html(valeur):
    valeur = re.sub(r"<br\s*/?>", "\n", valeur or "")
    valeur = re.sub(r"<[^>]+>", " ", valeur)
    return unescape(valeur).strip()


def adresse_publique(rue, code_postal, description, titre):
    """Utilise un numéro structuré ou une adresse parisienne complète publiée."""
    adresse = re.fullmatch(rf"({NUMERO})\s+(.+)", rue, re.I)
    if adresse:
        return adresse[2], code_postal, adresse[1]
    if rue:
        voie = re.escape(normaliser_espaces(rue))
        motif = rf"\b({NUMERO})\s+{voie}\s*,?\s*(75\d{{3}})\s+paris\b"
        texte = normaliser_espaces(f"{titre or ''} / {description}")
        adresses = {(n, cp) for n, cp in re.findall(motif, texte) if cp in CODES_PARIS}
        if len(adresses) == 1:
            numero, code_postal = adresses.pop()
            return rue, code_postal, numero
    return rue, code_postal, None


def charger_index(chemin):
    try:
        contenu = chemin.read_text(encoding="utf-8")
    except OSError:
        return None
    _, separateur, charge = contenu.partition("=")
    if not separateur:
        return None
    try:
        return json.loads(charge.strip().removesuffix(";"))
    except ValueError:
        return None


class Repere(NamedTuple):
    lat: float
    lon: float
    precision: str
    voie: str
    code_postal: str


def position(rue, code_postal, numero, index, lat_site=None, lon_site=None):
    """Repère la voie BAN puis, si possible, le numéro.

    Le code postal du site peut être faux (75001 par défaut) : à défaut d’une voie unique
    pour ce code postal, ou si cette voie est loin du point publié par le site, on retient
    la seule voie homonyme proche de ce point.
    """
    if not index or not rue:
        return None
    nom = normaliser(rue)
    homonymes = [ligne for ligne in index["streets"] if normaliser(ligne[0]) == nom]
    candidats = [ligne for ligne in homonymes if ligne[1] == code_postal]
    if lat_site is not None and lon_site is not None:
        site = (lat_site, lon_site)

        def proche(ligne):
            return min(distance_m(site, point) for point in points_voie(ligne)) <= RAYON_RUE

        if len(candidats) != 1 or not proche(candidats[0]):
            proches = [ligne for ligne in homonymes if proche(ligne)]
            if len(proches) == 1 or len(candidats) != 1:
                candidats = proches
    if len(candidats) != 1:
        return None
    nom_ban, code_ban, latitude, longitude, numeros = candidats[0]
    voie = cle_voie_ban(code_ban, nom_ban)
    cle = cle_voie(numero or "")
    if cle:
        for i in range(0, len(numeros), 3):
            if cle_voie(numeros[i]) == cle:
                return Repere((latitude + numeros[i + 1]) / 1e6, (longitude + numeros[i + 2]) / 1e6,
                              "address", voie, code_ban)
    return Repere(latitude / 1e6, longitude / 1e6, "street", voie, code_ban)


def type_uchi(donnees):
    genre = donnees.get("listing_type")
    chambre = nombre(donnees.get("room_surface"))
    total = nombre(donnees.get("lodging_surface"))
    if genre == "homestay":
        return "chez_habitant"
    if genre in ("flatshare", "coliving"):
        return "colocation"
    if genre == "student_room":
        return "chambre"
    if genre == "sublet":
        return "colocation" if chambre and total and chambre < total else "entier"
    if genre in ("rental", "student_residence", "serviced_residence", "hostel"):
        return "entier"
    if chambre and total and chambre < total:
        return "colocation"
    return "entier" if total else "indetermine"


def lire_listing_data(page):
    depart = page.find('id="listing_data"')
    if depart < 0:
        return None
    debut = page.find('data-json="', depart)
    if debut < 0:
        return None
    debut += len('data-json="')
    fin = page.find('"', debut)
    if fin < 0:
        return None
    try:
        donnees = json.loads(unescape(page[debut:fin]))
    except ValueError:
        return None
    return donnees if isinstance(donnees, dict) and donnees.get("url_token") else None


def donnees_json_ld(page):
    """Secours : reconstruit les champs utiles depuis le JSON-LD public."""
    for bloc in re.findall(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', page, re.S):
        try:
            donnees = json.loads(bloc)
        except ValueError:
            continue
        if not isinstance(donnees, dict) or donnees.get("@type") != "RealEstateListing":
            continue
        url = donnees.get("url") or ""
        jeton = re.search(r"/a/([a-z0-9]+)", url, re.I)
        if not jeton:
            continue
        sujet = donnees.get("about") or {}
        adresse = sujet.get("address") or {}
        offre = donnees.get("offers") or {}
        offres = offre.get("offers") or ([offre] if offre.get("price") else [])
        premiere = offres[0] if offres else {}
        taille = (premiere.get("itemOffered") or {}).get("floorSize") or {}
        geo = sujet.get("geo") or {}
        photos = donnees.get("image") or []
        diffuseur = offre.get("offeredBy") or {}
        return {
            "url_token": jeton.group(1).lower(),
            "id": None,
            "full_url": url,
            "main_title": donnees.get("name"),
            "description": donnees.get("description"),
            "created_at": donnees.get("datePosted"),
            "published_at": donnees.get("lastReviewed") or donnees.get("datePosted"),
            "price_only": premiere.get("price") or offre.get("lowPrice"),
            "cost_caution": None,
            "room_surface": taille.get("value"),
            "lodging_surface": (sujet.get("floorSize") or {}).get("value"),
            "address_street": adresse.get("streetAddress"),
            "address_postal_code": adresse.get("postalCode"),
            "address_city": adresse.get("addressLocality"),
            "latitude": geo.get("latitude"),
            "longitude": geo.get("longitude"),
            "listing_type": None,
            "lodging_size": sujet.get("numberOfRooms"),
            "furnished": None,
            "housemates": None,
            "company_name": diffuseur.get("name"),
            "identity": "professional" if diffuseur.get("@type") == "RealEstateAgent" else None,
            "listing_pictures": [{"image_medium": url} for url in photos],
            "rooms": [],
        }


def type_annonceur(donnees):
    compte = (donnees.get("user") or {}).get("account_type")
    if compte == "professional" or donnees.get("identity") in ("professional", "flatsharing_agency", "coliving_agency"):
        return "professionnel"
    if compte == "offering":
        return "particulier"
    return None


def fiche_vers_liste(donnees, index, url_secours=None):
    """Normalise une fiche vers le schéma du catalogue Uchi."""
    jeton = str(donnees["url_token"]).lower()
    url = donnees.get("full_url") or ""
    if not re.fullmatch(rf"https://(?:www\.)?lacartedescolocs\.(?:fr|com)/[a-z-]+/fr/[^?#]+/a/{jeton}/?", url):
        url = url_secours
    rue = (donnees.get("address_street") or "").strip()
    code_postal = str(donnees.get("address_postal_code") or "").strip()
    description = texte_html(donnees.get("description"))
    rue, code_postal, numero = adresse_publique(rue, code_postal, description, donnees.get("main_title"))
    lat_site, lon_site = nombre(donnees.get("latitude")), nombre(donnees.get("longitude"))
    repere = position(rue, code_postal, numero, index, lat_site, lon_site)
    voie = None
    if repere:
        latitude, longitude, precision, voie, code_postal = repere
    else:
        latitude, longitude = lat_site, lon_site
        precision = "approximate" if latitude is not None and longitude is not None else None

    genre = type_uchi(donnees)
    total = nombre(donnees.get("cost_total_rent"))
    loyer = nombre(donnees.get("cost_rent"))
    charges = nombre(donnees.get("cost_charges"))
    surface_chambre = nombre(donnees.get("room_surface"))
    surface_logement = nombre(donnees.get("lodging_surface"))

    annonceur = (donnees.get("company_name") or "").strip() or None
    if not annonceur:
        annonceur = ((donnees.get("user") or {}).get("first_name") or "").strip() or None

    photos = donnees.get("listing_pictures") or []
    image = None
    if photos and isinstance(photos[0], dict):
        image = photos[0].get("image_medium") or photos[0].get("image_small")

    chambres = []
    for chambre in donnees.get("rooms") or []:
        if not isinstance(chambre, dict):
            continue
        chambres.append({
            "index": chambre.get("index"),
            "price": nombre(chambre.get("cost_total_rent")),
            "rent": nombre(chambre.get("cost_rent")),
            "charges": nombre(chambre.get("cost_charges")),
            "surface": nombre(chambre.get("surface")),
            "available": chambre.get("is_available"),
            "availableFrom": date_iso(chambre.get("availability")),
        })

    # Une annonce peut présenter plusieurs chambres. Le prix et la surface
    # doivent décrire la même chambre, y compris si elle se libère plus tard.
    offertes = [chambre for chambre in chambres if chambre["available"] is True or chambre["availableFrom"]]
    chiffre = [chambre for chambre in offertes or chambres if chambre["price"] is not None]
    if genre in TYPES_CHAMBRES and chambres:
        choisie = min(chiffre, key=lambda chambre: chambre["price"], default=None)
        if choisie is None and len(chambres) == 1:
            choisie = chambres[0]
        if choisie is not None:
            total, loyer, charges, surface_chambre = (
                choisie[champ] for champ in ("price", "rent", "charges", "surface")
            )
        elif len(chambres) > 1:
            surface_chambre = None

    montant = total if total is not None else (loyer if loyer is not None else nombre(donnees.get("price_only")))
    if total is not None and charges is not None and charges > 0:
        statut = "CC"
    else:
        # Le site renseigne parfois zéro ou null même si les détails textuels
        # précisent des charges incluses ou à payer en plus.
        loyer_texte = price_details(normalize(donnees.get("main_title") or ""), normalize(description), genre, montant)
        statut = loyer_texte["chargeStatus"]
        total = loyer_texte["rentIncludingCharges"]
        loyer = loyer_texte["rentExcludingCharges"]
        charges = loyer_texte["monthlyCharges"]

    item = {
        "id": f"lacartedescolocs/{jeton}",
        "url": url,
        "sourceUrl": url,
        "origin": SOURCE,
        "source": SOURCE,
        "advertiser": annonceur,
        "advertiserType": type_annonceur(donnees),
        "title": donnees.get("main_title") or "Annonce La Carte des Colocs",
        "type": genre,
        "price": montant,
        "priceScope": "room" if genre in TYPES_CHAMBRES else "whole",
        "chargeStatus": statut,
        "rentIncludingCharges": total,
        "rentExcludingCharges": loyer,
        "monthlyCharges": charges,
        "area": surface_logement,
        "totalArea": surface_logement,
        "privateArea": surface_chambre,
        "rooms": nombre(donnees.get("lodging_size")),
        "furnished": donnees.get("furnished") if isinstance(donnees.get("furnished"), bool) else None,
        "postalCode": code_postal,
        "lat": latitude,
        "lon": longitude,
        "exact": precision == "address",
        "locationPrecision": precision,
        "street": voie,
        "published": date_iso(donnees.get("published_at")) or date_iso(donnees.get("created_at")),
        "createdAt": donnees.get("created_at"),
        "publishedAt": donnees.get("published_at"),
        "confirmed": date_iso(donnees.get("last_confirmed_at")),
        "siteId": donnees.get("id"),
        "housingType": donnees.get("listing_type"),
        "image": image,
        "roomOffers": chambres,
    }
    # Le site affiche « /mois » même quand l’annonceur a saisi un tarif à la nuit ou pour un séjour.
    set_aside_unconfirmed_rent(item, donnees.get("main_title") or "", description)
    note_conditions(item, donnees.get("main_title") or "", description)
    return item


class Session:
    """Session anonyme, cookies et jeton CSRF de la page de recherche."""

    def __init__(self, delai=0.8):
        self.delai = delai
        self.opener = build_opener(HTTPCookieProcessor(CookieJar()))
        self.csrf = None
        self.viewport = None
        self.derniere = 0.0

    def _attendre(self):
        reste = self.delai - (time.monotonic() - self.derniere)
        if reste > 0:
            time.sleep(reste)
        self.derniere = time.monotonic()

    def _lire(self, url, donnees=None, entetes=None, essais=3):
        entetes = {
            "User-Agent": AGENT,
            "Accept-Language": "fr-FR,fr;q=0.9",
            "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
            "Accept-Encoding": "identity",
            **(entetes or {}),
        }
        for essai in range(essais):
            self._attendre()
            requete = Request(url, data=donnees, headers=entetes)
            try:
                with self.opener.open(requete, timeout=30) as reponse:
                    return reponse.status, reponse.read().decode("utf-8", "replace")
            except HTTPError as erreur:
                if erreur.code in (429, 500, 502, 503, 504) and essai + 1 < essais:
                    attente = erreur.headers.get("Retry-After")
                    time.sleep(min(int(attente) if attente and attente.isdigit() else 2 ** essai, 30))
                    continue
                raise Erreur(f"HTTP {erreur.code} sur {url}") from erreur
            except (OSError, HTTPException) as erreur:
                # URLError à la connexion, délai dépassé ou coupure pendant la lecture de la page.
                if essai + 1 < essais:
                    time.sleep(2 ** essai)
                    continue
                raise Erreur(f"Connexion impossible à {url} : {getattr(erreur, 'reason', erreur)}") from erreur
        raise Erreur(f"Échec après {essais} essais sur {url}")

    def ouvrir(self):
        _, page = self._lire(HOTE + VILLE)
        jeton = re.search(r'<meta name="csrf-token" content="([^"]+)"', page)
        vue = re.search(r'data-viewport-json="([^"]*)"', page)
        if not jeton or not vue:
            raise Erreur("Jeton CSRF ou viewport introuvable dans la page de recherche.")
        self.csrf = jeton.group(1)
        self.viewport = json.loads(unescape(vue.group(1)))

    def rechercher(self, offset, jours):
        if not self.csrf:
            self.ouvrir()
        filtres = {"offset": offset, "sortBy": "published_at DESC", "currency": "EUR"}
        if jours is not None:
            filtres["date_min"] = -abs(int(jours))
        corps = json.dumps({"listing_search": {"viewport": self.viewport, "filters": filtres}}).encode()
        entetes = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "X-Requested-With": "XMLHttpRequest",
            "X-CSRF-Token": self.csrf,
            "Origin": HOTE,
            "Referer": HOTE + VILLE,
        }
        try:
            _, texte = self._lire(HOTE + "/listing_search/list_results", corps, entetes)
        except Erreur:
            # Le jeton peut expirer : une seule réouverture, puis on laisse remonter.
            self.csrf = None
            self.ouvrir()
            entetes["X-CSRF-Token"] = self.csrf
            _, texte = self._lire(HOTE + "/listing_search/list_results", corps, entetes)
        try:
            reponse = json.loads(texte)
            reponse["results"] = json.loads(reponse["results"])
        except (ValueError, KeyError, TypeError) as erreur:
            raise Erreur("Réponse de recherche illisible.") from erreur
        return reponse

    def fiche(self, chemin):
        _, page = self._lire(urljoin(HOTE, chemin))
        donnees = lire_listing_data(page) or donnees_json_ld(page)
        if donnees is None:
            raise Erreur(f"Données d'annonce introuvables dans {chemin}")
        return donnees


def lire_catalogue(chemin):
    try:
        contenu = chemin.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    if not contenu.startswith(PREFIXE) or not contenu.rstrip().endswith(";"):
        raise Erreur(f"Format du catalogue invalide : {chemin}")
    catalogue = json.loads(contenu[len(PREFIXE):].rstrip().removesuffix(";"))
    if not isinstance(catalogue, dict) or not isinstance(catalogue.get("listings"), list):
        raise Erreur(f"Catalogue illisible : {chemin}")
    return catalogue


def enregistrer(chemin, nouvelles, stats, maintenant, preparer=None, *, reference_veille=False):
    chemin.parent.mkdir(parents=True, exist_ok=True)
    # Le fichier de trajets est partagé avec le collecteur Casanea.
    verrou = chemin.parent / ".catalogue.js.lock"
    with verrou.open("a") as fichier:
        fcntl.flock(fichier.fileno(), fcntl.LOCK_EX)
        anterieur = lire_catalogue(chemin)
        if anterieur and anterieur.get("observedAt"):
            if datetime.fromisoformat(anterieur["observedAt"]) >= maintenant:
                return anterieur
        catalogue = fusionner(anterieur, nouvelles, stats, maintenant, reference_veille=reference_veille)
        temporaire = None
        try:
            with NamedTemporaryFile("w", encoding="utf-8", dir=chemin.parent, delete=False) as sortie:
                temporaire = Path(sortie.name)
                sortie.write(PREFIXE)
                json.dump(catalogue, sortie, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
                sortie.write(";\n")
                sortie.flush()
                os.fsync(sortie.fileno())
            if preparer:
                preparer(temporaire)
            os.replace(temporaire, chemin)
        finally:
            if temporaire is not None:
                temporaire.unlink(missing_ok=True)
    return catalogue


def fusionner(anterieur, nouvelles, stats, maintenant, *, reference_veille=False):
    listings = {}
    premieres = {}
    dernieres = {}
    date_releve = maintenant.isoformat()
    premier_releve_veille = (anterieur or {}).get("firstFullWatchAt")
    reference_veille = reference_veille and not premier_releve_veille
    if reference_veille:
        if not stats["complet"]:
            raise Erreur("Le relevé initial de veille doit couvrir toutes les pages du catalogue.")
        premier_releve_veille = date_releve
    if anterieur:
        for ligne in anterieur.get("listings", []):
            listings[ligne["id"]] = ligne
        suivi = anterieur.get("tracking") or {}
        premieres.update(suivi.get("firstSeen") or {})
        dernieres.update(suivi.get("lastSeen") or {})
        for identifiant in listings:
            premieres.setdefault(identifiant, anterieur.get("observedAt") or anterieur.get("asOf"))
            dernieres.setdefault(identifiant, anterieur.get("observedAt") or anterieur.get("asOf"))
    indisponibles = dict(((anterieur or {}).get("tracking") or {}).get("unavailable") or {})
    recues = set()
    nouveautes = []
    for item in nouvelles:
        identifiant = item["id"]
        recues.add(identifiant)
        if anterieur is not None and not reference_veille and identifiant not in premieres:
            nouveautes.append(identifiant)
        premieres.setdefault(identifiant, date_releve)
        listings[identifiant] = {**item, "firstSeenAt": premieres[identifiant], "lastSeenAt": date_releve}
        dernieres[identifiant] = date_releve
        indisponibles.pop(identifiant, None)
    if stats["complet"]:
        for identifiant in listings.keys() - recues:
            if stats["tout"] or listings[identifiant]["type"] in TYPES_CHAMBRES:
                indisponibles.setdefault(identifiant, "absent")
                del listings[identifiant]
    dernier_complet = date_releve if stats["complet"] else (anterieur or {}).get("lastFullAt")
    a_jour = anterieur is None or stats["complet"] or anterieur.get("readingVersion") == VERSION_LECTURE
    return {
        "asOf": maintenant.date().isoformat(),
        "observedAt": date_releve,
        **({"readingVersion": VERSION_LECTURE} if a_jour else {}),
        "listingUrl": HOTE + VILLE,
        **({"firstFullWatchAt": premier_releve_veille} if premier_releve_veille else {}),
        **({"lastFullAt": dernier_complet} if dernier_complet else {}),
        "coverage": stats,
        "listings": list(listings.values()),
        "tracking": {"firstSeen": premieres, "lastSeen": dernieres,
                     "unavailable": indisponibles, "newIds": nouveautes,
                     "firstPublished": first_publications(nouvelles, anterieur)},
    }


def collecter(session, pages, jours, tout, limite, connues, rafraichir, index, verbeux=False):
    premier = session.rechercher(0, jours)
    total, lot = premier.get("results_count"), premier.get("batch_size")
    if type(total) is not int or total < 0 or type(lot) is not int or lot < 1:
        raise Erreur("Nombre de résultats ou taille de page illisible.")
    pages_disponibles = max(1, math.ceil(total / lot))
    pages_lues = pages_disponibles if pages is None else min(pages, pages_disponibles)
    vues, candidats = set(), []
    for offset in range(0, pages_lues * lot, lot):
        reponse = premier if offset == 0 else session.rechercher(offset, jours)
        resultats = reponse.get("results")
        if (reponse.get("results_count") != total or reponse.get("batch_size") != lot
                or not isinstance(resultats, list) or len(resultats) != min(lot, total - offset)):
            raise Erreur(f"Pagination instable à la page {offset // lot + 1}.")
        for resultat in resultats:
            jeton = resultat.get("url_token")
            if not isinstance(jeton, str) or not re.fullmatch(r"[a-z0-9]+", jeton) or jeton in vues:
                raise Erreur("Identifiant manquant ou répété dans les résultats.")
            vues.add(jeton)
            candidats.append(resultat)
    if verbeux:
        print(f"{len(candidats)} résultat(s) sur {pages_lues}/{pages_disponibles} page(s).", flush=True)

    nouvelles, lues, ignorees, echecs = [], 0, 0, 0
    for resultat in candidats:
        identifiant = f"lacartedescolocs/{resultat['url_token']}"
        chemin = resultat.get("relative_url")
        commune = resultat.get("address_city")
        if commune and normaliser(commune) != "paris":
            ignorees += 1
            continue
        if identifiant in connues and not rafraichir:
            ignorees += 1
            continue
        if not tout and resultat.get("listing_type") not in TYPES_CANDIDATS:
            ignorees += 1
            continue
        if limite and lues >= limite:
            break
        if not isinstance(chemin, str) or not re.fullmatch(
            rf"/[a-z-]+/fr/(?:[a-z0-9-]+/)+a/{resultat['url_token']}/?", chemin
        ):
            echecs += 1
            print(f"Lien illisible pour {identifiant}.", file=sys.stderr)
            continue
        try:
            donnees = session.fiche(chemin)
        except Erreur as erreur:
            echecs += 1
            print(f"Fiche {resultat['url_token']} ignorée. {erreur}", file=sys.stderr)
            continue
        lues += 1
        if donnees["url_token"] != resultat["url_token"]:
            echecs += 1
            print(f"Identifiant différent sur la fiche {identifiant}.", file=sys.stderr)
            continue
        ville = normaliser(donnees.get("address_city") or commune or "")
        if (ville and ville != "paris") or (not ville and "/ile-de-france/paris/a/" not in chemin):
            ignorees += 1
            continue
        if not donnees.get("listing_type"):
            donnees = {**donnees, "listing_type": resultat.get("listing_type")}
        item = fiche_vers_liste(donnees, index, urljoin(HOTE, chemin))
        if not tout and item["type"] not in TYPES_CHAMBRES:
            ignorees += 1
            continue
        nouvelles.append(item)
        if verbeux:
            print(f"  {item['id']} · {item['type']} · {item['price']} € · {item['privateArea']} m²")

    if echecs:
        raise Erreur(f"{echecs} fiche(s) illisible(s) sur {lues + echecs} tentée(s).")
    complet = jours is None and pages_lues == pages_disponibles and not limite and rafraichir
    return nouvelles, {"total": total, "lots": pages_lues, "lotsDisponibles": pages_disponibles,
                       "jours": jours, "tout": tout, "complet": complet,
                       "lues": lues, "ignorees": ignorees}


def relever(dossier, anterieur, maintenant, *, complet=False):
    """Lit le catalogue complet ou la fenêtre récente depuis le dernier relevé."""
    precedent = (anterieur or {}).get("observedAt")
    jours = None
    if not complet:
        jours = max(1, (maintenant.date() - datetime.fromisoformat(precedent).date()).days + 1) if precedent else 1
    index = charger_index(dossier / "assets" / "adresses-paris.js")
    return collecter(Session(), None, jours, False, 0, set(), True, index)


def main(argv=None):
    analyseur = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    analyseur.add_argument("--dossier", type=Path, default=RACINE,
                           help="Dossier de sortie (défaut : dossier du script)")
    analyseur.add_argument("--sortie", type=Path,
                           help="Catalogue à écrire (défaut : catalogue-colocs.js)")
    analyseur.add_argument("--pages", type=int, default=2,
                           help="Lots de 30 annonces à parcourir (défaut : 2)")
    analyseur.add_argument("--complet", action="store_true",
                           help="Parcourir tout le catalogue parisien")
    analyseur.add_argument("--jours", type=int, default=1,
                           help="Filtrer sur les N derniers jours (défaut : 1)")
    analyseur.add_argument("--limite", type=int, default=0,
                           help="Nombre maximal de fiches à lire (0 : illimité)")
    analyseur.add_argument("--delai", type=float, default=0.8,
                           help="Pause entre requêtes en secondes (défaut : 0.8)")
    analyseur.add_argument("--tout", action="store_true",
                           help="Garder aussi les logements entiers")
    analyseur.add_argument("--rafraichir", action="store_true",
                           help="Relire les fiches déjà connues")
    analyseur.add_argument("--json", action="store_true",
                           help="Écrire aussi colocs.json")
    analyseur.add_argument("--dry-run", action="store_true",
                           help="Ne rien écrire")
    analyseur.add_argument("--verbeux", action="store_true",
                           help="Afficher chaque fiche")
    args = analyseur.parse_args(argv)
    if args.pages < 1:
        analyseur.error("--pages doit être au moins 1.")
    if args.jours < 0:
        analyseur.error("--jours doit être positif ou nul.")

    dossier = args.dossier
    sortie = args.sortie or dossier / "catalogue-colocs.js"
    index = charger_index(dossier / "assets" / "adresses-paris.js")
    if index is None:
        print("Index d'adresses absent, positions limitées au repère de rue.", file=sys.stderr)

    maintenant = datetime.now(PARIS)
    try:
        anterieur = lire_catalogue(sortie)
    except (OSError, ValueError) as erreur:
        print(f"Catalogue précédent illisible. {erreur}", file=sys.stderr)
        return 1
    connues = {ligne["id"] for ligne in (anterieur or {}).get("listings", [])}

    try:
        nouvelles, stats = collecter(
            Session(args.delai),
            None if args.complet else args.pages,
            None if args.complet else (args.jours or None),
            args.tout, args.limite, connues, args.rafraichir or (args.complet and not args.limite), index, args.verbeux,
        )
        if not args.dry_run:
            catalogue = enregistrer(sortie, nouvelles, stats, maintenant)
    except (OSError, ValueError) as erreur:
        print(f"Collecte interrompue. {erreur}", file=sys.stderr)
        return 1

    if args.dry_run:
        print(f"Essai à blanc : {len(nouvelles)} fiche(s) lue(s), rien n'a été écrit.")
        catalogue = fusionner(anterieur, nouvelles, stats, maintenant)
    else:
        if args.json:
            (dossier / "colocs.json").write_text(
                json.dumps(catalogue, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        print(f"Catalogue écrit dans {sortie}")
    print(f"{stats['total']} résultat(s) dans la recherche, {stats['lots']}/{stats['lotsDisponibles']} page(s), "
          f"{stats['lues']} fiche(s) lue(s), {stats['ignorees']} ignorée(s).")
    print(f"{len((catalogue.get('tracking') or {}).get('newIds') or [])} nouveauté(s), "
          f"{len(catalogue['listings'])} fiche(s) au catalogue.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
