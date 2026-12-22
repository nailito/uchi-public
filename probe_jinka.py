"""Étude temporaire : locations résidentielles à Paris visibles sur Jinka sans compte.

À exécuter seulement sur GitHub. probe() n'écrit rien, n'affiche rien et rend
{'total', 'rows', 'metrics'} à agréger en mémoire. Au plus quatre requêtes GET.
"""

import gzip
import json
import re
import time
from html import unescape
from html.parser import HTMLParser
from urllib.error import HTTPError
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

HOME = "https://www.jinka.fr/"
SITE = "jinka.fr"
AGENT = "Uchi/1.0 (personal rental search)"
MAX_REQUESTS = 4
DELAY = 4.5
MAX_BYTES = 6_000_000

# req<n>_type : 0 aucun, 1 HTML, 2 JSON, 3 XML, 4 autre
# req<n>_outcome : 0 non faite, 1 lue, 2 refus 401/403, 3 défi anti-robot, 4 429,
#   5 erreur réseau, 6 redirection externe, 7 autre statut, 8 page quasi vide,
#   9 trop volumineuse ou illisible, 10 redirection interne
OK, REFUSED, CHALLENGE, LIMITED, NETWORK, EXTERNAL, OTHER, EMPTY, UNREADABLE, MOVED = range(1, 11)
STOP = {REFUSED, CHALLENGE, LIMITED}

PORTALS = {
    "pap": "pap.fr", "seloger": "seloger.com", "leboncoin": "leboncoin.fr",
    "bienici": "bienici.com", "logicimmo": "logic-immo.com", "paruvendu": "paruvendu.fr",
    "figaro": "lefigaro.fr", "orpi": "orpi.com", "century21": "century21.fr",
    "laforet": "laforet.com", "foncia": "foncia.com",
}

METRIC_KEYS = tuple(
    [f"req{n}_{field}" for n in range(1, MAX_REQUESTS + 1)
     for field in ("status", "type", "outcome", "bytes", "rows", "is_paris")]
    + [f"mention_{name}" for name in PORTALS]
    + [f"origin_links_{name}" for name in PORTALS]
    + [f"rows_source_{name}" for name in PORTALS]
    + [f"rows_with_{name}" for name in (
        "url", "origin_url", "rent", "charges", "area", "postcode", "address",
        "district", "date", "kind", "advertiser", "rooms", "description")]
    + """requests_made redirects_internal stopped_early probe_errors json_blocks
         json_errors json_candidates html_candidates rows_from_json rows_from_html
         rows_cc rows_hc rows_cc_unknown rows_source_other rows_source_unknown
         dropped_sale dropped_nonresidential dropped_outside_paris duplicates
         total_announced_found zero_announced login_links password_fields
         login_wall_hints app_store_links api_hints portal_marketing_links
         paris_links_found sitemap_used detail_page_read""".split()
)

SIGNUP = re.compile(r"connexion|connecter|login|signin|sign-in|signup|inscription|register|compte|auth\b", re.I)
AVOID = re.compile(r"connexion|login|signin|signup|inscription|register|compte|alerte|vente|achat|"
                   r"acheter|blog|article|guide|cgu|cgv|confidentialit|mention|presse|recrut", re.I)
RENTAL = re.compile(r"location|louer|\brent", re.I)
NONHOME = re.compile(r"parking|garage|\bbox\b|bureau|local commercial|commerce|terrain|\bcave\b", re.I)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _transport(url):
    """Rend (statut, en-têtes en minuscules, corps), sans suivre de redirection."""
    request = Request(url, headers={"User-Agent": AGENT, "Accept-Language": "fr",
                                    "Accept": "text/html,application/xml;q=0.9,*/*;q=0.5"})
    try:
        response = build_opener(_NoRedirect).open(request, timeout=25)
    except HTTPError as error:
        response = error
    with response:
        headers = {k.lower(): v for k, v in response.headers.items()}
        return response.code, headers, response.read(MAX_BYTES + 1)


def _internal(url):
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and not parts.username and (host == SITE or host.endswith("." + SITE))


def _portal(url):
    host = (urlsplit(url).hostname or "").lower()
    for name, domain in PORTALS.items():
        if host == domain or host.endswith("." + domain):
            return name
    return None


def _clean_url(url):
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


class _Page(HTMLParser):
    """Liens, scripts, titres et texte des blocs <article> et <a>."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links, self.scripts, self.cards = [], [], []
        self.text, self.heads = [], []
        self.passwords = 0
        self._script = self._head = None
        self._open = []  # [balise, texte, liens]
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "script":
            self._script = [attrs.get("type") or "", attrs.get("id") or "", []]
        elif tag == "style":
            self._skip += 1
        elif tag in ("title", "h1"):
            self._head = []
        elif tag == "meta" and attrs.get("name") == "description":
            self.heads.append(attrs.get("content") or "")
        elif tag == "input" and attrs.get("type") == "password":
            self.passwords += 1
        if tag in ("a", "article"):
            self._open.append([tag, [], []])
        if tag == "a" and attrs.get("href"):
            self.links.append([attrs["href"], ""])
            for block in self._open:
                block[2].append(attrs["href"])

    def handle_endtag(self, tag):
        if tag == "script" and self._script:
            kind, ident, chunks = self._script
            self.scripts.append((kind, ident, "".join(chunks)))
            self._script = None
        elif tag == "style":
            self._skip = max(0, self._skip - 1)
        elif tag in ("title", "h1") and self._head is not None:
            self.heads.append(" ".join(self._head))
            self._head = None
        for index in range(len(self._open) - 1, -1, -1):
            if self._open[index][0] == tag:
                _, text, links = self._open.pop(index)
                text = " ".join(text)
                if tag == "a" and links and self.links:
                    for link in reversed(self.links):
                        if link[0] == links[0]:
                            link[1] = text
                            break
                if "€" in text and len(text) < 1500:
                    self.cards.append((text, links))
                break

    def handle_data(self, data):
        if self._script:
            self._script[2].append(data)
            return
        if self._skip or not data.strip():
            return
        self.text.append(data.strip())
        if self._head is not None:
            self._head.append(data.strip())
        for block in self._open:
            block[1].append(data.strip())


def _number(value):
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        number = float(value)
    else:
        match = re.search(r"\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?", str(value))
        if not match:
            return None
        number = float(re.sub(r"[ \u00a0\u202f]", "", match.group()).replace(",", "."))
    if not 0 <= number < 1e9:
        return None
    return int(number) if number.is_integer() else number


def _scrub(value, limit=600):
    """Retire adresses électroniques, téléphones, liens et phrases de contact."""
    if not isinstance(value, str):
        return None
    text = unescape(re.sub(r"<[^>]+>", " ", value))
    text = re.sub(r"\S+@\S+|(?:https?://|www\.)\S+", " ", text)
    text = re.sub(r"(?<!\d)(?:\+\s?33|0033|0)\s*(?:\(0\))?\s*[1-9](?:[\s.\-]*\d{2}){4}(?!\d)", " ", text)
    sentences = re.split(r"(?<=[!?\n])\s+|(?<=[^MR]\.)\s+", text)
    text = " ".join(s for s in sentences if not re.search(
        r"contact|appel|joindre|joignable|téléphon|\bM\.|\bMme\b|\bMlle\b|monsieur|madame", s, re.I))
    text = " ".join(text.split())
    return text[:limit] or None


def _first(source, *names):
    for name in names:
        value = source.get(name)
        if value not in (None, "", [], {}):
            return value
    return None


def _flatten(node):
    """Fusionne les sous-objets habituels d'une annonce, sans écraser le parent."""
    flat = {str(k).lower(): v for k, v in node.items()}
    for key in ("itemoffered", "offers", "address", "location", "floorsize", "price", "rent"):
        child = flat.get(key)
        if isinstance(child, list) and child:
            child = child[0]
        if isinstance(child, dict):
            for name, value in child.items():
                name = str(name).lower()
                if key == "floorsize" and name == "value":
                    name = "area"
                if key in ("price", "rent") and name in ("value", "amount"):
                    name = key
                    flat.pop(key, None)
                if name not in flat:
                    flat[name] = value
    return flat


def _advertiser(value):
    """Catégorie seulement : aucun nom de personne ou d'agence n'est rendu."""
    if isinstance(value, dict):
        value = _first(value, "@type", "type", "kind", "category")
    if value is True:
        return "particulier"
    text = str(value or "").lower()
    if re.search(r"particulier|private|owner|^person$", text):
        return "particulier"
    if re.search(r"agence|agency|^pro|professionnel|organization|realestateagent", text):
        return "professionnel"
    return None


def _kind(text):
    for pattern, kind in ((r"coloc|shared|roomshare", "colocation"), (r"\bchambre à louer|location (?:d'une )?chambre|\broom\b", "chambre"),
                          (r"studio", "studio"), (r"maison|house", "maison"),
                          (r"appartement|apartment|\bflat\b", "appartement")):
        if re.search(pattern, text, re.I):
            return kind
    return None


def _charges_text(text):
    match = (re.search(r"(?:dont|\+)\s*(\d[\d \u00a0\u202f]*(?:[.,]\d+)?)\s*€\s*(?:de |d'|/mois de )?(?:provisions? (?:sur |de |pour )?)?charges", text, re.I)
             or re.search(r"charges\s*(?:mensuelles\s*)?:\s*(\d[\d \u00a0\u202f]*(?:[.,]\d+)?)\s*€", text, re.I))
    return _number(match.group(1)) if match else None


def _cc_state(text, flag=None):
    if flag is True or re.search(r"charges comprises|\bCC\b|charges incluses", text):
        return "cc"
    if flag is False or re.search(r"hors charges|\bHC\b", text):
        return "hc"
    return None


def _build(flat, base, context):
    """Rend (ligne, état CC, source) ou None si l'objet n'est pas une annonce."""
    text_fields = " ".join(str(_first(flat, k) or "") for k in (
        "name", "title", "description", "type", "@type", "propertytype", "category", "transactiontype"))
    rent = _number(_first(flat, "rentcc", "rent", "loyer", "monthlyrent", "price", "prix", "lowprice"))
    area = _number(_first(flat, "area", "surface", "surfacearea", "livingarea"))
    rooms = _number(_first(flat, "rooms", "numberofrooms", "room", "roomscount", "nbrooms", "pieces"))
    postcode = _first(flat, "postcode", "postalcode", "postal_code", "zipcode", "zip", "zip_code", "codepostal")
    match = re.search(r"\b\d{5}\b", str(postcode or "")) or re.search(r"\b750\d\d\b|\b75116\b", text_fields)
    postcode = match.group() if match else None
    if rent is None or (area is None and rooms is None and postcode is None):
        return None
    url = None
    origin = None
    for name, value in flat.items():
        if not isinstance(value, str) or not value.startswith(("http://", "https://", "/")):
            continue
        if not re.search(r"url|link|href|source|redirect|@id", name):
            continue
        absolute = urljoin(base, value)
        if _portal(absolute):
            if re.search(r"\d", urlsplit(absolute).path):
                origin = origin or _clean_url(absolute)
        elif _internal(absolute) and name in ("url", "link", "href", "@id", "permalink"):
            url = url or _clean_url(absolute)
    source = _first(flat, "source", "portal", "website", "provider", "source_label", "sourcename")
    if isinstance(source, dict):
        source = _first(source, "name", "label", "slug")
    charges_flag = _first(flat, "chargesincluded", "charges_included", "iscc")
    if charges_flag is None and flat.get("rentcc") is not None:
        charges_flag = True
    everything = f"{text_fields} {context}"
    charges = _number(_first(flat, "charges", "expenses", "chargesamount", "monthlycharges"))
    if charges is None:
        charges = _charges_text(everything)
    street = _first(flat, "streetaddress", "street", "street_name", "streetname")
    district = _first(flat, "district", "quartier", "neighborhood", "neighbourhood", "quartier_name")
    date = _first(flat, "dateposted", "datepublished", "published_at", "publishedat", "publicationdate",
                  "created_at", "createdat", "date")
    row = {
        "url": url, "origin_url": origin, "rent": rent, "charges": charges, "area": area,
        "postcode": postcode,
        "address": _scrub(street, 120),
        "district": _scrub(district, 80),
        "date": date[:25] if isinstance(date, str) and re.match(r"\d{4}-\d\d-\d\d|\d\d/\d\d/\d{4}", date) else None,
        "kind": _kind(text_fields),
        "advertiser": _advertiser(_first(flat, "advertiser", "seller", "advertisertype", "owner_type",
                                         "isprivate", "offeredby")),
        "rooms": rooms,
        "description": _scrub(_first(flat, "description", "name", "title")),
    }
    label = str(source or "").lower().replace("-", "").replace(" ", "").replace("'", "")
    name = _portal(origin) if origin else next((p for p in PORTALS if p in label), None)
    if name is None and label:
        name = "other"
    return row, _cc_state(everything, charges_flag if isinstance(charges_flag, bool) else None), name, everything


def _walk(value, depth=0):
    if depth > 40:
        return
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _walk(child, depth + 1)
    elif isinstance(value, list):
        for child in value:
            yield from _walk(child, depth + 1)


def _json_blocks(page, metrics):
    decoder = json.JSONDecoder()
    for kind, ident, body in page.scripts:
        body = body.strip()
        if "json" in kind or ident == "__NEXT_DATA__":
            try:
                yield json.loads(body)
                metrics["json_blocks"] += 1
            except (ValueError, RecursionError):
                metrics["json_errors"] += 1
            continue
        for match in re.finditer(r"(?:window\.|var |const )[\w.]+\s*=\s*(?=[{\[])", body):
            try:
                yield decoder.raw_decode(body, match.end())[0]
                metrics["json_blocks"] += 1
            except (ValueError, RecursionError):
                metrics["json_errors"] += 1


def _extract(page, base, metrics):
    found = []
    for block in _json_blocks(page, metrics):
        for node in _walk(block):
            built = _build(_flatten(node), base, "")
            if built:
                metrics["json_candidates"] += 1
                found.append(("json", built))
    if found:
        return found
    for text, links in page.cards:
        price = re.search(r"(\d{1,3}(?:[ \u00a0\u202f]\d{3})+|\d{2,6})\s*€", text)
        area = re.search(r"(\d+(?:[.,]\d+)?)\s*m(?:²|2\b)", text)
        if not price or not area:
            continue
        rooms = re.search(r"(\d+)\s*(?:pièces?|p\.)", text, re.I)
        postcode = re.search(r"\b(?:750\d\d|75116|9[2-4]\d{3})\b", text)
        flat = {"price": price.group(1), "area": area.group(1), "description": text,
                "rooms": rooms.group(1) if rooms else None,
                "postcode": postcode.group() if postcode else None}
        for link in links:
            absolute = urljoin(base, link)
            if _portal(absolute):
                flat["source_url"] = absolute
            elif _internal(absolute):
                flat.setdefault("url", absolute)
        built = _build(flat, base, "")
        if built:
            metrics["html_candidates"] += 1
            found.append(("html", built))
    return found


def _keep(found, rows, seen, metrics):
    added = 0
    for origin_kind, (row, cc, source, text) in found:
        if re.search(r"à vendre|\bvente\b|\bsale\b|/vente|/achat", f"{text} {row['url'] or ''}", re.I) or row["rent"] > 30000:
            metrics["dropped_sale"] += 1
            continue
        if row["kind"] is None and NONHOME.search(text):
            metrics["dropped_nonresidential"] += 1
            continue
        if row["postcode"] and not row["postcode"].startswith("75"):
            metrics["dropped_outside_paris"] += 1
            continue
        key = row["url"] or row["origin_url"] or (
            row["rent"], row["area"], row["postcode"], row["rooms"], row["description"])
        if key in seen:
            metrics["duplicates"] += 1
            continue
        seen.add(key)
        rows.append(row)
        added += 1
        metrics["rows_from_" + origin_kind] += 1
        metrics[{"cc": "rows_cc", "hc": "rows_hc", None: "rows_cc_unknown"}[cc]] += 1
        metrics["rows_source_" + (source or "unknown")] += 1
    return added


def _observe(page, base, body, metrics):
    for name, domain in PORTALS.items():
        metrics["mention_" + name] += len(re.findall(r"(?<![\w-])" + re.escape(domain.split(".")[0]) + r"(?![\w])", body, re.I))
    for href, label in page.links:
        absolute = urljoin(base, href)
        portal = _portal(absolute)
        if portal:
            if re.search(r"\d{5,}", urlsplit(absolute).path):
                metrics["origin_links_" + portal] += 1
            else:
                metrics["portal_marketing_links"] += 1
        if re.search(r"apps\.apple\.com|play\.google\.com", absolute):
            metrics["app_store_links"] += 1
        if SIGNUP.search(f"{urlsplit(absolute).path} {label}"):
            metrics["login_links"] += 1
    metrics["password_fields"] += page.passwords
    text = " ".join(page.text)
    metrics["login_wall_hints"] += len(re.findall(
        r"(?:connectez-vous|inscrivez-vous|créez (?:un |votre )(?:compte|alerte)|téléchargez l['’]application)", text, re.I))
    metrics["api_hints"] += len(re.findall(r"api\.jinka\.fr|/api/|graphql", body, re.I))


def _count_announced(page):
    head = " ".join(page.heads)
    match = re.search(r"(\d{1,3}(?:[ \u00a0\u202f.]\d{3})+|\d+)\s+(?:annonces|logements|appartements|locations|biens|studios)\b", head, re.I)
    if match:
        return int(re.sub(r"\D", "", match.group(1)))
    if re.search(r"aucune? (?:annonce|résultat|logement|bien)", " ".join(page.text), re.I):
        return 0
    return None


def _paris_links(links, base):
    scored = {}
    for href, label in links:
        url = _clean_url(urljoin(base, href))
        path = urlsplit(url).path
        hay = f"{path} {label}"
        if not _internal(url) or AVOID.search(hay) or "paris" not in hay.lower():
            continue
        score = 4 * bool(RENTAL.search(hay)) + 2 * bool(re.search(r"appartement|studio|logement", hay, re.I))
        score += bool(re.search(r"paris(?:-75)?/?$|paris-75(?!\d{3})", path, re.I))
        scored[url] = max(score, scored.get(url, 0))
    return sorted(scored, key=lambda u: (-scored[u], len(u), u))


def _fetch(url, metrics, state):
    """Une requête comptée ; rend (issue, corps texte, type, redirection)."""
    if state["last"] is not None:
        time.sleep(max(0.0, DELAY - (time.monotonic() - state["last"])))
    metrics["requests_made"] += 1
    prefix = f"req{metrics['requests_made']}_"
    try:
        status, headers, raw = _transport(url)
    except Exception:  # aucun message : il pourrait contenir une URL
        state["last"] = time.monotonic()
        metrics[prefix + "outcome"] = NETWORK
        return NETWORK, "", 0, None
    state["last"] = time.monotonic()
    metrics[prefix + "status"] = status
    metrics[prefix + "bytes"] = len(raw)
    content = headers.get("content-type", "").lower()
    kind = 1 if "html" in content else 2 if "json" in content else 3 if "xml" in content else 4
    metrics[prefix + "type"] = kind
    unreadable = len(raw) > MAX_BYTES
    try:
        if raw[:2] == b"\x1f\x8b":
            raw = gzip.decompress(raw)
        unreadable = unreadable or len(raw) > 4 * MAX_BYTES
    except (OSError, EOFError):
        unreadable = True
    body = "" if unreadable else raw.decode("utf-8", "replace")
    target = None
    challenge = headers.get("cf-mitigated") == "challenge" or re.search(
        r"geo\.captcha-delivery\.com|cf-challenge|cf_chl_|<title>\s*just a moment|px-captcha|<title>[^<]*captcha", body, re.I)
    if status == 429:
        outcome = LIMITED
    elif challenge:
        outcome = CHALLENGE
    elif status in (401, 403):
        outcome = REFUSED
    elif 300 <= status < 400:
        target = urljoin(url, headers.get("location", ""))
        outcome = MOVED if headers.get("location") and _internal(target) else EXTERNAL
        if outcome == MOVED:
            metrics["redirects_internal"] += 1
        else:
            target = None
    elif status != 200:
        outcome = OTHER
    elif unreadable:
        outcome = UNREADABLE
    elif len(body.strip()) < 200:
        outcome = EMPTY
    else:
        outcome = OK
    metrics[prefix + "outcome"] = outcome
    return outcome, body, kind, target


def _run(metrics, rows):
    state = {"last": None}
    seen, visited = set(), set()
    total = None
    queue = [(HOME, "home")]
    tried_sitemap = False
    while metrics["requests_made"] < MAX_REQUESTS:
        if not queue:
            if tried_sitemap or rows:
                break
            queue.append((urljoin(HOME, "/sitemap.xml"), "sitemap"))
        url, role = queue.pop(0)
        if url in visited:
            continue
        visited.add(url)
        tried_sitemap = tried_sitemap or role == "sitemap"
        outcome, body, kind, target = _fetch(url, metrics, state)
        number = metrics["requests_made"]
        if outcome in STOP:
            metrics["stopped_early"] = 1
            break
        if outcome == MOVED:
            queue.insert(0, (target, role))
            continue
        if outcome != OK:
            continue
        if role == "sitemap":
            metrics["sitemap_used"] = 1
            locations = [unescape(u.strip()) for u in re.findall(r"<loc>(.*?)</loc>", body, re.S)]
            if "<sitemapindex" in body:
                children = sorted((u for u in locations if _internal(u) and not u.endswith(".gz")),
                                  key=lambda u: (-bool(RENTAL.search(u)) - 2 * ("paris" in u.lower()), u))
                queue[:0] = [(u, "sitemap") for u in children[:1]]
            else:
                links = _paris_links([(u, "") for u in locations], url)
                metrics["paris_links_found"] += len(links)
                queue[:0] = [(u, "paris") for u in links[:1]]
            continue
        page = _Page()
        page.feed(body)
        page.close()
        _observe(page, url, body, metrics)
        is_paris = role in ("paris", "detail")
        metrics[f"req{number}_is_paris"] = int(is_paris)
        found = _extract(page, url, metrics)
        if role == "detail":
            metrics["detail_page_read"] = 1
        metrics[f"req{number}_rows"] = _keep(found, rows, seen, metrics)
        if role == "paris":
            announced = _count_announced(page)
            if announced is not None and not (announced == 0 and rows):
                total = announced
                metrics["total_announced_found"] = 1
                metrics["zero_announced"] = int(announced == 0)
        links = _paris_links(page.links, url)
        if role in ("home", "paris"):
            metrics["paris_links_found"] += len(links)
        fresh = [u for u in links if u not in visited]
        if role == "home":
            queue[:0] = [(u, "paris") for u in fresh[:1]]
        elif role == "paris":
            # une fiche découverte sert à vérifier charges et lien d'origine
            detail = next((r["url"] for r in rows if r["url"] and r["url"] not in visited), None)
            if detail:
                queue.append((detail, "detail"))
            elif not rows:
                queue.extend((u, "paris") for u in fresh[:1])
            if rows and not detail:
                break
    return total


def probe():
    metrics = dict.fromkeys(METRIC_KEYS, 0)
    rows = []
    total = None
    try:
        total = _run(metrics, rows)
    except Exception:  # pas de trace : elle pourrait contenir des données
        metrics["probe_errors"] += 1
    for row in rows:
        for key, value in row.items():
            if value is not None:
                metrics["rows_with_" + key] += 1
    return {"total": total, "rows": rows, "metrics": metrics}
