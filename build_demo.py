"""Build a self-contained synthetic demo. Never read a live rental catalogue."""
from datetime import date
import json
from pathlib import Path
import shutil
import tempfile

ROOT = Path(__file__).resolve().parent
# Fictional rentals near public landmarks, with no private address or contact.
EXAMPLES = [
    ("Studio des lucioles", "75011", 48.8579, 2.3801, 885, 21, 1, None),
    ("Deux pièces Indigo", "75014", 48.8327, 2.3261, 1390, 40, 2, None),
    ("Studio Églantine", "75005", 48.8448, 2.3514, 975, 25, 1, None),
    ("Atelier Mistral", "75019", 48.8829, 2.3702, 1180, 32, 2, None),
    ("Colocation Pastel", "75018", 48.8919, 2.3441, 765, 72, 4, 12),
    ("Colocation Garance", "75012", 48.8448, 2.3737, 810, 68, 3, 14),
    ("Colocation Horizon", "75020", 48.8651, 2.3985, 725, 86, 5, 11),
    ("Colocation Alizé", "75013", 48.8282, 2.3674, 785, 74, 4, 13),
]


def examples():
    for i, (name, district, lat, lon, price, area, rooms, private) in enumerate(EXAMPLES):
        yield dict(id=f"demo/{i}", title=name, postalCode=district, lat=lat, lon=lon,
                   exact=True, price=price, rentIncludingCharges=price, chargeStatus="CC",
                   priceScope="room" if private else "whole", area=area, totalArea=area,
                   rooms=rooms, privateArea=private, type="colocation" if private else "entier",
                   source="Démo", origin="Démo", published=date.today().isoformat(),
                   url="")


def copy_ui(target):
    for name in (ROOT / "public-files.txt").read_text().splitlines():
        p = Path(name)
        if p.is_absolute() or ".." in p.parts:
            raise ValueError("Invalid asset path")
        if p.parts[0] == "assets" and p.suffix in {".js", ".css", ".woff2", ".ttf", ".txt", ".md"}:
            pass
        elif len(p.parts) != 1 or (p.suffix not in {".js", ".css"} and name not in {"index.html", "NOTICE.md"}):
            continue
        dest = target / p
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / p, dest)


def build(target):
    target.mkdir()
    copy_ui(target)
    today = date.today().isoformat()
    rows = list(examples())
    for name, variable, items in [("catalogue", "CATALOGUE", rows[:4]),
                                  ("catalogue-colocs", "UchiColocs", rows[4:])]:
        payload = dict(demo=True, asOf=today, observedAt=today + "T12:00:00Z", listings=items,
                       reportedTotal=len(items), pagesFetched=1, totalPages=1,
                       listingUrl="https://example.org/", tracking={"newIds": [items[0]["id"]]})
        (target / (name + ".js")).write_text(f"window.{variable} = " + json.dumps(payload) + ";\n")
    (target / "suivi-releves.js").write_text("window.UchiSuiviReleves = {};\n")
    shutil.copyfile(ROOT / "examples/routes.js", target / "assets/marche-metro.js")
    page = target / "index.html"
    page.write_text(page.read_text().replace("Ma carte des locations", "Démo · annonces fictives")
                    .replace("Locations à Paris", "Démo · annonces fictives"))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir=ROOT) as folder:
        site = Path(folder) / "site"
        build(site)
        dest = ROOT / "demo"
        if dest.exists():
            raise SystemExit("demo/ already exists. Choose a clean checkout or move the old build.")
        site.rename(dest)
