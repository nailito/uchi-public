"""Build the rental map on an ephemeral runner. Only aggregate counts go to stdout."""
import argparse
import base64
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from urllib.request import HTTPRedirectHandler, Request, build_opener

from build_demo import copy_ui

ROOT = Path(__file__).resolve().parent
FILES = {
    "catalogue.js": "CATALOGUE",
    "catalogue-colocs.js": "UchiColocs",
    "assets/marche-metro.js": "UchiMarcheMetroData",
    "suivi-releves.js": "UchiSuiviReleves",
}
BRANCH = "donnees"
# Search profile kept in private storage, read here and never written back.
PROFILE = "profil.json"
EXPORT = "ia"
NOT_FOUND = "<!doctype html><meta charset=utf-8><title>Uchi</title><p>Page introuvable.</p>\n"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class Store:
    exported = frozenset()

    def __init__(self, token):
        self.token = token
        self.client = build_opener(NoRedirect())
        self.base = "https://api.github.com/repos/" + os.environ["GITHUB_REPOSITORY_OWNER"] + "/uchi"
        info = self.request("")
        if not info["private"] or not info["permissions"]["push"]:
            raise ValueError("A private writable store is required")

    def request(self, path, body=None, method=None):
        data = json.dumps(body).encode() if body is not None else None
        req = Request(self.base + path, data=data, method=method, headers={
            "Authorization": "Bearer " + self.token, "Content-Type": "application/json",
            "Accept": "application/vnd.github+json", "User-Agent": "Uchi-Map-Build"})
        with self.client.open(req, timeout=60) as response:
            return json.load(response)

    def restore(self, root):
        parent = self.request("/git/ref/heads/" + BRANCH)["object"]["sha"]
        tree = self.request("/git/commits/" + parent)["tree"]["sha"]
        entries = self.request("/git/trees/" + tree + "?recursive=1")
        if entries["truncated"]:
            raise ValueError("Incomplete tree")
        files = {item["path"]: item["sha"] for item in entries["tree"] if item["mode"] == "100644"}
        for name in FILES:
            blob = self.request("/git/blobs/" + files[name])
            raw = base64.b64decode(blob["content"])
            decode(raw, name)
            (root / name).write_bytes(raw)
        if PROFILE in files:
            (root / PROFILE).write_bytes(base64.b64decode(self.request("/git/blobs/" + files[PROFILE])["content"]))
        self.exported = {path for path in files if path.startswith(EXPORT + "/")}
        return parent, tree

    def save(self, root, parent, tree):
        """Commit the snapshot and its export together. False when the export had to be left out."""
        changes = []
        for name in FILES:
            raw = (root / name).read_bytes()
            decode(raw, name)
            blob = self.request("/git/blobs", {"content": base64.b64encode(raw).decode(), "encoding": "base64"})
            changes.append(dict(path=name, mode="100644", type="blob", sha=blob["sha"]))
        pages = {path.relative_to(root).as_posix(): path.read_text(encoding="utf-8")
                 for path in sorted((root / EXPORT).rglob("*")) if path.is_file()}
        export = [dict(path=name, mode="100644", type="blob", content=text) for name, text in pages.items()]
        if pages:
            export += [dict(path=name, mode="100644", type="blob", sha=None) for name in sorted(self.exported - pages.keys())]
        complete = True
        try:
            updated = self.request("/git/trees", {"base_tree": tree, "tree": changes + export})
        except Exception:
            if not export:
                raise
            complete = False
            updated = self.request("/git/trees", {"base_tree": tree, "tree": changes})
        if updated["sha"] == tree:
            return complete
        commit = self.request("/git/commits", {"tree": updated["sha"], "parents": [parent],
                                               "message": "Update protected map inputs"})
        self.request("/git/refs/heads/" + BRANCH, {"sha": commit["sha"], "force": False}, "PATCH")
        return complete


def decode(raw, name):
    text = raw.decode().strip()
    if text.startswith("//"):
        text = text.partition("\n")[2].strip()
    prefix = "window." + FILES[name] + " = "
    if not text.startswith(prefix) or not text.endswith(";"):
        raise ValueError("Invalid snapshot")
    data = json.loads(text[len(prefix):-1])
    if not isinstance(data, dict) or data.get("demo"):
        raise ValueError("Invalid payload")
    if name.startswith("catalogue") and (not data.get("listings") or not data.get("observedAt")):
        raise ValueError("Empty catalogue")
    if name.startswith("assets/") and not data.get("routes"):
        raise ValueError("Empty routing table")
    return data


def for_site(raw, name, data):
    """Text details only serve the export: without them the map stays light to open."""
    if not name.startswith("catalogue") or not any("details" in item for item in data["listings"]):
        return raw
    listings = [{key: value for key, value in item.items() if key != "details"} for item in data["listings"]]
    return ("window." + FILES[name] + " = " + json.dumps({**data, "listings": listings}, ensure_ascii=False,
                                                          separators=(",", ":")) + ";\n").encode()


def export(root, env):
    """Small JSON pages for a remote assistant. A failure never blocks the snapshot or the map."""
    try:
        subprocess.run(["node", "exporter_ia.cjs", "--catalogue", str(root), "--sortie", str(root / EXPORT),
                        "--profil", str(root / PROFILE)],
                       cwd=root, env=env, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.CalledProcessError):
        shutil.rmtree(root / EXPORT, ignore_errors=True)
        print("::warning::The assistant export failed. The previous one was kept.")


def build(root, store, output=None):
    """Save and assemble the map. False when a source failed and kept its previous listings."""
    state = store.restore(root) if store else None
    # Keep network responses, exceptions and URLs out of public workflow logs.
    args = [sys.executable, "-B", "actualiser.py"]
    if store:
        args.append("--veille")
    env = {k: os.environ[k] for k in ("PATH", "HOME", "LANG", "TMPDIR") if k in os.environ}
    run = subprocess.run(args, cwd=root, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    # A failed source keeps its last valid snapshot, so the other one is still worth saving.
    if run.returncode and not store:
        raise RuntimeError("Collection failed")
    with tempfile.TemporaryDirectory() as folder:
        site = Path(folder)
        copy_ui(site)
        for name in FILES:
            raw = (root / name).read_bytes()
            data = decode(raw, name)
            if name.startswith("catalogue"):
                print(name, len(data["listings"]), flush=True)
            (site / name).write_bytes(for_site(raw, name, data))
        (site / "_worker.js").write_bytes((root / "acces.mjs").read_bytes())
        (site / "404.html").write_text(NOT_FOUND, encoding="utf-8")
        for profile in ("Appartement", "Coloc"):
            subprocess.run(["node", "chercher.cjs", profile, "--catalogue", str(site), "--nombre", "1"],
                           cwd=root, env=env, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if output:
            shutil.copytree(site, output)
    if store:
        export(root, env)
        if not store.save(root, *state):
            print("::warning::The assistant export was rejected. The previous one was kept.")
        print("Private snapshot saved", flush=True)
    else:
        print("Temporary build only. No private write.")
    return not run.returncode


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check-only", action="store_true")
    parser.add_argument("--output", type=Path, help="New directory for the map to publish")
    args = parser.parse_args()
    if os.environ.get("GITHUB_ACTIONS") != "true":
        sys.exit("Use a fresh GitHub-hosted runner")
    token = os.environ.pop("DATA_TOKEN", "")
    if not args.check_only and not token:
        sys.exit("Missing UCHI_DATA_TOKEN in collection environment")
    try:
        private = None if args.check_only else Store(token)
    except Exception:
        sys.exit("Private store access failed")
    try:
        complete = build(ROOT, private, args.output)
    except Exception:
        sys.exit("Map build or snapshot failed. No raw diagnostics in public logs.")
    if not complete:
        print("::warning::A source failed and kept its previous listings.")
        if summary := os.environ.get("GITHUB_OUTPUT"):
            with open(summary, "a", encoding="utf-8") as file:
                file.write("incomplete=true\n")
