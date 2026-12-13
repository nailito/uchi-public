# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy", "osmium", "scipy", "shapely>=2"]
# ///
"""Prépare des trajets piétons locaux vers les entrées de métro d’Île-de-France Mobilités."""

import argparse
from collections import defaultdict
from dataclasses import dataclass
import gzip
import json
import math
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import perf_counter
import unicodedata
from urllib.request import urlopen

import numpy as np
import osmium
import shapely
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra
from shapely import LineString, Point, STRtree

from actualiser import read_catalogue
from marche_locale import ROUTE_PREFIX, position_key, precise_position
from scrapper import charger_index, lire_catalogue as read_colocs
from voies_paris import points_avec_trajet, voies_a_calculer

ROOT = Path(__file__).resolve().parent
API = "https://data.iledefrance-mobilites.fr/api/explore/v2.1/catalog/datasets/"
SPEED_KMH = 4.5
SNAP_LIMIT = 40
# Un point d’échantillon de rue ne garde que les accès à 30 minutes de marche ou moins.
STREET_LIMIT = 2250
WALKABLE = {
    "footway", "pedestrian", "living_street", "path", "track", "steps", "residential", "service",
    "unclassified", "tertiary", "secondary", "primary", "tertiary_link", "secondary_link", "primary_link", "road",
}
DENIED = {"no", "private", "customers", "permit", "agricultural", "forestry", "delivery", "military", "use_sidepath"}
ALLOWED = {"yes", "designated", "permissive", "official"}


def xy(lon, lat):
    return ((lon - 2.35) * 73169.9, (lat - 48.8566) * 111194.9)


def lonlat(point):
    return [point[0] / 73169.9 + 2.35, point[1] / 111194.9 + 48.8566]


def normalize(text):
    text = unicodedata.normalize("NFKD", text.casefold().replace("œ", "oe"))
    return "".join(char for char in text if char in "abcdefghijklmnopqrstuvwxyz0123456789")


def dataset(name, source):
    if isinstance(source, dict):
        return source[name]
    if source is not None:
        return json.loads((source / f"{name}.json").read_text())
    with urlopen(f"{API}{name}/exports/json", timeout=30) as response:
        payload = response.read()
    return json.loads(gzip.decompress(payload) if payload.startswith(b"\x1f\x8b") else payload)


def entrances_by_station(stations, source):
    if source is not None and source.is_file():
        with gzip.open(source, "rt", encoding="utf-8") as file:
            source = json.load(file)
    access = {str(a["accid"]): a for a in dataset("acces", source)
              if str(a["accisentry"]).lower() == "true" and a["accgeopoint"]}
    links = defaultdict(set)
    for relation in dataset("relations-acces", source):
        identity = str(relation["accid"])
        if identity in access:
            links[str(relation["zdaid"])].add(identity)
    metro_rows = defaultdict(set)
    for row in dataset("emplacement-des-gares-idf", source):
        if row["mode"] == "METRO" and row["id_ref_zda"]:
            for name in {row["nom_gares"], row["nom_zda"]} - {None, ""}:
                metro_rows[normalize(name), row["indice_lig"]].add(str(row["id_ref_zda"]))
    result = {}
    for station in stations:
        by_access = defaultdict(set)
        name = normalize(station["name"])
        for line in station["lines"]:
            for zone in metro_rows[name, line]:
                for identity in links[zone]:
                    by_access[identity].add(line)
        result[station["name"]] = by_access
    return access, result


def entrance_label(entry):
    number, name = entry["accshortname"], entry["accname"]
    if number:
        return f"Entrée {number} · {name}" if name else f"Entrée {number}"
    return name if name and normalize(name) != "entree" else f"Accès IDFM {entry['accid']}"


def pedestrians_allowed(tags):
    foot = tags.get("foot")
    return foot not in DENIED and (foot in ALLOWED or tags.get("access") not in DENIED)


class Streets(osmium.SimpleHandler):
    def __init__(self):
        super().__init__()
        self.points = {}
        self.edges = {}
        self.blocked = set()
        self.seine = []

    def node(self, node):
        if not pedestrians_allowed(node.tags) or node.tags.get("locked") == "yes":
            self.blocked.add(node.id)

    def way(self, way):
        tags = way.tags
        highway = tags.get("highway")
        name = tags.get("name", "")
        river = tags.get("waterway") == "river" and "seine" in normalize(name)
        walk = highway in WALKABLE or (highway in ("cycleway", "bridleway") and tags.get("foot") in ALLOWED)
        walk = (walk and pedestrians_allowed(tags) and tags.get("area") != "yes"
                and tags.get("indoor") != "yes" and tags.get("location") != "underground")
        if not (river or walk) or len(way.nodes) < 2 or any(not node.location.valid() for node in way.nodes):
            return
        coords = [xy(node.lon, node.lat) for node in way.nodes]
        if river:
            self.seine.append(LineString(coords))
        if not walk:
            return

        bridge = tags.get("bridge", "no") != "no"
        tunnel = tags.get("tunnel", "no") != "no"
        surface = tags.get("layer", "0") == "0" and not bridge and not tunnel
        for a, b, start, end in zip(way.nodes, list(way.nodes)[1:], coords, coords[1:]):
            if a.ref in self.blocked or b.ref in self.blocked or start == end:
                continue
            self.points[a.ref] = start
            self.points[b.ref] = end
            key = tuple(sorted((a.ref, b.ref)))
            self.edges[key] = (math.dist(start, end), surface, way.id, name, bridge)


@dataclass(frozen=True)
class Anchor:
    u: int
    v: int
    from_u: float
    from_v: float
    gap: float
    point: tuple


class WalkingGraph:
    def __init__(self, path):
        streets = Streets()
        streets.apply_file(str(path), locations=True)
        self.nodes = {node: i for i, node in enumerate(streets.points)}
        self.osm_nodes = list(streets.points)
        self.points = [streets.points[node] for node in self.osm_nodes]
        self.edges = streets.edges
        self.seine = STRtree(streets.seine)
        self.surface = [pair for pair, edge in self.edges.items() if edge[1]]
        self.segments = STRtree(shapely.linestrings([[streets.points[a], streets.points[b]] for a, b in self.surface]))

    def attach(self, lon, lat):
        point = Point(xy(lon, lat))
        idx = int(self.segments.nearest(point))
        segment = self.segments.geometries[idx]
        gap = point.distance(segment)
        if gap > SNAP_LIMIT:
            return None
        a, b = self.surface[idx]
        offset = segment.project(point)
        return Anchor(self.nodes[a], self.nodes[b], offset, segment.length - offset, gap, point.coords[0])

    def matrix(self, entrances):
        pairs = self.edges.keys()
        u = np.fromiter((self.nodes[a] for a, _ in pairs), dtype=np.int32, count=len(pairs))
        v = np.fromiter((self.nodes[b] for _, b in pairs), dtype=np.int32, count=len(pairs))
        weights = np.fromiter((edge[0] for edge in self.edges.values()), dtype=float, count=len(pairs))

        # Les accès sont des sources à sens unique. Ils ne relient pas deux tronçons entre eux.
        start = len(self.nodes)
        vertices = np.repeat(np.arange(start, start + len(entrances), dtype=np.int32), 2)
        ends = np.array([(a.u, a.v) for a in entrances], dtype=np.int32).ravel()
        offsets = np.array([(a.from_u + a.gap, a.from_v + a.gap) for a in entrances]).ravel()
        return csr_matrix((np.concatenate((weights, weights, offsets)),
                           (np.concatenate((u, v, vertices)), np.concatenate((v, u, ends)))),
                          shape=(start + len(entrances), start + len(entrances)))

    def edge(self, u, v):
        return self.edges[tuple(sorted((self.osm_nodes[u], self.osm_nodes[v])))]

    def projection(self, anchor):
        u, v = self.points[anchor.u], self.points[anchor.v]
        length = anchor.from_u + anchor.from_v
        return tuple(a + (b - a) * anchor.from_u / length for a, b in zip(u, v))

    def diagnostic(self, origin, destination, end, predecessors):
        segments = []
        points = [origin.point, self.projection(origin)]
        if end is not None:
            vertex = int(end)
            while vertex < len(self.nodes):
                points.append(self.points[vertex])
                previous = int(predecessors[vertex])
                if previous < len(self.nodes):
                    segments.append(self.edge(vertex, previous))
                vertex = previous
        points.extend((self.projection(destination), destination.point))
        bridges = [{"way": way, "name": name} for (_, _, way, name, bridge) in dict.fromkeys(segments) if bridge]
        return {
            "depart": lonlat(origin.point), "raccord_depart": lonlat(points[1]), "ecart_depart_m": round(origin.gap, 1),
            "voie_depart": self.edge(origin.u, origin.v)[2:4],
            "entree": lonlat(destination.point), "raccord_entree": lonlat(points[-2]), "ecart_entree_m": round(destination.gap, 1),
            "voie_arrivee": self.edge(destination.u, destination.v)[2:4],
            "ponts": bridges, "franchissements_seine": len(self.seine.query(LineString(points), predicate="crosses")),
        }


def prepare(pbf, stations, catalogues, idfm_directory, checks, index=None):
    start = perf_counter()
    access, by_station = entrances_by_station(stations, idfm_directory)
    graph = WalkingGraph(pbf)
    by_id = {}
    points = {}
    for catalogue in catalogues:
        for item in catalogue["listings"]:
            if precise_position(item):
                key = position_key(item)
                by_id[item["id"]] = key
                points[key] = (item["lon"], item["lat"])
    precise_keys = set(points)
    streets, listing_streets = voies_a_calculer(
        [item for catalogue in catalogues for item in catalogue["listings"]], index)
    street_keys = {}
    for street, samples in streets.items():
        keys_of_street = []
        for lat, lon in samples:
            key = position_key({"lat": lat, "lon": lon})
            points.setdefault(key, (lon, lat))
            keys_of_street.append(key)
        street_keys[street] = list(dict.fromkeys(keys_of_street))
    starts = {key: anchor for key, point in points.items() if (anchor := graph.attach(*point))}
    keys = list(starts)
    origin_u = np.array([a.u for a in starts.values()], dtype=np.int32)
    origin_v = np.array([a.v for a in starts.values()], dtype=np.int32)
    origin_cost_u = np.array([a.from_u + a.gap for a in starts.values()])
    origin_cost_v = np.array([a.from_v + a.gap for a in starts.values()])
    by_edge = defaultdict(list)
    for i, a in enumerate(starts.values()):
        by_edge[a.u, a.v].append((i, a))

    used = sorted({identity for entries in by_station.values() for identity in entries})
    targets = {identity: anchor for identity in used if (anchor := graph.attach(**access[identity]["accgeopoint"]))}
    target_indices = {identity: len(graph.nodes) + i for i, identity in enumerate(targets)}
    target_ids = list(targets)
    matrix = graph.matrix(list(targets.values()))
    routes = {key: [] for key in keys}
    descriptions, description_ids = [], {}
    diagnostics = {}
    station_count = 0
    print(f"Graphe et raccordement : {perf_counter() - start:.2f} s", flush=True)

    for station, incoming in by_station.items():
        # Regrouper les accès qui desservent exactement les mêmes lignes.
        groups = defaultdict(list)
        for identity, lines in incoming.items():
            if identity in targets:
                groups[tuple(sorted(lines))].append(identity)
        station_count += bool(groups)
        checked = {identity: by_id.get(identity) for identity, name in checks if name == station}

        for lines, entries in groups.items():
            distances, previous, sources = dijkstra(matrix, indices=[target_indices[i] for i in sorted(entries)],
                                                    min_only=True, return_predecessors=True)
            take_u = distances[origin_u] + origin_cost_u <= distances[origin_v] + origin_cost_v
            ends = np.where(take_u, origin_u, origin_v)
            lengths = distances[ends] + np.where(take_u, origin_cost_u, origin_cost_v)
            winners = sources[ends].copy()
            direct = set()
            for identity in entries:
                target = targets[identity]
                for i, source in by_edge[target.u, target.v]:
                    length = source.gap + target.gap + abs(source.from_u - target.from_u)
                    if length < lengths[i]:
                        lengths[i] = length
                        winners[i] = target_indices[identity]
                        direct.add(i)
            for i in np.flatnonzero(np.isfinite(lengths)):
                key = keys[i]
                identity = target_ids[winners[i] - len(graph.nodes)]
                entry_key = (station, lines, identity)
                if entry_key not in description_ids:
                    description_ids[entry_key] = len(descriptions)
                    descriptions.append([station, list(lines), entrance_label(access[identity]), identity])
                length = float(lengths[i])
                routes[key].append((round(length, 1), description_ids[entry_key]))
                for ad_id, check_key in checked.items():
                    if key == check_key and length < diagnostics.get((ad_id, station), {}).get("metres", math.inf):
                        diagnostics[ad_id, station] = {
                            "metres": round(length, 1), "acces_idfm": identity,
                            **graph.diagnostic(starts[key], targets[identity], None if i in direct else ends[i], previous),
                        }

    for catalogue in catalogues:
        precise = [item for item in catalogue["listings"] if item.get("exact") is True]
        coverage = sum(precise_position(item) and bool(routes.get(position_key(item))) for item in precise)
        print(f"Catalogue {catalogue['asOf']} : {coverage}/{len(precise)} positions précises avec un trajet "
              f"sur {len(catalogue['listings'])} annonces.")
    print(f"Entrées raccordées : {len(targets)}/{len(used)}, stations : {station_count}/{len(stations)}.")
    street_points = points_avec_trajet(street_keys, routes)
    kept_points = sum(map(len, street_points.values()))
    print(f"Voies : {len(street_keys)} calculées, {kept_points} points avec trajet "
          f"({sum(map(len, street_keys.values())) - kept_points} hors réseau écartés), "
          f"{len(listing_streets)} fiches rattachées.")
    for ad_id, station in checks:
        print(f"{ad_id}, {station} : {json.dumps(diagnostics.get((ad_id, station)), ensure_ascii=False)}")
    def kept(key):
        pairs = sorted(routes.get(key, ()))
        return pairs if key in precise_keys else [pair for pair in pairs if pair[0] <= STREET_LIMIT]

    return {"speedKmh": SPEED_KMH, "entrances": descriptions,
            "routes": {key: [value for pair in kept(key) for value in pair] for key in points},
            "streets": street_points, "listingStreets": listing_streets}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("osm", type=Path, help="Extrait OSM de Paris au format PBF")
    parser.add_argument("--catalogue", type=Path, action="append", help="Catalogue à préparer, option répétable")
    parser.add_argument("--colocs", type=Path, help="Catalogue La Carte des Colocs")
    parser.add_argument("--sortie", type=Path, default=ROOT / "assets" / "marche-metro.js", help="Fichier JS produit")
    parser.add_argument("--idfm", type=Path, help="Dossier des exports JSON IDFM ou fichier JSON groupé au format gzip")
    parser.add_argument("--verifier", nargs=2, action="append", default=[], metavar=("ANNONCE", "STATION"))
    args = parser.parse_args()
    start = perf_counter()
    if not (args.catalogue or args.colocs):
        args.catalogue = [ROOT / "catalogue.js"]
        if (ROOT / "catalogue-colocs.js").is_file():
            args.colocs = ROOT / "catalogue-colocs.js"
    catalogues = [read_catalogue(path) for path in args.catalogue or []]
    if args.colocs is not None:
        catalogues.append(read_colocs(args.colocs))
    if not catalogues or None in catalogues:
        parser.error("Catalogue introuvable.")
    stations = json.loads((ROOT / "geographie.js").read_text().split("=", 1)[1].strip().removesuffix(";"))["stations"]
    index = charger_index(ROOT / "assets" / "adresses-paris.js")
    result = prepare(args.osm, stations, catalogues, args.idfm, args.verifier, index)

    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=args.sortie.parent, delete=False) as output:
            temporary = Path(output.name)
            output.write("// Trajets dérivés d’OpenStreetMap (ODbL) et des accès d’Île-de-France Mobilités (Licence Ouverte).\n")
            output.write(ROUTE_PREFIX)
            json.dump(result, output, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
            output.write(";\n")
        os.replace(temporary, args.sortie)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    print(f"Préparation complète : {perf_counter() - start:.2f} s, {args.sortie.stat().st_size} octets.", flush=True)


if __name__ == "__main__":
    main()
