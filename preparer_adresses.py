"""Préparer l’index de Paris à partir du CSV historique départemental de la BAN."""

import argparse
import csv
import gzip
import hashlib
import json
import os
import tempfile
from collections import defaultdict
from datetime import date
from pathlib import Path
from statistics import median


def build(source, version):
    streets = defaultdict(list)
    districts = set()
    with gzip.open(source, "rt", encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream, delimiter=";"):
            district = int(row["code_insee"]) - 75100
            if not 1 <= district <= 20:
                raise ValueError(f"Code INSEE inattendu : {row['code_insee']}")
            postcode = row["code_postal"]
            if postcode != str(75000 + district) and (district, postcode) != (16, "75116"):
                raise ValueError(f"Code postal inattendu : {postcode}")
            number = int(row["numero"])
            suffix = row["rep"].strip().upper()
            name = row["nom_voie"].strip()
            lat, lon = float(row["lat"]), float(row["lon"])
            if not (name and 48.80 < lat < 48.92 and 2.20 < lon < 2.49):
                raise ValueError(f"Adresse incomplète ou hors de Paris : {row['id']}")
            streets[name, postcode].append((number, suffix, round(lat * 1e6), round(lon * 1e6)))
            districts.add(district)
    if districts != set(range(1, 21)):
        raise ValueError("Le fichier doit couvrir les vingt arrondissements.")
    records = []
    for (name, postcode), entries in sorted(streets.items()):
        entries.sort()
        mid_lat = median(p[2] for p in entries)
        mid_lon = median(p[3] for p in entries)
        # Le repère d'une voie est un point BAN proche du milieu de son secteur postal.
        _, _, lat0, lon0 = min(entries, key=lambda p: (p[2] - mid_lat)**2 + (0.66 * (p[3] - mid_lon))**2)
        houses = []
        for number, suffix, lat, lon in entries:
            house = f"{number}{suffix}" if suffix else number
            houses.extend((house, lat - lat0, lon - lon0))
        records.append([name, postcode, lat0, lon0, houses])
    return {
        "version": version, "sourceSha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "count": sum(len(points) for points in streets.values()), "streets": records
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Fichier adresses-75.csv.gz")
    parser.add_argument("--date", required=True, type=date.fromisoformat, help="Date de la version de la BAN")
    parser.add_argument("--sortie", type=Path, default=Path(__file__).parent / "assets/adresses-paris.js")
    args = parser.parse_args()
    data = build(args.source, args.date.isoformat())
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=args.sortie.parent, delete=False) as out:
        try:
            out.write("window.UchiAdressesParis=")
            json.dump(data, out, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
            out.write(";\n")
        except BaseException:
            Path(out.name).unlink(missing_ok=True)
            raise
    os.chmod(out.name, 0o644)
    os.replace(out.name, args.sortie)
    print(f"{data['count']} adresses, {len(data['streets'])} couples voie/code postal.")


if __name__ == "__main__":
    main()
