"""Préparation du fichier de trajets lors d’un relevé complet."""

from importlib.util import find_spec
import json
import math
from pathlib import Path
from shutil import which
import subprocess
import sys

from scrapper import charger_index
from voies_paris import voies_a_calculer

ROUTE_PREFIX = "window.UchiMarcheMetroData = "


def position_key(item):
    return ",".join(str(math.floor(item[key] * 1e7 + 0.5)) for key in ("lat", "lon"))


def precise_position(item):
    return item.get("exact") is True and all(type(item.get(k)) in (int, float) and math.isfinite(item[k])
                                             for k in ("lat", "lon"))


def _cached(path, table):
    try:
        text = path.read_text(encoding="utf-8")
        _, separator, payload = text.partition(ROUTE_PREFIX)
        return set(json.loads(payload.strip().removesuffix(";")).get(table) or ()) if separator else set()
    except (OSError, ValueError, AttributeError, TypeError):
        return set()


def cached_positions(path):
    return _cached(path, "routes")


def cached_streets(path):
    return _cached(path, "streets")


def preparation_command():
    script = Path(__file__).with_name("preparer_marche_metro.py")
    if all(find_spec(name) is not None for name in ("numpy", "osmium", "scipy", "shapely")):
        return [sys.executable, "-B", str(script)]
    uv = which("uv")
    if not uv:
        raise FileNotFoundError("uv est nécessaire pour charger le moteur de calcul piéton.")
    return [uv, "run", "--no-project", "--python", "3.12", "--script", str(script)]


def refresh(directory, catalogue_path, listings, previous=None, colocations=None):
    assets = directory / "assets"
    output = assets / "marche-metro.js"
    graph = assets / "marche-metro.osm.pbf"
    referential = assets / "marche-metro-idfm.json.gz"
    if not assets.is_dir():
        return
    positions = {position_key(item) for item in listings if precise_position(item)}
    streets, _ = voies_a_calculer(listings, charger_index(assets / "adresses-paris.js"))
    if positions <= cached_positions(output) and set(streets) <= cached_streets(output):
        return
    if not graph.is_file() or not referential.is_file():
        raise FileNotFoundError("Le graphe piéton ou le référentiel d’entrées manque dans assets.")

    command = preparation_command() + [str(graph), "--idfm", str(referential), "--sortie", str(output)]
    if previous is not None and previous.is_file():
        command.extend(("--catalogue", str(previous)))
    if catalogue_path is not None and catalogue_path.is_file():
        command.extend(("--catalogue", str(catalogue_path)))
    if colocations is not None:
        command.extend(("--colocs", str(colocations)))
    subprocess.run(command, check=True)
