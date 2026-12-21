"""Publish the built map to Cloudflare Pages, only behind its password gate.

Usage: python -B publish.py SITE_DIRECTORY
Logs of this repository are public: print fixed messages only, never an address or a response.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
API = "https://api.cloudflare.com/client/v4"
GATE = "acces.mjs"
WRANGLER = "wrangler@4.166.0"
SETTINGS = ("CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_PAGES_PROJECT")
WAITING = ('<!doctype html><html lang="fr"><meta charset="utf-8"><title>Uchi</title>'
           "<p>Uchi attend son premier relevé.</p></html>\n")


class Refused(Exception):
    """A fixed message that is safe to show in public logs."""


def is_locked(address, opener=urlopen):
    """True when an anonymous visitor gets Uchi's password request."""
    try:
        opener(Request(address, headers={"User-Agent": "Uchi/1.0"}), timeout=20).close()
    except HTTPError as response:
        return response.code == 401 and (response.headers.get("WWW-Authenticate") or "").startswith('Basic realm="Uchi"')
    except (URLError, OSError):
        pass
    return False


def wait_until_locked(domain, attempts=12, pause=5):
    """A deployment takes a few seconds to replace the previous one everywhere."""
    addresses = [f"https://{domain}/{path}" for path in ("", "catalogue.js", "catalogue-colocs.js")]
    for attempt in range(attempts):
        if attempt:
            time.sleep(pause)
        if all([is_locked(address) for address in addresses]):
            return True
    return False


def project_details(project):
    url = f"{API}/accounts/{os.environ['CLOUDFLARE_ACCOUNT_ID']}/pages/projects/{project}"
    request = Request(url, headers={"Authorization": f"Bearer {os.environ['CLOUDFLARE_API_TOKEN']}"})
    with urlopen(request, timeout=30) as response:
        return json.load(response)["result"]


def deploy(folder, project):
    # Wrangler prints deployment addresses, so its output stays out of the logs.
    subprocess.run(["npx", "--yes", WRANGLER, "pages", "deploy", str(folder), "--project-name", project,
                    "--branch", "main", "--commit-dirty=true"],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=600)


def deploy_empty_page(project):
    with tempfile.TemporaryDirectory() as folder:
        (Path(folder) / "index.html").write_text(WAITING, encoding="utf-8")
        shutil.copy(ROOT / GATE, Path(folder) / "_worker.js")
        deploy(folder, project)


def publish(site, project):
    """Send listings only when the site already asks for its password, then check again."""
    if (site / "_worker.js").read_bytes() != (ROOT / GATE).read_bytes():
        raise Refused("The map has no access gate. Nothing was sent.")
    details = project_details(project)
    domain = details["subdomain"]
    production = (details.get("deployment_configs") or {}).get("production") or {}
    if production.get("fail_open") is not False:
        deploy_empty_page(project)
        raise Refused("No listing was sent. Set the Pages project to « Fail closed » in Cloudflare.")
    if not wait_until_locked(domain, attempts=1):
        # The gate goes first with an empty page, so it can be checked without exposing listings.
        deploy_empty_page(project)
        if not wait_until_locked(domain):
            raise Refused("No listing was sent: the site does not ask for its password.")
    deploy(site, project)
    if not wait_until_locked(domain):
        deploy_empty_page(project)
        raise Refused("The site stopped asking for its password. The map was replaced by an empty page.")


def main(arguments):
    if len(arguments) != 1:
        return "Usage: publish.py SITE_DIRECTORY"
    missing = [name for name in SETTINGS if not os.environ.get(name)]
    if missing:
        return "Missing in the collection environment: " + ", ".join(missing)
    try:
        publish(Path(arguments[0]), os.environ["CLOUDFLARE_PAGES_PROJECT"])
    except Refused as reason:
        return str(reason)
    except HTTPError as error:
        return f"Cloudflare refused the request (HTTP {error.code}). Check the token, account and project."
    except Exception:
        return "Publication failed. No raw diagnostics in public logs."
    print("Map published behind its password")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
