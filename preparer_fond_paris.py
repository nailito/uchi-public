"""Préparer le fond local d'Uchi à partir d'un extrait OpenStreetMap (.osm.pbf).

Utilisation et dépendances dans assets/paris-pixel/PROVENANCE.md.
"""
import argparse
from collections import Counter, defaultdict
import json
import math
from pathlib import Path
import re

import numpy as np
import osmium
from affine import Affine
from PIL import Image, ImageDraw, ImageFilter
from rasterio.features import shapes
import shapely
from shapely.geometry import box, shape


LON, LAT = 2.3522, 48.8566
MX, MY = 111320 * math.cos(math.radians(LAT)), 111320
BBOX = (2.210, 48.802, 2.480, 48.916)
SIZE = 1000
OVERVIEW_AREA = {"water": 600, "park": 1600, "wood": 1600}
OVERVIEW_LINES = {"roadMajor", "road", "bridgeMajor", "rail", "stream"}
NAMED = {"water", "park", "wood", "roadMajor", "road", "street", "bridge", "bridgeMajor"}
TREE_HEIGHT = 8
RASTER_STEP = 4


def local(lon, lat):
    return ((lon - LON) * MX, (LAT - lat) * MY)


left, top = local(BBOX[0], BBOX[3])
right, bottom = local(BBOX[2], BBOX[1])
EXTENT = [math.floor(left), math.floor(top), math.ceil(right), math.ceil(bottom)]
CLIP = box(*EXTENT)


def number(value):
    match = re.match(r"^\s*(\d+(?:[.,]\d+)?)\s*(?:m|metres|meters)?\s*$", value or "")
    return float(match[1].replace(",", ".")) if match else None


def height(tags, kind):
    measured = number(tags.get("height"))
    if measured:
        return min(450, max(1, round(measured)))
    if kind == "tree":
        return TREE_HEIGHT
    levels = number(tags.get("building:levels"))
    if levels:
        return min(450, max(3, round(levels * 3)))
    use = tags.get("building")
    if use in {"garage", "garages", "shed", "roof", "hut", "kiosk", "service", "carport"}:
        return 3
    if use in {"warehouse", "retail", "industrial", "house", "detached", "school"}:
        return 8
    return 17


def area_kind(tags):
    if tags.get("building") not in (None, "no", "construction", "demolished", "ruins"):
        return "building"
    if tags.get("natural") in {"water", "bay"} or tags.get("waterway") == "riverbank" or tags.get("landuse") in {"reservoir", "basin"}:
        return "water"
    if tags.get("natural") in {"wood", "scrub"} or tags.get("landuse") == "forest":
        return "wood"
    if tags.get("leisure") in {"park", "garden", "common", "golf_course", "pitch", "recreation_ground", "nature_reserve"} or tags.get("landuse") in {"grass", "meadow", "village_green", "recreation_ground", "cemetery", "allotments"} or tags.get("natural") in {"grassland", "heath"}:
        return "park"
    return None


def line_kind(tags):
    if tags.get("area") == "yes" or tags.get("tunnel") not in (None, "no"):
        return None
    road = tags.get("highway")
    if road in {"motorway", "trunk", "primary", "secondary", "motorway_link", "trunk_link", "primary_link", "secondary_link"}:
        kind = "roadMajor"
    elif road in {"tertiary", "tertiary_link"}:
        kind = "road"
    elif road in {"residential", "unclassified", "living_street", "pedestrian", "service"}:
        kind = "street"
    elif road in {"path", "footway", "cycleway", "steps", "track", "bridleway"}:
        kind = "path"
    elif tags.get("railway") in {"rail", "light_rail", "tram", "narrow_gauge"}:
        return "rail"
    elif tags.get("waterway") in {"canal", "river", "drain", "stream"}:
        return "stream"
    else:
        return None
    if tags.get("bridge") not in (None, "no"):
        return "bridgeMajor" if kind in {"roadMajor", "road"} else "bridge"
    return kind


def components(geometry, polygon):
    wanted = "Polygon" if polygon else "LineString"
    if geometry.geom_type == wanted and not geometry.is_empty:
        yield geometry
    elif hasattr(geometry, "geoms"):
        for part in geometry.geoms:
            yield from components(part, polygon)


def path(coords):
    result = []
    previous = None
    for x, y in coords:
        pt = (round(x), round(y))
        if pt != previous:
            result.extend(pt)
        previous = pt
    return result


def paths(geometry, polygon):
    if not polygon:
        line = path(geometry.coords)
        return [line] if len(line) >= 4 else []
    outer = path(geometry.exterior.coords)
    if len(outer) < 8:
        return []
    rings = [outer]
    for inner in geometry.interiors:
        ring = path(inner.coords)
        if len(ring) >= 8:
            rings.append(ring)
    return rings


class Dataset:
    def __init__(self):
        self.cells = defaultdict(list)
        self.overview, self.tall = [], []
        self.counts = Counter()
        self.next_id = 0
        width = math.ceil((EXTENT[2] - EXTENT[0]) / RASTER_STEP)
        height_px = math.ceil((EXTENT[3] - EXTENT[1]) / RASTER_STEP)
        self.mask = Image.new("L", (width, height_px))
        self.draw = ImageDraw.Draw(self.mask)

    def record(self, kind, z, geometry, polygon, name):
        encoded = paths(geometry, polygon)
        if not encoded:
            return
        self.next_id += 1
        feature = [kind, self.next_id, z, encoded]
        if name and kind in NAMED:
            feature.append(name)
        x0, y0, x1, y1 = geometry.bounds
        for i in range(math.floor(x0 / SIZE), math.floor(x1 / SIZE) + 1):
            for j in range(math.floor(y0 / SIZE), math.floor(y1 / SIZE) + 1):
                self.cells[f"{i}_{j}"].append(feature)
        self.counts[kind] += 1
        if kind == "building":
            if z > 65:
                self.tall.append(feature)
            for idx, ring in enumerate(encoded):
                pixels = [((x - EXTENT[0]) / RASTER_STEP, (y - EXTENT[1]) / RASTER_STEP)
                          for x, y in zip(ring[::2], ring[1::2])]
                self.draw.polygon(pixels, fill=255 if idx == 0 else 0)
        elif (kind in OVERVIEW_AREA and geometry.area >= OVERVIEW_AREA[kind]) or kind in OVERVIEW_LINES:
            general = paths(geometry.simplify(5, preserve_topology=True), polygon)
            if general:
                self.overview.append([kind, self.next_id, z, general, *feature[4:]])

    def geometry(self, geometry, kind, z, name, polygon):
        geometry = shapely.transform(geometry, local, interleaved=False)
        x0, y0, x1, y1 = geometry.bounds
        if x0 < EXTENT[0] or y0 < EXTENT[1] or x1 > EXTENT[2] or y1 > EXTENT[3]:
            if not geometry.is_valid:
                geometry = shapely.make_valid(geometry)
            geometry = geometry.intersection(CLIP)
        tolerance = 0.55 if kind == "building" else 0.8
        for geom in components(geometry.simplify(tolerance), polygon):
            self.record(kind, z, geom, polygon, name)

    def tree(self, node):
        x, y = local(node.location.lon, node.location.lat)
        if not (EXTENT[0] <= x <= EXTENT[2] and EXTENT[1] <= y <= EXTENT[3]):
            return
        x, y = round(x), round(y)
        self.next_id += 1
        feature = ["tree", self.next_id, height(node.tags, "tree"), [[x, y]]]
        self.cells[f"{x // SIZE}_{y // SIZE}"].append(feature)
        self.counts["tree"] += 1

    def urban(self):
        # Relier les toits voisins tout en laissant les grandes rues ouvertes.
        mask = self.mask.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.MinFilter(3))
        raster = np.asarray(mask, dtype="uint8")
        transform = Affine(RASTER_STEP, 0, EXTENT[0], 0, RASTER_STEP, EXTENT[1])
        # Des lots contigus limitent la taille des îlots densément bâtis.
        for row in range(0, mask.height, 250):
            for col in range(0, mask.width, 250):
                tile = raster[row:row+250, col:col+250]
                tile_transform = transform * Affine.translation(col, row)
                for raw, _ in shapes(tile, mask=(tile > 0), transform=tile_transform):
                    footprint = shape(raw).simplify(7)
                    if footprint.area < 460:
                        continue
                    rings = paths(footprint, True)
                    if rings:
                        self.next_id += 1
                        self.overview.append(["urban", self.next_id, 0, rings])

    def write(self, dest, timestamp):
        dest.mkdir(parents=True, exist_ok=True)
        cells_dir = dest / "cells"
        cells_dir.mkdir(exist_ok=True)
        def compact(data):
            return json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        for key, features in self.cells.items():
            (cells_dir / f"{key}.js").write_text(
                f'window.UchiPixelData.detail["{key}"]=' + compact(features) + ";\n", encoding="utf-8")
        manifest = dict(origin=[LON, LAT], metres=[MX, MY], extent=EXTENT, size=SIZE,
                        cells=sorted(self.cells), detail={}, tall=self.tall,
                        osmTimestamp=timestamp, counts=dict(self.counts))
        (dest / "manifest.js").write_text("window.UchiPixelData=" + compact(manifest) + ";\n", encoding="utf-8")
        # La vue générale pèse plus de 1 Mo compressée : la carte la charge après la liste.
        (dest / "overview.js").write_text("window.UchiPixelData.overview=" + compact(self.overview) + ";\n", encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("pbf", type=Path)
    ap.add_argument("--sortie", type=Path, default=Path(__file__).resolve().parent / "assets/paris-pixel")
    args = ap.parse_args()
    data = Dataset()
    factory = osmium.geom.WKBFactory()
    keys = ["building", "highway", "railway", "natural", "waterway", "landuse", "leisure"]
    processor = (osmium.FileProcessor(args.pbf).with_areas(osmium.filter.KeyFilter(*keys))
                 .with_filter(osmium.filter.KeyFilter(*keys)))
    errors = 0
    for obj in processor:
        if obj.is_node():
            if obj.tags.get("natural") == "tree":
                data.tree(obj)
            continue
        if obj.is_area():
            kind = area_kind(obj.tags)
        elif obj.is_way():
            kind = line_kind(obj.tags)
        else:
            continue
        if not kind:
            continue
        try:
            polygon = obj.is_area()
            wkb = factory.create_multipolygon(obj) if polygon else factory.create_linestring(obj)
            geometry = shapely.from_wkb(bytes.fromhex(wkb))
            z = height(obj.tags, kind) if kind == "building" else 0
            data.geometry(geometry, kind, z, obj.tags.get("name"), polygon)
        except (shapely.GEOSException, RuntimeError, ValueError) as exc:
            if errors < 3:
                print(f"Géométrie ignorée {obj.type_str()}/{obj.id}: {exc}", flush=True)
            errors += 1
    print("Géométries", data.counts, "inexploitables", errors, flush=True)
    data.urban()
    header = processor.header
    timestamp = header.get("osmosis_replication_timestamp") or header.get("timestamp")
    data.write(args.sortie, timestamp)
    print(f"{len(data.cells)} cellules, {len(data.overview)} géométries de vue générale.")


if __name__ == "__main__":
    main()
