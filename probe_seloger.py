"""Étude temporaire : ce que SeLoger sert publiquement pour les locations à Paris.

À lancer sur GitHub uniquement, jamais sur le Mac. `probe()` rend les résultats
en mémoire : rien n'est écrit ni affiché. Au plus 4 requêtes, espacées, sans
cookie ni compte ; arrêt au premier refus, challenge ou 429.
"""
import gzip
import html
import json
import re
import time
import urllib.error
import urllib.request
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit, urlunsplit

HOSTS = ("www.seloger.com", "seloger.com")
BASE = "https://www.seloger.com"
# Appartements à louer à Paris, adresse relevée dans un index web.
LIST_URL = BASE + "/recherche/location/appartement/ile-de-france/paris-75000/ad08fr31096"
MAX_REQUESTS = 4
DELAY = 4.5
TIMEOUT = 25
MAX_BYTES = 6_000_000
USER_AGENT = "UchiStudy/0.1"

FIELDS = ("url", "origin_url", "rent", "charges", "area", "postcode", "address",
          "district", "date", "kind", "advertiser", "rooms", "description")
METRIC_KEYS = (
    "requests_made", "status_list", "status_detail",
    "network_errors", "internal_errors", "refused", "challenge", "rate_limited",
    "list_is_html", "detail_is_html", "bytes_list",
    "bytes_detail", "too_large", "redirects_internal", "redirects_external_blocked",
    "jsonld_blocks", "embedded_json_blocks", "json_parse_failures",
    "rows_from_json", "rows_from_html", "detail_links_found", "has_next_page",
    "rent_marked_cc", "rent_marked_hc", "rent_unmarked", "charges_flag_only",
    "non_monthly_skipped", "postcode_derived", "total_found", "empty_result",
    "unrecognized_page", "rows_count",
) + tuple("filled_" + name for name in FIELDS)

CHALLENGE_MARKERS = (
    "geo.captcha-delivery.com", "please enable js and disable any ad blocker",
    "<title>just a moment", "cf-chl-", "px-captcha", "<title>access denied",
)

# « 0 annonce » seul : jamais la fin de « 10 annonces » ni de « 1 000 annonces ».
NO_RESULT = r"aucune annonce|aucun résultat|(?<!\d)(?<!\d[ \u00a0\u202f.,])0 annonces?\b"

_sleep = time.sleep


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def _open(request):
    return urllib.request.build_opener(_NoRedirect()).open(request, timeout=TIMEOUT)


def _allowed(url):
    parts = urlsplit(url)
    return parts.scheme == "https" and parts.netloc.lower() in HOSTS


def _clean_url(url):
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.netloc or "@" in parts.netloc:
        return None
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


def _listing_url(value):
    if not isinstance(value, str) or not value or len(value) > 600:
        return None
    url = _clean_url(urljoin(BASE, value.strip()))
    if not url or urlsplit(url).netloc.lower() not in HOSTS:
        return None
    path = urlsplit(url).path
    if "/achat" in path or "/ventes/" in path:
        return None
    if re.search(r"/(annonces|detail)/.*(\d{5,}|[A-Z0-9]{8,})(\.htm)?/?$", path):
        return url
    return None


class _Stop(Exception):
    pass


class _Session:
    def __init__(self, metrics):
        self.metrics = metrics

    def get(self, url, label):
        """Rend (statut, type, texte). Lève _Stop quand l'étude doit s'arrêter."""
        metrics = self.metrics
        for _ in range(MAX_REQUESTS):
            if metrics["requests_made"] >= MAX_REQUESTS:
                return 0, "", ""
            if metrics["requests_made"]:
                _sleep(DELAY)
            metrics["requests_made"] += 1
            request = urllib.request.Request(url, headers={
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/xhtml+xml,text/plain;q=0.8",
                "Accept-Language": "fr-FR,fr;q=0.9",
                "Accept-Encoding": "identity",
            })
            try:
                try:
                    response = _open(request)
                except urllib.error.HTTPError as error:
                    response = error
                status = response.code
                headers = response.headers
                try:
                    raw = response.read(MAX_BYTES + 1)
                finally:
                    response.close()
                if headers.get("Content-Encoding", "").lower() == "gzip":
                    raw = gzip.decompress(raw)
            except Exception:
                metrics["network_errors"] += 1
                metrics["status_" + label] = -1
                return -1, "", ""
            metrics["status_" + label] = status
            if status == 429:
                metrics["rate_limited"] = 1
                raise _Stop
            if 300 <= status < 400:
                target = urljoin(url, headers.get("Location") or "")
                lowered = target.lower()
                if "captcha" in lowered or "challenge" in lowered:
                    metrics["challenge"] = 1
                    raise _Stop
                if not _allowed(target) or target == url:
                    metrics["redirects_external_blocked"] += 1
                    return status, "", ""
                metrics["redirects_internal"] += 1
                url = target
                continue
            if len(raw) > MAX_BYTES:
                metrics["too_large"] = 1
                return status, "", ""
            content_type = (headers.get("Content-Type") or "").lower()
            charset = re.search(r"charset=([\w-]+)", content_type)
            try:
                text = raw.decode(charset.group(1) if charset else "utf-8", "replace")
            except LookupError:
                text = raw.decode("utf-8", "replace")
            lowered = text[:200_000].lower()
            if any(marker in lowered for marker in CHALLENGE_MARKERS) and (
                    status != 200 or len(text) < 60_000):
                metrics["challenge"] = 1
            if status in (401, 403):
                metrics["refused"] = 1
            if metrics["refused"] or metrics["challenge"]:
                raise _Stop
            return status, content_type, text
        return 0, "", ""


# Lecture des valeurs

def _number(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return value
    if not isinstance(value, str):
        return None
    match = re.search(r"\d+(?:[ \u00a0\u202f]\d{3})*(?:[.,]\d+)?", value)
    if not match:
        return None
    number = float(re.sub(r"\s", "", match.group()).replace(",", "."))
    return int(number) if number.is_integer() else number


def _scrub(value, limit=300):
    """Retire courriels, liens et numéros de téléphone d'un texte libre."""
    if not isinstance(value, str):
        return None
    text = html.unescape(re.sub(r"<[^>]+>", " ", value))
    text = re.sub(r"\S+\s?(?:@|\[at\]|\(at\))\s?\S+\.\w{2,}", "[retiré]", text)
    text = re.sub(r"(?:https?://|www\.)\S+", "[retiré]", text)
    text = re.sub(r"(?<!\d)(?:\+\s?33|0033|0)\s?(?:\(0\)\s?)?[1-9](?:[\s.\-/]?\d{2}){4}(?!\d)",
                  "[retiré]", text)
    text = " ".join(text.split())
    return text[:limit] or None


def _amount(value):
    number = _number(value)
    return number if number is not None and 0 < number < 100_000 else None


def _charge_status(text, metrics_row):
    lowered = text.lower()
    if re.search(r"\bhc\b|hors charges", lowered):
        metrics_row["_hc"] = True
    elif re.search(r"\bcc\b|charges comprises|charges incluses", lowered):
        metrics_row["_cc"] = True


def _from_text(text):
    """Champs lisibles dans le texte d'une carte ou d'une fiche."""
    row = {}
    flat = " ".join(text.split())
    if re.search(r"€\s*(/|par )\s*(nuit|jour|semaine)", flat, re.I):
        row["_non_monthly"] = True
    money = r"(\d{1,3}(?:[ \u00a0\u202f]?\d{3})*(?:[.,]\d+)?)\s*€"
    charges = re.search(r"(?<!hors )charges(?: (?:forfaitaires|mensuelles))?\s*:?\s*(?:de\s*)?" + money, flat, re.I)
    if charges:
        row["charges"] = _amount(charges.group(1))
    elif re.search(r"\bcharges\b", flat, re.I):
        row["_charges_flag"] = True
    for match in re.finditer(money, flat):
        before = flat[max(0, match.start() - 30):match.start()].lower()
        if re.search(r"(charges|dépôt|garantie|honoraires|état des lieux)[^€\d]{0,20}$", before):
            continue
        if flat[match.end():match.end() + 4].replace(" ", "").startswith("/m"):
            continue
        row["rent"] = _amount(match.group(1))
        _charge_status(flat[match.end():match.end() + 25], row)
        break
    area = re.search(r"(\d+(?:[.,]\d+)?)\s*m(?:²|2\b)", flat)
    if area:
        row["area"] = _number(area.group(1))
    rooms = re.search(r"(\d+)\s*(?:pièces?|p\.)(?!\w)", flat, re.I)
    if rooms:
        row["rooms"] = int(rooms.group(1))
    postcode = re.search(r"(?<!\d)(75(?:0(?:0[1-9]|1\d|20)|116))(?!\d)", flat)
    if postcode:
        row["postcode"] = postcode.group(1)
    else:
        district = re.search(r"Paris\s+(\d{1,2})\s*(?:er|e|ème|eme)\b", flat, re.I)
        if district and 1 <= int(district.group(1)) <= 20:
            row["postcode"] = "750%02d" % int(district.group(1))
            row["_derived"] = True
    kind = re.search(r"\b(appartement|studio|chambre|maison|loft|duplex|colocation)\b", flat, re.I)
    if kind:
        row["kind"] = kind.group(1).lower()
    return row


# JSON embarqué

def _key(name):
    return re.sub(r"[^a-z0-9]", "", str(name).lower())


SKIPPED_BRANCHES = {"similar", "related", "recommendations", "suggestions", "breadcrumb"}


def _find(node, names, accept, depth=5):
    """Première valeur acceptée, au plus près de la racine."""
    level = [node]
    for _ in range(depth):
        following = []
        for name in names:
            for item in level:
                if isinstance(item, dict):
                    for key, value in item.items():
                        if _key(key) == name:
                            result = accept(value)
                            if result is not None:
                                return result
        for item in level:
            if isinstance(item, dict):
                following.extend(v for k, v in item.items()
                                 if _key(k) not in SKIPPED_BRANCHES and isinstance(v, (dict, list)))
            elif isinstance(item, list):
                following.extend(v for v in item[:20] if isinstance(v, (dict, list)))
        level = following
    return None


def _money_value(value):
    if isinstance(value, dict):
        return _find(value, ("value", "amount", "price", "formatted"), _amount, 2)
    return _amount(value)


def _text_value(value):
    if isinstance(value, list):
        value = " ".join(v for v in value if isinstance(v, str))
    return value.strip() if isinstance(value, str) and value.strip() else None


def _postcode_value(value):
    text = str(value).strip() if isinstance(value, (str, int)) else ""
    return text if re.fullmatch(r"\d{5}", text) else None


def _url_of(node):
    """URL de fiche portée par l'objet lui-même ou par un enfant direct."""
    pools = [node] + [v for k, v in node.items()
                      if isinstance(v, dict) and _key(k) not in SKIPPED_BRANCHES]
    for pool in pools:
        for key, value in pool.items():
            if _key(key) in ("url", "classifiedurl", "permalink", "link", "href", "detailurl"):
                url = _listing_url(value)
                if url:
                    return url
    return None


def _row_from_json(node, url):
    row = {"url": url}
    rent = _find(node, ("rent", "loyer", "monthlyprice", "price", "pricing"), _money_value)
    row["rent"] = rent
    row["charges"] = _find(node, ("charges", "chargesamount", "monthlycharges"), _money_value)
    row["area"] = _find(node, ("livingarea", "surfacearea", "surface", "area", "floorsize"), _money_value)
    row["rooms"] = _find(node, ("rooms", "roomcount", "nbrooms", "numberofrooms"),
                         lambda v: _number(v) if isinstance(v, (int, str)) else None)
    row["postcode"] = _find(node, ("zipcode", "postalcode", "postcode"), _postcode_value)
    row["address"] = _scrub(_find(node, ("streetaddress", "street", "addressline"), _text_value))
    row["district"] = _scrub(_find(node, ("district", "neighborhood", "neighbourhood", "quartier"), _text_value))
    row["date"] = _scrub(_find(node, ("publicationdate", "dateposted", "creationdate", "publishedat",
                                      "datepublished", "updatedate"), _text_value), 40)
    row["kind"] = _scrub(_find(node, ("estatetype", "propertytype", "realtytype", "category"), _text_value), 60)
    row["origin_url"] = _find(node, ("originurl", "originalurl", "sourceurl", "externalurl"),
                              lambda v: _clean_url(v) if isinstance(v, str) else None)
    row["description"] = _scrub(_find(node, ("description",), _text_value), 2000)
    # Seuls les annonceurs professionnels sont nommés : jamais un nom de particulier.
    provider = _find(node, ("agency", "professional", "provider", "seller", "publisher", "offeredby"),
                     lambda v: v if isinstance(v, dict) else None)
    if provider:
        marker = " ".join(str(provider.get(k, "")) for k in ("@type", "type", "publisherType", "kind"))
        if re.search(r"agen|organi|\bpro\b|professional", marker, re.I):
            row["advertiser"] = _scrub(_find(provider, ("name", "agencyname"), _text_value, 2), 120)
        elif re.search(r"private|particulier|person", marker, re.I):
            row["advertiser"] = "particulier"
    # Les libellés affichés complètent les champs structurés absents.
    words = []

    def collect(item, depth=0):
        if depth > 5 or len(words) > 200:
            return
        if isinstance(item, str):
            if len(item) < 200 and not item.startswith("http"):
                words.append(item)
        elif isinstance(item, dict):
            for key, value in item.items():
                if _key(key) not in SKIPPED_BRANCHES | {"description"}:
                    collect(value, depth + 1)
        elif isinstance(item, list):
            for value in item[:30]:
                collect(value, depth + 1)

    collect(node)
    text = " | ".join(words)
    extra = _from_text(text)
    _charge_status(text, extra)
    for name, value in extra.items():
        if name.startswith("_"):
            if name != "_derived" or row.get("postcode") is None:
                row[name] = value
        elif row.get(name) is None:
            row[name] = value
    return row


def _json_blocks(page, metrics):
    blocks = []
    decoder = json.JSONDecoder()

    def add(loader, counter):
        try:
            blocks.append(loader())
            metrics[counter] += 1
        except (ValueError, RecursionError):
            metrics["json_parse_failures"] += 1

    for match in re.finditer(r"<script\b([^>]*)>(.*?)</script>", page, re.S | re.I):
        attributes, body = match.group(1).lower(), match.group(2).strip()
        if "ld+json" in attributes:
            add(lambda: json.loads(body), "jsonld_blocks")
        elif "application/json" in attributes:
            add(lambda: json.loads(body), "embedded_json_blocks")
        else:
            for call in re.finditer(r'JSON\.parse\(\s*("(?:\\.|[^"\\])*")\s*\)', body, re.S):
                add(lambda: json.loads(json.loads(call.group(1))), "embedded_json_blocks")
            for assign in re.finditer(r"window(?:\.\w+|\[[^\]]{1,60}\])\s*=\s*(?=[{\[]\s*[\"{\[])", body):
                add(lambda: decoder.raw_decode(body, assign.end())[0], "embedded_json_blocks")
    return blocks


def _walk(node):
    stack = [node]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            yield item
            stack.extend(reversed(list(item.values())))
        elif isinstance(item, list):
            stack.extend(reversed(item))


# HTML

class _Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links = []
        self.text = []
        self.description = None
        self.next_page = False
        self._current = None
        self._hidden = 0

    def handle_starttag(self, tag, attrs):
        attrs = {k: v or "" for k, v in attrs}
        if tag in ("script", "style"):
            self._hidden += 1
        elif tag == "a":
            url = _listing_url(attrs.get("href"))
            self._current = [url, [attrs.get("title", ""), attrs.get("aria-label", "")]] if url else None
            if re.search(r"page suivante|\bnext\b", attrs.get("aria-label", "") + " " + attrs.get("rel", ""), re.I):
                self.next_page = True
        elif tag == "link" and attrs.get("rel") == "next":
            self.next_page = True
        elif tag == "meta" and attrs.get("name") == "description":
            self.description = attrs.get("content")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._hidden = max(0, self._hidden - 1)
        elif tag == "a" and self._current:
            self.links.append((self._current[0], " ".join(self._current[1])))
            self._current = None

    def handle_data(self, data):
        if not self._hidden and data.strip():
            self.text.append(data.strip())
            if self._current:
                self._current[1].append(data.strip())


def _parse_page(text, metrics):
    page = _Page()
    page.feed(text)
    return page, _json_blocks(text, metrics)


def _merge(rows, row):
    known = rows.setdefault(row["url"], {})
    for name, value in row.items():
        if value is not None and known.get(name) is None:
            known[name] = value


def _total(blocks, visible):
    for block in blocks:
        value = _find(block, ("totalcount", "totalresultcount", "totalresults", "nbresults",
                              "numberofitems", "offercount"),
                      lambda v: v if type(v) is int and v >= 0 else None, 6)
        if value is not None:
            return value
    match = re.search(r"(?<![\d€])(\d{1,3}(?:[ \u00a0\u202f]?\d{3})*)\s+(?:annonces?|résultats?|locations?)\b",
                      visible, re.I)
    return _number(match.group(1)) if match else None


def _read_list(text, metrics):
    page, blocks = _parse_page(text, metrics)
    rows = {}
    for block in blocks:
        for node in _walk(block):
            url = _url_of(node)
            if url:
                row = _row_from_json(node, url)
                if row.get("rent") is not None or row.get("area") is not None:
                    _merge(rows, row)
    metrics["rows_from_json"] = len(rows)
    before = set(rows)
    for url, label in page.links:
        row = _from_text(label)
        row["url"] = url
        _merge(rows, row)
    metrics["rows_from_html"] = len(set(rows) - before)
    metrics["has_next_page"] = int(page.next_page)
    # Les fiches décrites en JSON passent avant les simples liens de la page.
    links = list(rows)
    metrics["detail_links_found"] = len(links)
    visible = " ".join(page.text)
    return rows, _total(blocks, visible), links, visible


def _read_detail(text, url, metrics):
    page, blocks = _parse_page(text, metrics)
    row = {"url": url}
    matched = False
    for block in blocks:
        for node in _walk(block):
            if _url_of(node) == url:
                _merge({url: row}, _row_from_json(node, url))
                matched = True
    if not matched:
        for block in blocks:
            candidate = _row_from_json(block, url) if isinstance(block, dict) else None
            if candidate and candidate.get("rent") is not None:
                _merge({url: row}, candidate)
                break
    visible = " ".join(page.text)
    # Le texte complet d'une fiche contient des annonces voisines : on ne prend
    # que le titre de page et le résumé, puis les charges annoncées.
    title = re.search(r"<title[^>]*>(.*?)</title>", text, re.S | re.I)
    summary = " ".join(filter(None, (html.unescape(title.group(1)) if title else None, page.description)))
    extra = dict(_from_text(summary), url=url)
    body = _from_text(visible)
    for name in ("charges", "_charges_flag"):
        if body.get(name) is not None:
            extra.setdefault(name, body[name])
    extra["description"] = _scrub(page.description, 2000)
    _merge({url: row}, extra)
    return row


def _study(metrics, result):
    session = _Session(metrics)
    status, content_type, text = session.get(LIST_URL, "list")
    metrics["list_is_html"] = int("html" in content_type)
    metrics["bytes_list"] = len(text.encode())
    if status != 200 or not metrics["list_is_html"]:
        return
    rows, total, links, visible = _read_list(text, metrics)
    result["total"], result["_rows"] = total, rows
    if not rows:
        if total == 0 or re.search(NO_RESULT, visible, re.I):
            metrics["empty_result"] = 1
        else:
            metrics["unrecognized_page"] = 1
    if not links:
        return
    url = links[0]
    status, content_type, text = session.get(url, "detail")
    metrics["detail_is_html"] = int("html" in content_type)
    metrics["bytes_detail"] = len(text.encode())
    if status == 200 and metrics["detail_is_html"]:
        _merge(rows, _read_detail(text, url, metrics))
        # La fiche fait foi pour le montant des charges et le texte.
        detail = _read_detail(text, url, dict.fromkeys(METRIC_KEYS, 0))
        for name in ("charges", "description"):
            if detail.get(name) is not None:
                rows[url][name] = detail[name]


def probe():
    metrics = dict.fromkeys(METRIC_KEYS, 0)
    result = {"total": None, "_rows": {}}
    try:
        _study(metrics, result)
    except _Stop:
        pass
    except Exception:
        # Pas de trace : elle pourrait contenir un extrait de page.
        metrics["internal_errors"] += 1
    rows = []
    for found in result.pop("_rows").values():
        if found.get("_non_monthly"):
            metrics["non_monthly_skipped"] += 1
            continue
        if found.get("rent") is not None:
            mark = "rent_marked_hc" if found.get("_hc") else "rent_marked_cc" if found.get("_cc") else "rent_unmarked"
            metrics[mark] += 1
        if found.get("_charges_flag") and found.get("charges") is None:
            metrics["charges_flag_only"] += 1
        metrics["postcode_derived"] += int(bool(found.get("_derived")))
        row = {name: found[name] for name in FIELDS if found.get(name) is not None}
        for name in row:
            metrics["filled_" + name] += 1
        rows.append(row)
    metrics["rows_count"] = len(rows)
    metrics["total_found"] = int(result["total"] is not None)
    return {"total": result["total"], "rows": rows, "metrics": metrics}
