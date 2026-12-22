"""Sonde d'étude PAP, locations résidentielles à Paris. Au plus trois requêtes publiques.

Variante temporaire du second essai : liste générale des locations, mesures limitées au résidentiel.

probe() rend {'total': int|None, 'rows': [dict], 'metrics': {clé fixe: int}}. Rien n'est écrit ni affiché.
"""
from html.parser import HTMLParser
import json
import re
import time
from urllib.error import HTTPError
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

HOST = "www.pap.fr"
LIST = "https://www.pap.fr/annonce/locations-paris-75-g439"
LIST_NEXT = LIST + "-2"
MAX_REQUESTS = 3
PAUSE = 4.5
MAX_BYTES = 5_000_000
METRIC_KEYS = ("requests", "responses_ok", "redirects", "redirects_refused", "http_403", "http_404",
               "http_429", "http_other", "network_errors", "challenge_pages", "parse_errors",
               "stopped_early", "cards", "details_attempted", "details_parsed", "bytes_read",
               "list_status", "last_status", "rent_cc",
               "http_503", "dropped_nonresidential")
AD_PATH = re.compile(r"^/annonces/([a-z0-9-]*?)-?r(\d{6,})$")
MONTHS = {m: i for i, m in enumerate(("janvier février mars avril mai juin juillet août "
                                       "septembre octobre novembre décembre").split(), 1)}
KINDS = ("appartement", "studio", "chambre", "colocation", "maison", "loft", "duplex", "triplex")
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


_opener = build_opener(_NoRedirect())
_open = _opener.open
_sleep = time.sleep


class _Stop(Exception):
    pass


class _Node:
    def __init__(self, tag, attrs, parent):
        self.tag, self.attrs, self.parent, self.children = tag, attrs, parent, []

    def walk(self):
        stack = [self]
        while stack:
            node = stack.pop()
            yield node
            if isinstance(node, _Node):
                stack.extend(reversed(node.children))

    def text(self):
        parts = [n for n in self.walk() if isinstance(n, str)]
        return " ".join(" ".join(parts).split())

    def elements(self):
        return (n for n in self.walk() if isinstance(n, _Node))


class _Tree(HTMLParser):
    def __init__(self):
        super().__init__()
        self.root = self.current = _Node("", {}, None)
        self.json_ld = []
        self.skip = None

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip = "ld" if dict(attrs).get("type") == "application/ld+json" else "code"
            return
        node = _Node(tag, {k: v or "" for k, v in attrs}, self.current)
        self.current.children.append(node)
        if tag not in VOID:
            self.current = node

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip = None
            return
        node = self.current
        while node.parent is not None:
            if node.tag == tag:
                self.current = node.parent
                return
            node = node.parent

    def handle_data(self, data):
        if self.skip == "ld":
            self.json_ld.append(data)
        elif not self.skip:
            self.current.children.append(data)


def _parse(html):
    tree = _Tree()
    tree.feed(html)
    tree.close()
    return tree


def _ad_url(href):
    try:
        url = urlsplit(urljoin(LIST, href or ""))
    except ValueError:
        return None
    if url.scheme != "https" or url.hostname != HOST or not AD_PATH.match(url.path):
        return None
    return urlunsplit(("https", HOST, url.path, "", ""))


def _number(text):
    """« 1.250 », « 1 250 » et « 21,23 » suivent l'usage français."""
    text = re.sub(r"\s", "", text)
    if re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d+)?", text):
        text = text.replace(".", "")
    try:
        value = float(text.replace(",", "."))
    except ValueError:
        return None
    if not 0 <= value < 1_000_000:
        return None
    return int(value) if value.is_integer() else value


NUM = r"(\d{1,3}(?:[ \u00a0\u202f.]\d{3})+(?:,\d+)?|\d+(?:[,.]\d+)?)"


def _first(pattern, text):
    match = re.search(pattern, text, re.I)
    return _number(match[1]) if match else None


def _clean(text):
    """Retire courriels, liens et suites de chiffres pouvant être un téléphone."""
    text = re.sub(r"\S+\s*(?:@|\[at\]|\(at\))\s*\S+", " ", text)
    text = re.sub(r"(?:https?://|www\.)\S+", " ", text)
    text = re.sub(r"(?<!\d)(?:\+\s*\d{1,3}[\s.()-]*)?(?:\d[\s.()/_-]*){8,}\d", " ", text)
    return " ".join(text.split())[:2000] or None


def _fields(node, url):
    text = node.text()
    priced = [n.text() for n in node.elements() if "price" in n.attrs.get("class", "") or "prix" in n.attrs.get("class", "")]
    rent = next((value for value in (_first(NUM + r"\s*€", t) for t in priced) if value), None)
    rent = rent or _first(NUM + r"\s*€", text)
    postcode = re.search(r"\((\d{5})\)", text) or re.search(r"-(\d{5})-r\d+$", url)
    district = re.search(r"Paris\s+(\d{1,2})\s*(?:er|ème|e)\b", text, re.I)
    date = re.search(r"\b(\d{1,2})(?:er)?\s+(" + "|".join(MONTHS) + r")\s+(20\d\d)\b", text, re.I)
    slug = AD_PATH.match(urlsplit(url).path)[1].split("-")[0]
    described = [n.text() for n in node.elements() if "description" in n.attrs.get("class", "")]
    rooms = _first(r"(\d+)\s*pièces?\b", text)
    return {
        "_cc": bool(re.search(r"charges\s+comprises|€\s*(?:/\s*mois\s*)?C\.?C\b|(?-i:\bCC\b)", text, re.I)),
        "url": url,
        "origin_url": None,
        "rent": rent,
        "charges": _first(r"dont\s+" + NUM + r"\s*€\s*(?:de\s+)?charges", text)
        or _first(r"charges\s*(?:mensuelles)?\s*:\s*" + NUM + r"\s*€", text),
        "area": _first(NUM + r"\s*m(?:²|2\b)", text),
        "postcode": postcode[1] if postcode else None,
        "address": None,
        "district": int(district[1]) if district and 1 <= int(district[1]) <= 20 else None,
        "date": f"{date[3]}-{MONTHS[date[2].lower()]:02d}-{int(date[1]):02d}" if date else None,
        "kind": slug if slug in KINDS else None,
        "advertiser": "particulier" if re.search(r"\bparticulier\b", text, re.I) else None,
        "rooms": rooms,
        "description": _clean(max(described, key=len)) if described else None,
    }


def parse_list(html):
    """Une carte = le plus grand bloc qui ne renvoie qu'à une seule annonce."""
    tree = _parse(html)
    links = {}
    ids_below = {}
    for node in list(tree.root.elements()):
        if node.tag != "a":
            continue
        url = _ad_url(node.attrs.get("href"))
        if not url:
            continue
        links.setdefault(url, node)
        parent = node
        while parent is not None:
            ids_below.setdefault(id(parent), set()).add(url)
            parent = parent.parent
    rows = []
    for url, node in links.items():
        while (node.parent is not None and node.parent.tag not in ("", "html", "body", "main")
               and ids_below[id(node.parent)] == {url} and len(node.parent.text()) <= 3000):
            node = node.parent
        rows.append(_fields(node, url))
    total = None
    for node in tree.root.elements():
        if node.tag in ("h1", "title"):
            found = _first(NUM + r"\s*(?:annonces?|locations?)\b", node.text())
            if found is not None:
                total = int(found)
                break
    return total, rows


def parse_detail(html, url):
    tree = _parse(html)
    nodes = list(tree.root.elements())
    scope = next((n for n in nodes if n.tag == "main"), None) or next((n for n in nodes if n.tag == "body"), tree.root)
    row = _fields(scope, url)
    for block in tree.json_ld:
        try:
            stack = [json.loads(block)]
        except ValueError:
            continue
        while stack:
            item = stack.pop()
            if isinstance(item, list):
                stack.extend(item)
            elif isinstance(item, dict):
                stack.extend(item.values())
                street = item.get("streetAddress")
                if isinstance(street, str) and item.get("@type") == "PostalAddress":
                    row["address"] = _clean(street)
    return row


def _get(url, metrics):
    """Rend le HTML, ou None. Lève _Stop après un refus : aucune insistance."""
    while metrics["requests"] < MAX_REQUESTS:
        if metrics["requests"]:
            _sleep(PAUSE)
        metrics["requests"] += 1
        request = Request(url, headers={"User-Agent": "Uchi-Study/1.0", "Accept": "text/html",
                                        "Accept-Language": "fr-FR,fr;q=0.9"})
        try:
            with _open(request, timeout=30) as response:
                body = response.read(MAX_BYTES)
        except HTTPError as error:
            status = error.code
            location = error.headers.get("Location") if error.headers else None
            error.close()
            metrics["last_status"] = status
            if status in (301, 302, 303, 307, 308):
                target = urlsplit(urljoin(url, location or ""))
                if not location or target.scheme != "https" or target.hostname != HOST or target.port not in (None, 443):
                    metrics["redirects_refused"] += 1
                    return None
                metrics["redirects"] += 1
                url = urlunsplit(target)
                continue
            key = f"http_{status}" if status in (403, 404, 429, 503) else "http_other"
            metrics[key] += 1
            if status in (403, 429, 503):
                raise _Stop
            return None
        except (OSError, ValueError):
            metrics["network_errors"] += 1
            return None
        metrics["last_status"] = response.status
        metrics["bytes_read"] += len(body)
        metrics["responses_ok"] += 1
        html = body.decode("utf-8", "replace")
        if re.search(r"cf-challenge|challenge-platform|cf_chl_|captcha-delivery|<title>\s*Just a moment", html, re.I) \
                and not re.search(r"href=[\"'][^\"']*/annonces/[^\"']*r\d{6,}", html):
            metrics["challenge_pages"] += 1
            raise _Stop
        return html
    return None


def probe():
    metrics = dict.fromkeys(METRIC_KEYS, 0)
    # Le total de la liste générale compte aussi parkings et locaux : il reste inconnu.
    rows, dropped = {}, set()
    try:
        for url in (LIST, LIST_NEXT):
            html = _get(url, metrics)
            if url == LIST:
                metrics["list_status"] = metrics["last_status"]
            if html is None:
                break
            try:
                _, found = parse_list(html)
            except Exception:
                metrics["parse_errors"] += 1
                break
            for row in found:
                if row["kind"]:
                    rows.setdefault(row["url"], row)
                else:
                    dropped.add(row["url"])
            if not found:
                break
        metrics["cards"] = len(rows)
        for url in list(rows):
            if metrics["requests"] >= MAX_REQUESTS or metrics["details_attempted"] >= 1:
                break
            metrics["details_attempted"] += 1
            html = _get(url, metrics)
            if html is None:
                continue
            try:
                detail = parse_detail(html, url)
            except Exception:
                metrics["parse_errors"] += 1
                continue
            # La liste reste la référence du prix et de la surface, la fiche complète les vides.
            merged = {key: value if value is not None else detail[key] for key, value in rows[url].items()}
            merged["_cc"] = rows[url]["_cc"] or detail["_cc"]
            if detail["description"]:
                merged["description"] = detail["description"]
            rows[url] = merged
            metrics["details_parsed"] += any(detail[k] is not None for k in ("rent", "area", "description"))
    except _Stop:
        metrics["stopped_early"] = 1
        metrics["list_status"] = metrics["list_status"] or metrics["last_status"]
    metrics["cards"] = len(rows)
    metrics["dropped_nonresidential"] = len(dropped)
    metrics["rent_cc"] = sum(row.pop("_cc") for row in rows.values())
    return {"total": None, "rows": list(rows.values()), "metrics": metrics}
