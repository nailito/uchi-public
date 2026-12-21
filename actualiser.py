"""Actualise les catalogues de locations et de colocations à Paris.

Usage : python3 actualiser.py [--pages N]
Avec --pages, écrit un relevé d'essai dans catalogue-echantillon.js.
"""

import argparse
from dataclasses import dataclass
from datetime import date, datetime, timezone
import fcntl
from html import unescape
from html.parser import HTMLParser
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import NamedTemporaryFile
import time
from typing import Optional
from urllib.parse import quote, urlsplit
from zoneinfo import ZoneInfo

from conditions_annonce import note_conditions
from dates_diffusion import first_publications
from extraction_logement import extract_listing_details, set_aside_unconfirmed_rent
import marche_locale
import scrapper
from suivi_releves import collecte_exclusive, consigner
from voies_paris import cle_voie_ban, repertoire_voies, voies_citees

INDEX = "https://www.casanea.fr/location/appartement/paris"
PROVIDERS = {
    "paruvendu": "ParuVendu",
    "laforet": "Laforêt",
    "foncia": "Foncia",
    "stephaneplaza": "Stéphane Plaza Immobilier",
    "lefigaroimmo": "Figaro Immobilier",
    "orpi": "Orpi",
    "superimmo": "Superimmo",
    "century21": "Century 21",
}


class OfferPage(HTMLParser):
    """Lit les mêmes données que les cartes incluses dans le HTML public."""

    def __init__(self):
        super().__init__()
        self.chunks = []

    def handle_data(self, data):
        prefix = "self.__next_f.push("
        if data.startswith(prefix) and data.endswith(")"):
            chunk = json.loads(data[len(prefix) : -1])
            if len(chunk) == 2 and chunk[0] == 1 and isinstance(chunk[1], str):
                self.chunks.append(chunk[1])

    def extract(self):
        stream = "".join(self.chunks).encode()
        references = {}
        page = None
        cursor = 0
        header = re.compile(rb"([a-fA-F0-9]*):")
        text_size = re.compile(rb"T([a-fA-F0-9]+),")
        while cursor < len(stream):
            match = header.match(stream, cursor)
            if not match:
                raise ValueError("Format de page Casanea inattendu.")
            cursor = match.end()
            size = text_size.match(stream, cursor)
            if size:
                cursor = size.end() + int(size[1], 16)
                references["$" + match[1].decode()] = stream[size.end():cursor].decode()
                continue
            end = stream.find(b"\n", cursor)
            if end < 0:
                end = len(stream)
            line = stream[cursor:end]
            cursor = end + 1
            if b'"offers":[' in line and b'"currentPage":' in line:
                component = json.loads(line)
                props = component[3]
                if isinstance(props, dict) and "offers" in props and "currentPage" in props:
                    page = props
        if page is None:
            raise ValueError("Liste des locations introuvable dans la page publique.")
        return page, references


def positive_number(value):
    if type(value) in (int, float) and math.isfinite(value) and value > 0:
        return value
    return None


def https_url(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = urlsplit(value)
        return value if parsed.scheme == "https" and parsed.hostname else None
    except ValueError:
        return None


def first_photo(value):
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return None
    if isinstance(value, list):
        return next((url for url in value if https_url(url)), None)
    return None


def advertiser_type(advertiser, source, source_url):
    name = " ".join((advertiser or "").casefold().replace("’", "'").split())
    if name and name != (source or "").casefold():
        if name in {"particulier", "particulière", "de particulier à particulier"}:
            return "particulier"
        if name in {"professionnel", "professionnelle", "agence"} or re.match(r"agence immobilière\b", name):
            return "professionnel"
        # Sur ParuVendu, ce champ désigne l'annonceur ou un service de diffusion.
        if source == "ParuVendu" and (
            name in {"iad france", "optimhome", "primas immobilier", "safti"}
            or re.match(r"(?:citya|l[' ]adresse)\b", name)
        ):
            return "professionnel"
    if source == "Laforêt" and source_url:
        origin = urlsplit(source_url)
        if origin.hostname in {"www.laforet.com", "laforet.com"} and re.match(
            r"/agence-immobiliere/[^/]+/louer/", origin.path
        ):
            return "professionnel"
    return None


def listing(offer, references, repertoire=None):
    provider = offer["provider"]
    provider_id = str(offer["provider_offer_id"])
    identity = quote(provider, safe="") + "/" + quote(provider_id, safe="")
    advertiser = unescape(offer.get("source") or "").strip() or None
    source = PROVIDERS.get(provider, provider)
    if advertiser and advertiser.lower() == provider.lower():
        advertiser = source
    source_url = https_url(offer.get("url"))
    body = offer.get("body") or ""
    body = references.get(body, body)
    title = offer.get("subject") or ""
    title = unescape(references.get(title, title)).strip()
    body = unescape(body)
    photo = offer.get("images")
    if isinstance(photo, str):
        photo = references.get(photo, photo)
    price = positive_number(offer.get("price"))
    area = positive_number(offer.get("square"))
    timestamp = positive_number(offer.get("publication_date"))
    # Casanea garde des annonces que leur diffuseur ne lui montre plus : sa dernière vue est une date à part.
    source_seen = positive_number(offer.get("last_seen_date"))
    lat, lon = offer.get("latitude"), offer.get("longitude")
    if (type(lat) not in (int, float) or type(lon) not in (int, float)
            or not 48.80 <= lat <= 48.92 or not 2.20 <= lon <= 2.48):
        lat, lon = None, None
    exact = lat is not None and offer.get("exact_position") is True
    item = {
        "id": identity, "title": title,
        "price": price,
        "area": area,
        "rooms": positive_number(offer.get("rooms")),
        "postalCode": str(offer.get("zipcode") or ""),
        "lat": lat, "lon": lon,
        "exact": exact,
        "source": source, "advertiser": advertiser,
        "url": "https://www.casanea.fr/annonces/" + identity,
        "sourceUrl": source_url,
        "advertiserType": advertiser_type(advertiser, source, source_url),
        "image": first_photo(photo),
        "furnished": offer.get("furnished") if isinstance(offer.get("furnished"), bool) else None,
        **extract_listing_details(title, body, price, area),
        "published": datetime.fromtimestamp(timestamp, ZoneInfo("Europe/Paris")).date().isoformat() if timestamp else None,
        "sourceSeen": datetime.fromtimestamp(source_seen, ZoneInfo("Europe/Paris")).date().isoformat() if source_seen else None,
    }
    set_aside_unconfirmed_rent(item, title, body)
    note_conditions(item, title, body)
    if not exact and repertoire:
        # Sans position précise, la première voie de l’arrondissement citée dans l’annonce situe le logement.
        voies = voies_citees(title + " . " + body, item["postalCode"], repertoire)
        if voies:
            nom, code_postal, latitude, longitude, _ = voies[0]
            item.update(lat=latitude / 1e6, lon=longitude / 1e6, locationPrecision="street",
                        street=cle_voie_ban(code_postal, nom), streetSource="description")
    return item


def page_data(html, expected_page, repertoire=None):
    parser = OfferPage()
    parser.feed(html)
    parser.close()
    page, references = parser.extract()
    if page.get("citySlug") != "paris" or page.get("currentPage") != expected_page:
        raise ValueError(f"La page reçue ne correspond pas à la page {expected_page} de Paris.")
    if page["config"].get("urlSegment") != "location" or page["config"].get("housingUrlSegment") != "appartement":
        raise ValueError("La réponse ne correspond pas aux appartements en location.")
    stats, total_pages = page["stats"], page["totalPages"]
    total_offers = stats["totalOffers"]
    if (type(total_pages) is not int or total_pages < 0
            or type(total_offers) is not int or total_offers < 0
            or (total_offers > 0 and total_pages == 0)):
        raise ValueError(f"Totaux invalides à la page {expected_page}.")
    if not isinstance(page["offers"], list):
        raise ValueError(f"Liste de fiches invalide à la page {expected_page}.")
    offers = []
    for offer in page["offers"]:
        if (not isinstance(offer, dict) or not isinstance(offer.get("provider"), str)
                or not offer["provider"].strip() or type(offer.get("provider_offer_id")) not in (str, int)
                or not str(offer["provider_offer_id"]).strip()):
            raise ValueError(f"Fiche sans identifiant valide à la page {expected_page}.")
        offers.append(listing(offer, references, repertoire))
    return stats, total_pages, offers


def fetch(index):
    return fetch_url(INDEX if index == 1 else f"{INDEX}?page={index}")


def fetch_url(url):
    result = subprocess.run(
        ["curl", "--fail", "--silent", "--show-error", "--location", "--retry", "2",
         "--compressed", "--connect-timeout", "12", "--max-time", "30", url],
        stdout=subprocess.PIPE, check=True,
    )
    return result.stdout.decode("utf-8")


ROOM_LISTS = ("t1", "t2", "t3", "t4", "t5")


def fetch_rooms(slug):
    """Liste Casanea filtrée par nombre de pièces, lue indépendamment de la liste principale."""
    return fetch_url(f"{INDEX}/{slug}")


def room_lists_warning(reported_total, loader, delay):
    """Alerte si les listes T1 à T5 contiennent plus d’annonces que la liste principale.

    Casanea pourrait limiter la liste principale à 50 pages. Les listes par pièces sont
    calculées séparément : leur somme au-delà du total annoncé signale des fiches invisibles.
    """
    total = 0
    for slug in ROOM_LISTS:
        time.sleep(delay)
        stats, _, _ = page_data(loader(slug), 1)
        total += stats["totalOffers"]
    if total > reported_total:
        return (f"{total} annonces dans les listes T1 à T5 pour {reported_total} annoncées "
                "dans la liste principale. Casanea limite peut-être sa liste : "
                f"{total - reported_total} fiche(s) au moins échappent au relevé.")
    return None


class PaginationChanged(ValueError):
    pass


@dataclass
class CollectionProgress:
    attempt: int = 0
    pages_read: int = 0
    unique_count: int = 0
    total_pages: Optional[int] = None
    reported_total: Optional[int] = None

    def describe(self):
        if self.total_pages is None:
            return f"{self.pages_read} pages lues, {self.unique_count} fiches uniques, total annoncé indisponible."
        return (f"{self.pages_read}/{self.total_pages} pages lues, "
                f"{self.unique_count} fiches uniques, {self.reported_total} fiches annoncées.")


def collect_pages(max_pages, loader, delay, progress, repertoire=None):
    listings = {}
    stats, total_pages, offers = page_data(loader(1), 1, repertoire)
    reported_total = stats["totalOffers"]
    first_ids = [offer["id"] for offer in offers]
    observed_at = datetime.fromisoformat(stats["observedAt"].replace("Z", "+00:00"))
    if observed_at.tzinfo is None:
        raise ValueError("Fuseau horaire absent de la date d’observation Casanea.")
    limit = max(1, total_pages)
    if max_pages is not None:
        limit = min(limit, max_pages)
    for page_number in range(1, limit + 1):
        page_stats, current_total = stats, total_pages
        if page_number > 1:
            time.sleep(delay)
            page_stats, current_total, offers = page_data(loader(page_number), page_number, repertoire)
        progress.pages_read = page_number
        progress.total_pages = current_total
        progress.reported_total = page_stats["totalOffers"]
        for offer in offers:
            listings.setdefault(offer["id"], offer)
        progress.unique_count = len(listings)
        if current_total != total_pages or progress.reported_total != reported_total:
            raise PaginationChanged(f"Les totaux ont changé à la page {page_number} "
                                    f"(départ : {total_pages} pages, {reported_total} fiches).")
        if not offers and reported_total:
            raise PaginationChanged(f"La page {page_number} est vide malgré un total annoncé positif.")
    if max_pages is None:
        if len(listings) != reported_total:
            raise PaginationChanged("Le nombre de fiches uniques diffère du total annoncé.")
        if total_pages > 1:
            time.sleep(delay)
            last_stats, last_total, first_page = page_data(loader(1), 1)
            if (last_total != total_pages or last_stats["totalOffers"] != reported_total
                    or [offer["id"] for offer in first_page] != first_ids):
                raise PaginationChanged("La première page a changé pendant le relevé.")
    return {
        "asOf": observed_at.date().isoformat(), "observedAt": observed_at.isoformat(),
        "listingUrl": INDEX, "pagesFetched": progress.pages_read,
        "totalPages": total_pages, "reportedTotal": reported_total,
        "listings": list(listings.values()),
    }


def snapshot(max_pages=None, loader=fetch, delay=0.7, progress=None, repertoire=None):
    if max_pages is not None and max_pages <= 0:
        raise ValueError("--pages doit être positif.")
    started_at = datetime.now(timezone.utc)
    if progress is None:
        progress = CollectionProgress()
    for attempt in (1, 2):
        progress.attempt = attempt
        progress.pages_read = progress.unique_count = 0
        progress.total_pages = progress.reported_total = None
        try:
            result = collect_pages(max_pages, loader, delay, progress, repertoire)
        except PaginationChanged:
            if attempt == 2:
                raise
        else:
            result["sample"] = max_pages is not None
            result["collectionStartedAt"] = started_at.isoformat(timespec="microseconds")
            return result


CATALOGUE_PREFIX = "window.CATALOGUE = "


def read_catalogue(path):
    try:
        content = path.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return None
    if not content.startswith(CATALOGUE_PREFIX) or not content.endswith(";"):
        raise ValueError(f"Format du catalogue invalide : {path}")
    catalogue = json.loads(content[len(CATALOGUE_PREFIX):-1])
    if not isinstance(catalogue, dict) or not isinstance(catalogue.get("asOf"), str):
        raise ValueError(f"Date du relevé introuvable : {path}")
    return catalogue


def catalogue_path(directory, sample):
    filename = "catalogue-echantillon.js" if sample else "catalogue.js"
    return directory / filename


def is_obsolete(catalogue, previous):
    if previous is None:
        return False
    if date.fromisoformat(catalogue["asOf"]) < date.fromisoformat(previous["asOf"]):
        return True
    previous_observation = previous.get("observedAt")
    if previous_observation and datetime.fromisoformat(catalogue["observedAt"]) < datetime.fromisoformat(previous_observation):
        return True
    previous_start = previous.get("collectionStartedAt")
    return bool(previous_start and datetime.fromisoformat(catalogue["collectionStartedAt"])
                <= datetime.fromisoformat(previous_start))


def same_observation(catalogue, previous):
    return (previous is not None and catalogue["observedAt"] == previous.get("observedAt")
            and {item["id"]: item for item in catalogue["listings"]}
            == {item["id"]: item for item in previous["listings"]})


def known_rent(item, field, status):
    amount = positive_number(item.get(field))
    if amount is None and item.get("chargeStatus") == status:
        return positive_number(item.get("price"))
    return amount


def rent_drop(item, old, old_date):
    scope = item.get("priceScope")
    if scope not in ("room", "whole") or scope != old.get("priceScope"):
        return None
    for field, status in (("rentIncludingCharges", "CC"), ("rentExcludingCharges", "HC")):
        amount = known_rent(item, field, status)
        previous_amount = known_rent(old, field, status)
        if amount is not None and previous_amount is not None:
            if amount < previous_amount:
                return {"status": status, "previousAmount": previous_amount, "amount": amount,
                        "previousAsOf": old_date, "scope": scope}
            return None
    return None


def track_changes(catalogue, previous):
    old_items = {} if previous is None else {item["id"]: item for item in previous["listings"]}
    old_tracking = {} if previous is None else previous.get("tracking", {})
    first_seen = old_tracking.get("firstSeen", {}).copy()
    last_seen = old_tracking.get("lastSeen", {}).copy()
    if previous is not None:
        observed_at = previous.get("observedAt") or previous["asOf"]
        for identity in old_items:
            first_seen.setdefault(identity, observed_at)
            last_seen.setdefault(identity, observed_at)

    new_ids, rent_drop_ids = [], []
    rent_drops = old_tracking.get("rentDrops", {}).copy()
    present_ids = set()
    for item in catalogue["listings"]:
        identity = item["id"]
        present_ids.add(identity)
        last_seen[identity] = catalogue["observedAt"]
        if identity not in first_seen:
            first_seen[identity] = catalogue["observedAt"]
            if previous is not None:
                new_ids.append(identity)
        if identity in old_items:
            drop = rent_drop(item, old_items[identity], previous["asOf"])
            if drop is not None:
                rent_drop_ids.append(identity)
                rent_drops[identity] = drop

    # L’index Casanea permet de constater une absence. Un retrait exige un signal explicite.
    old_availability = old_tracking.get("unavailable", {})
    unavailable = {identity: old_availability.get(identity, "absent")
                   for identity in first_seen if identity not in present_ids}
    return {"firstSeen": first_seen, "lastSeen": last_seen, "unavailable": unavailable,
            "firstPublished": first_publications(catalogue["listings"], previous),
            "newIds": new_ids, "rentDropIds": rent_drop_ids, "rentDrops": rent_drops}


def save(catalogue, directory=None):
    if directory is None:
        directory = Path(__file__).resolve().parent
    destination = catalogue_path(directory, catalogue["sample"])
    temp_path = None
    try:
        # Le fichier de verrou garde le même inode entre les remplacements du catalogue.
        lock_path = destination.with_name("." + destination.name + ".lock")
        with lock_path.open("a") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            previous = read_catalogue(destination)
            if is_obsolete(catalogue, previous):
                return False
            if not catalogue["sample"]:
                if same_observation(catalogue, previous):
                    refresh_walking(directory, destination, previous["listings"])
                    return False
                catalogue = {**catalogue, "tracking": track_changes(catalogue, previous)}
            with NamedTemporaryFile(mode="w", encoding="utf-8", dir=destination.parent, delete=False) as output:
                temp_path = Path(output.name)
                output.write(CATALOGUE_PREFIX)
                json.dump(catalogue, output, ensure_ascii=False, separators=(",", ":"))
                output.write(";\n")
                output.flush()
                os.fsync(output.fileno())
            if not catalogue["sample"]:
                # Pendant le remplacement, les deux relevés utilisent le même cache de trajets.
                refresh_walking(directory, temp_path, catalogue["listings"], previous=destination)
            os.replace(temp_path, destination)
            return True
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def refresh_walking(directory, path=None, listings=None, previous=None, colocations=None):
    if listings is None:
        path = catalogue_path(directory, False)
        try:
            main = read_catalogue(path)
        except (OSError, ValueError) as error:
            print(f"Catalogue Casanea illisible pour le calcul piéton. {error}", file=sys.stderr)
            return
        listings = main["listings"] if main else []
    colocations = colocations or directory / "catalogue-colocs.js"
    try:
        colocs = scrapper.lire_catalogue(colocations)
    except (OSError, ValueError) as error:
        print(f"Catalogue La Carte des Colocs illisible pour le calcul piéton. {error}", file=sys.stderr)
        return
    try:
        if colocs is None:
            marche_locale.refresh(directory, path, listings, previous)
        else:
            marche_locale.refresh(directory, path, [*listings, *colocs["listings"]], previous, colocations)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"Temps de marche non recalculés. {error}", file=sys.stderr)


# Seule une lecture complète permet de constater qu’une annonce a disparu.
JOURS_ENTRE_RELECTURES = 7


def relecture_due(catalogue, now):
    """Motif d’une relecture complète de La Carte des Colocs, ou None."""
    if catalogue.get("readingVersion") != scrapper.VERSION_LECTURE:
        return "Nouvelle règle de lecture"
    dernier = catalogue.get("lastFullAt") or catalogue.get("firstFullWatchAt")
    if dernier and (now.date() - datetime.fromisoformat(dernier).date()).days >= JOURS_ENTRE_RELECTURES:
        return "Contrôle hebdomadaire des annonces disparues"
    return None


def refresh_colocs(directory, loader, *, veille=False):
    destination = directory / "catalogue-colocs.js"
    started_at = datetime.now(scrapper.PARIS)
    previous = scrapper.lire_catalogue(destination)
    initial = veille and not (previous or {}).get("firstFullWatchAt")
    if initial:
        print("Lecture du stock initial de La Carte des Colocs…", flush=True)
        listings, coverage = loader(directory, previous, started_at, complet=True)
    else:
        listings = None
        motif = relecture_due(previous, started_at) if previous else None
        if motif:
            print(f"{motif} : relecture complète de La Carte des Colocs…", flush=True)
            try:
                listings, coverage = loader(directory, previous, started_at, complet=True)
            except scrapper.Erreur as error:
                print(f"Relecture complète à reprendre au prochain passage. {error}", file=sys.stderr)
        if listings is None:
            print("Lecture des annonces récentes de La Carte des Colocs…", flush=True)
            listings, coverage = loader(directory, previous, started_at)

    def prepare(path):
        refresh_walking(directory, colocations=path)

    catalogue = scrapper.enregistrer(destination, listings, coverage, started_at, prepare,
                                     reference_veille=initial)
    if initial and not catalogue.get("firstFullWatchAt"):
        raise scrapper.Erreur("Relevé initial non enregistré, à retenter au prochain passage.")
    print(f"La Carte des Colocs : {coverage['lots']}/{coverage['lotsDisponibles']} page(s), "
          f"{len(listings)} fiche(s) parisienne(s) lue(s), {len(catalogue['listings'])} au catalogue.")


def describe_catalogue(path, label):
    try:
        catalogue = read_catalogue(path)
    except (OSError, ValueError) as error:
        print(f"{label} illisible à {path}. {error}", file=sys.stderr)
        return
    if catalogue is None:
        print(f"Aucun {label.lower()} à {path}.")
    else:
        print(f"{label} du {catalogue['asOf']} disponible à {path}.")
        if isinstance(tracking := catalogue.get("tracking"), dict):
            print(f"Bilan du relevé : {len(tracking.get('newIds', []))} nouveauté(s), "
                  f"{len(tracking.get('rentDropIds', []))} baisse(s) de loyer.")


def main(argv=None, *, loader=fetch, delay=0.7, directory=None, colocs_loader=None,
         room_loader=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pages", type=int, help="Nombre maximal de pages pour un échantillon")
    parser.add_argument("--veille", action="store_true", help="Passage quotidien de la veille Uchi")
    args = parser.parse_args(argv)
    if args.pages is not None and args.pages <= 0:
        parser.error("--pages doit être positif.")
    if directory is None:
        directory = Path(__file__).resolve().parent
    with collecte_exclusive(directory) as acquired:
        if not acquired:
            print("Une collecte Uchi est déjà en cours. Ce lancement est ignoré.")
            return 0
        code = actualiser(args.pages, loader, delay, directory, colocs_loader, veille=args.veille,
                          room_loader=room_loader)
        return code


def actualiser(pages, loader, delay, directory, colocs_loader, *, veille=False, room_loader=None):
    sample = pages is not None
    destination = catalogue_path(directory, sample)
    progress = CollectionProgress()
    code = 0
    try:
        repertoire = repertoire_voies(scrapper.charger_index(directory / "assets" / "adresses-paris.js"))
        result = snapshot(pages, loader, delay, progress, repertoire)
        saved = save(result, directory)
    except Exception as error:
        # Le relevé suivant doit pouvoir s’exécuter même si cette source échoue.
        print(f"Collecte interrompue. Casanea : {error}", file=sys.stderr)
        if not sample:
            consigner(directory, "casanea", error)
        code = 1
    else:
        warning = None
        if not sample and room_loader is not None:
            try:
                warning = room_lists_warning(result["reportedTotal"], room_loader, delay)
            except Exception as error:
                print(f"Contrôle des listes T1 à T5 impossible. {error}", file=sys.stderr)
            if warning:
                print(f"Alerte Casanea : {warning}", file=sys.stderr)
        if not sample and not consigner(directory, "casanea", warning=warning):
            code = 1
        if saved:
            print("Échantillon enregistré." if sample else "Catalogue complet actualisé.")
        else:
            print("Le dernier relevé enregistré est conservé (relevé identique ou plus ancien).")
    if progress.attempt == 2:
        print("Pagination relue depuis la première page. Bilan de la deuxième tentative.")
    print(progress.describe())
    describe_catalogue(destination, "Échantillon" if sample else "Catalogue complet")
    if sample:
        describe_catalogue(catalogue_path(directory, False), "Catalogue complet")
    elif colocs_loader is not None:
        try:
            refresh_colocs(directory, colocs_loader, veille=veille)
        except Exception as error:
            print(f"La Carte des Colocs : collecte interrompue, dernier relevé conservé. {error}", file=sys.stderr)
            consigner(directory, "colocs", error)
            code = 1
        else:
            if not consigner(directory, "colocs"):
                code = 1
    return code


if __name__ == "__main__":
    sys.exit(main(colocs_loader=scrapper.relever, room_loader=fetch_rooms))
