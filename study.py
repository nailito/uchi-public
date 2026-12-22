"""Étude temporaire des sources sur un runner GitHub. Seuls des agrégats entiers vont sur stdout.

Les deux catalogues privés sont lus en mémoire, en GET seulement. Chaque sonde tourne dans un
processus séparé, sans DATA_TOKEN, dont la sortie reste dans un tube.
"""
import base64
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import parse_qsl, urlencode, urlsplit

ROOT = Path(__file__).resolve().parent
SOURCES = ("pap", "seloger", "jinka")
CATALOGUES = ("catalogue.js", "catalogue-colocs.js")
FIELDS = ("url", "origin_url", "rent", "charges", "area", "postcode", "address", "district",
          "date", "kind", "advertiser", "rooms", "description")
# Mots suivis d'au plus deux chiffres (req1, century21), puis un éventuel code HTTP.
METRIC_NAME = re.compile(r"(?=.{1,40}$)[a-z]+\d{0,2}(_[a-z]+\d{0,2}){0,5}(_[1-5](\d\d|xx))?")
MAX_METRICS = 160
MAX_ROWS = 2000
MAX_OUTPUT = 20_000_000
MAX_COUNT = 10_000_000
TIMEOUT = 300


def read_catalogues(token):
    """Lit les deux catalogues et rien d'autre. Aucune écriture."""
    sys.path.append(str(ROOT))
    from collection import BRANCH, Store, decode

    store = Store(token)
    commit = store.request("/git/ref/heads/" + BRANCH)["object"]["sha"]
    tree = store.request("/git/commits/" + commit)["tree"]["sha"]
    entries = store.request("/git/trees/" + tree + "?recursive=1")
    if entries["truncated"]:
        raise ValueError("Incomplete tree")
    files = {item["path"]: item["sha"] for item in entries["tree"] if item["path"] in CATALOGUES}
    listings = []
    for name in CATALOGUES:
        blob = store.request("/git/blobs/" + files[name])
        listings += decode(base64.b64decode(blob["content"]), name)["listings"]
    return listings


def child(name):
    """Exécute une sonde. Tout ce qu'elle afficherait est jeté, le résultat part dans le tube."""
    channel = os.fdopen(os.dup(1), "w", encoding="utf-8")
    null = os.open(os.devnull, os.O_WRONLY)
    os.dup2(null, 1)
    os.dup2(null, 2)
    spec = importlib.util.spec_from_file_location("probe_" + name, ROOT / f"probe_{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.path.append(str(ROOT))
    spec.loader.exec_module(module)
    # Relevées avant la sonde : des clés tirées des pages ne peuvent pas s'y ajouter.
    keys = [key for key in getattr(module, "METRIC_KEYS", ()) if isinstance(key, str)]
    result = module.probe()
    channel.write(json.dumps({"keys": keys, "result": result}))
    channel.close()


def run_probe(name):
    """(statut fixe, réponse ou None)."""
    if not (ROOT / f"probe_{name}.py").is_file():
        return "absent", None
    env = {k: os.environ[k] for k in ("PATH", "HOME", "LANG", "TMPDIR") if k in os.environ}
    try:
        run = subprocess.run([sys.executable, "-I", "-B", str(Path(__file__).resolve()), "--probe", name],
                             env=env, cwd=str(ROOT), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        return "timeout", None
    except OSError:
        return "failed", None
    if run.returncode:
        return "failed", None
    try:
        if len(run.stdout) > MAX_OUTPUT:
            raise ValueError
        payload = json.loads(run.stdout)
        result = payload["result"]
        if (not isinstance(result["rows"], list) or len(result["rows"]) > MAX_ROWS
                or not all(isinstance(row, dict) for row in result["rows"])
                or not isinstance(result["metrics"], dict)):
            raise ValueError
    except (ValueError, KeyError, TypeError, RecursionError):
        return "invalid", None
    return "ok", payload


def count(value):
    return value if type(value) is int and 0 <= value <= MAX_COUNT else None


def number(value):
    return value if type(value) in (int, float) and math.isfinite(value) and value > 0 else None


def link(value):
    if not isinstance(value, str):
        return None
    try:
        url = urlsplit(value.strip())
        host = (url.hostname or "").removeprefix("www.")
        if url.scheme not in ("http", "https") or not host or not url.path.strip("/") and not url.query:
            return None
        query = urlencode(sorted((k, v) for k, v in parse_qsl(url.query, keep_blank_values=True)
                                 if not k.startswith("utm_") and k not in ("gclid", "fbclid")))
    except ValueError:
        return None
    return host + url.path.rstrip("/") + ("?" + query if query else "")


def postcode(value):
    text = str(value).strip() if type(value) in (str, int) else ""
    return text if re.fullmatch(r"\d{5}", text) else None


def paris(code):
    return bool(code) and bool(re.fullmatch(r"750(0[1-9]|1\d|20)|75116", code))


def item(links, code, rents, areas):
    return {"links": {x for x in map(link, links) if x}, "postcode": postcode(code),
            "rents": [x for x in map(number, rents) if x], "areas": [x for x in map(number, areas) if x]}


def from_row(row):
    return item((row.get("url"), row.get("origin_url")), row.get("postcode"), (row.get("rent"),), (row.get("area"),))


def from_catalogue(row):
    room = row.get("priceScope") == "room"
    return item((row.get("url"), row.get("sourceUrl")), row.get("postalCode"),
                (row.get("price"), row.get("rentIncludingCharges"), row.get("rentExcludingCharges")),
                (row.get("privateArea") if room and row.get("privateArea") else row.get("area"),))


def filled(row, field):
    value = row.get(field)
    if field == "charges":
        return type(value) in (int, float) and math.isfinite(value) and value >= 0
    if field in ("rent", "area", "rooms"):
        return number(value) is not None
    if field in ("url", "origin_url"):
        return link(value) is not None
    if field == "postcode":
        return postcode(value) is not None
    if type(value) is int:
        return value > 0
    return isinstance(value, str) and bool(value.strip())


def deduplicate(rows):
    """Même lien, ou sans lien une ligne entièrement identique."""
    seen, unique = set(), []
    for row in rows:
        keys = {x for x in (link(row.get("url")), link(row.get("origin_url"))) if x}
        if not keys and any(filled(row, f) for f in FIELDS):
            keys = {json.dumps([row.get(f) for f in FIELDS], sort_keys=True, default=str)}
        if keys & seen:
            seen |= keys
            continue
        seen |= keys
        unique.append(row)
    return unique


def compare(candidates, references):
    """Chaque candidat tombe dans une seule case."""
    links = set().union(*(ref["links"] for ref in references)) if references else set()
    by_code = {}
    for ref in references:
        by_code.setdefault(ref["postcode"], []).append(ref)
    result = dict.fromkeys(("same_link", "weak_match", "unmatched", "incomparable"), 0)
    for candidate in candidates:
        if candidate["links"] & links:
            result["same_link"] += 1
        elif not (candidate["postcode"] and candidate["rents"] and candidate["areas"]):
            result["incomparable"] += 1
        elif any(abs(a - b) <= 15 for ref in by_code.get(candidate["postcode"], ())
                 if any(abs(c - d) <= 1 for c in candidate["areas"] for d in ref["areas"])
                 for a in candidate["rents"] for b in ref["rents"]):
            result["weak_match"] += 1
        else:
            result["unmatched"] += 1
    return result


def comparable(ref):
    return bool(ref["postcode"] and ref["rents"] and ref["areas"])


def describe(references):
    """Une référence sans ligne comparable n'est pas disponible : rien ne se mesure contre elle."""
    usable = sum(map(comparable, references))
    return {"available": int(usable > 0), "rows": len(references), "comparable": usable,
            "linked": sum(bool(ref["links"]) for ref in references)}


def jinka_gain(samples, uchi):
    """Un bloc vs_* absent veut dire « non mesuré », jamais « aucun recouvrement »."""
    jinka = [c for c in samples["jinka"] if paris(c["postcode"])]
    references = {name: samples.get(name, []) for name in ("pap", "seloger")}
    if uchi is not None:
        references["uchi"] = uchi
    gain = {"candidates": len(jinka), "references": {name: describe(refs) for name, refs in references.items()}}
    usable = {name for name, state in gain["references"].items() if state["available"]}
    if not jinka:
        return gain
    for name in usable:
        gain["vs_" + name] = compare(jinka, references[name])
    others = [c for name in ("pap", "seloger") if name in usable for c in references[name]]
    if others:
        gain["vs_pap_seloger"] = compare(jinka, others)
        if "uchi" in usable:
            gain["vs_pap_seloger_uchi"] = compare(jinka, others + uchi)
    return gain


def safe_metrics(payload):
    metrics = payload["result"]["metrics"]
    declared = payload.get("keys") if isinstance(payload.get("keys"), list) else []
    allowed = [k for k in declared if isinstance(k, str) and METRIC_NAME.fullmatch(k)][:MAX_METRICS]
    kept = {k: count(metrics[k]) for k in allowed if k in metrics and count(metrics[k]) is not None}
    return kept, len(metrics) - len(kept)


def summarize(results, catalogue):
    """results : {source: (statut, réponse)}. catalogue : liste ou None. Aucune chaîne venue des données."""
    uchi = None if catalogue is None else [from_catalogue(x) for x in catalogue if isinstance(x, dict)]
    report = {"uchi": {"available": int(uchi is not None), "listings": len(uchi or ())}, "sources": {}}
    samples = {}
    for name in SOURCES:
        status, payload = results.get(name, ("absent", None))
        entry = report["sources"][name] = {"status": status}
        if status != "ok":
            continue
        rows = payload["result"]["rows"]
        unique = deduplicate(rows)
        candidates = [from_row(row) for row in unique]
        samples[name] = candidates
        entry["total"] = count(payload["result"].get("total"))
        entry["rows"], entry["unique"] = len(rows), len(unique)
        entry["paris"] = sum(paris(c["postcode"]) for c in candidates)
        entry["coverage"] = {f: sum(filled(row, f) for row in unique) for f in FIELDS}
        entry["metrics"], entry["metrics_rejected"] = safe_metrics(payload)
        if uchi is not None:
            entry["vs_uchi"] = compare(candidates, uchi)
            entry["paris_vs_uchi"] = compare([c for c in candidates if paris(c["postcode"])], uchi)
    if "jinka" in samples:
        report["jinka_paris_gain"] = jinka_gain(samples, uchi)
    return report


def main():
    if os.environ.get("GITHUB_ACTIONS") != "true":
        print("Use a GitHub-hosted runner")
        return 1
    token = os.environ.pop("DATA_TOKEN", "")
    try:
        if not token:
            raise ValueError
        catalogue = read_catalogues(token)
    except Exception:
        # Sans Uchi l'étude ne compare rien : aucune requête aux sites.
        print("Private store access failed")
        return 1
    finally:
        token = None
    report = summarize({name: run_probe(name) for name in SOURCES}, catalogue)
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--probe" and sys.argv[2] in SOURCES:
        os.environ.pop("DATA_TOKEN", None)
        child(sys.argv[2])
    else:
        try:
            code = main()
        except Exception:
            print("Study failed. No raw diagnostics in public logs.")
            code = 1
        sys.exit(code)
