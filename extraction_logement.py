"""Périmètre et montants locatifs attestés par le titre ou la description."""

from datetime import date
from decimal import Decimal
import re
import unicodedata

NUMBER = r"(?<![\d.,])(?:\d{1,3}(?:[ .]\d{3})+|\d+)(?:[,.]\d{1,2})?(?![\d.,])"
EURO = r"(?:€|euros?\b|eur\b)"
MONEY = rf"{NUMBER}\s*{EURO}"
MONTH = r"(?:(?:/|par)\s*mois\b|mensuell?e?s?\b)"
PERIOD = rf"(?:\s*{MONTH})?"
HC = r"(?:hors charges|charges non (?:comprises|incluses)|h\.?c\.?)\b"
CC = r"(?:(?:toutes? )?charges (?:comprises|incluses|inclues)|t?c\.?c\.?)\b"
LABEL = rf"(?:{HC}|{CC})"
CHARGES_NAME = r"(?:provisions? (?:sur|pour|de) charges|(?:forfait de )?charges)"
CHARGE_COMPONENT = (
    rf"(?:(?P<before>{MONEY}){PERIOD}\s*(?:de\s+)?{CHARGES_NAME}"
    rf"|{CHARGES_NAME}(?: mensuelles)?\s*[:=]?\s*(?P<after>{MONEY}){PERIOD})"
)
ROOM_PREFIX = r"(?:(?:de|pour) (?:la |chaque )?chambre|par (?:personne|colocataire|chambre))"
WHOLE_PREFIX = r"(?:(?:du|pour (?:l'|le ))(?: ?appartement| ?logement)(?: entier| complet)?|global|total)"
SCOPE_PREFIX = rf"(?:\s+(?P<scope>{ROOM_PREFIX}|{WHOLE_PREFIX}))?"
SCOPED_RENT = rf"(?:(?:montant du )?loyer(?: mensuel)?{SCOPE_PREFIX}\s*(?:de|est de)?\s*[:=]?\s*)"
SCOPE_SUFFIX = r"(?:par (?:personne|colocataire|chambre)\b|pour (?:la |chaque )chambre\b|pour (?:l'appartement|le logement) entier\b)"
SUFFIX = rf"(?:\s+(?P<suffix>{SCOPE_SUFFIX}))?"
AFTER_LABEL = re.compile(
    rf"(?P<rent>{SCOPED_RENT})?(?P<amount>{MONEY}){PERIOD}{SUFFIX}"
    rf"\s*,?\s*\(?\s*(?P<status>{LABEL}){PERIOD}"
)
BEFORE_LABEL = re.compile(
    rf"{SCOPED_RENT}\(?\s*(?P<status>{LABEL})\s*\)?\s*(?:de\s+|:\s*)?"
    rf"(?P<amount>{MONEY}){PERIOD}{SUFFIX}"
)
SCOPED_AMOUNT = re.compile(
    rf"{SCOPED_RENT}(?P<amount>{MONEY}){PERIOD}{SUFFIX}"
)
DETACHED_SCOPE = re.compile(rf"(?P<amount>{MONEY}){PERIOD}\s+(?P<suffix>{SCOPE_SUFFIX})")
PLUS = re.compile(
    rf"(?P<rent>{SCOPED_RENT})?(?P<amount>{MONEY})(?P<period>{PERIOD})"
    rf"\s*(?P<status>{HC})?{SUFFIX}\s*\+\s*{CHARGE_COMPONENT}"
)
INCLUDED = re.compile(rf"\s*\)?\s*dont\s+{CHARGE_COMPONENT}")
MONTHLY_CHARGES = re.compile(
    rf"(?:charges mensuelles|provisions? mensuelles?(?: (?:sur|de|pour) charges)?|forfait mensuel de charges)"
    rf"\s*(?:de\s+)?[:=]?\s*(?P<amount>{MONEY})"
    rf"|{CHARGES_NAME}\s*(?:de\s+)?[:=]?\s*(?P<amount_period>{MONEY})\s*{MONTH}"
)
UNQUALIFIED_CHARGES = re.compile(
    rf"(?:provisions? (?:sur|de|pour) charges|charges)\s*[:=]\s*(?P<amount>{MONEY})"
)
BASE_RENT = re.compile(rf"\bloyer de base\s*[:=]?\s*(?P<amount>{MONEY})\s*{MONTH}")
ALL_INCLUDED = re.compile(
    r"\b(?:toutes les charges sont (?:comprises|incluses) dans (?:le|ce) loyer"
    r"|loyer (?:mensuel )?tout(?:es)? charges comprises)\b"
)
OTHER_PERIOD = re.compile(
    r"^\s*(?:(?:t?tc|h\.?t\.?|cc|hc)\b\s*)?\(?\s*(?:(?:/|par)\s*"
    r"(?:an(?:née)?|semaine|jour|nuit|trimestre|m[²2])|annuel(?:le)?\b|hebdomadaire\b)"
)
OTHER_PAYMENT = re.compile(
    r"\b(?:d[ée]p[ôo]t(?: de garantie)?|honoraires|caution|frais(?: d'agence)?|"
    r"assurance(?: habitation)?|[ée]tat des lieux|compl[ée]ment de loyer|"
    r"loyer de r[ée]f[ée]rence(?: major[ée])?|abonnement|parking|garage)"
    r"(?:\s+[\w'’-]+){0,4}\s*[:=]?\s*\(?\s*$"
)
RANGE = re.compile(r"\b(?:de|entre)\s*$")
SQUARE_METRES = r"m\s*(?:2|²)(?!\d)"
AREA = rf"(?P<area>{NUMBER})\s*{SQUARE_METRES}"
ROOM_AREA = re.compile(
    rf"\b(?:surface(?: habitable)? privative(?: de la chambre)?|(?:une |la )?chambre"
    rf"(?: priv[ée]e| privative| meubl[ée]e)?(?: chez (?:l'habitant|le propri[ée]taire))?)"
    rf"\s*(?:de\s+|:\s*|d'environ\s+)?{AREA}"
    rf"|{AREA.replace('(?P<area>', '(?P<before>')}\s*(?:privatifs?|pour la chambre)\b"
)
TOTAL_AREA = re.compile(
    rf"\b(?:(?:surface|superficie) (?:totale|habitable (?:totale|du logement|de l'appartement))"
    rf"|(?:appartement|logement|maison)(?: entier| complet)?|[tf]\s*[1-9])"
    rf"\s*(?:de\s+|[-:]\s*|d'environ\s+)?{AREA}"
    rf"|\bsurface habitable\s*(?:de\s+|:\s*)?{AREA.replace('(?P<area>', '(?P<habitable>')}"
)
SHARED_ROOM = re.compile(
    r"\b(?:chambres?\s+(?:(?:priv[ée]e|privative|meubl[ée]e|disponible|à louer|libre|individuelle)s?\s+)?"
    r"(?:en|dans (?:une|la)|de)\s+coll?oc(?:ation)?|remplacement\s+(?:d'un |de )?colocataire"
    r"|(?:recherch\w*|cherch\w*)\s+(?:un(?:e)? |nouve(?:l|lle) )?colocataire"
    r"|(?:chambre|colocataire)\s+(?:au sein d'une coloc(?:ation)?)|pour (?:la nouvelle|le nouveau) colocataire)\b"
)
ROOM_FOR_YOU = re.compile(r"\b(?:votre chambre|vous b[ée]n[ée]ficiez d'une chambre)\s+(?:priv[ée]e|privative|individuelle)\b")
SHARED_CONTEXT = re.compile(r"\b(?:coll?ocation|vos colocataires|appartement partag[ée]e?)\b")
ROOM_TITLE = re.compile(
    r"^(?:(?:exclusivit[ée]|à louer|location|loue)(?:\s+d'une)?\s*[:!,-]?\s*)*"
    r"(?:une\s+)?(?:chambre(?:s)?|chambrette)\b"
)
ROOM_BODY = re.compile(
    r"\b(?:loue|propose|location d'une|à louer)\s+(?:une\s+|grande\s+|belle\s+)?"
    r"chambre(?:\s+à louer|\s+(?:individuelle|privative|priv[ée]e|meubl[ée]e)|\s+de\s+\d)"
)
HOST = re.compile(r"\b(?:chambre.{0,50}chez (?:l'habitant|le propri[ée]taire)|chambre chez moi|chez l'habitant)\b")
ALTERNATIVE = re.compile(
    r"\b(?:chambre en coloc(?:ation)? ou location compl[èe]te|"
    r"(?:[àa] la|par) chambre ou (?:en entier|l'appartement entier|le logement entier)|"
    r"(?:location|appartement|logement) (?:compl[èe]te?|entier) ou (?:[àa] la chambre|en colocation))\b"
)
NOT_ALLOWED = re.compile(
    r"\b(?:pas (?:de|adapt[ée]e?s? à la|pour la) coloc(?:ation)?|"
    r"(?:ni|sans) coloc(?:ation)?|coloc(?:ation)? (?:non (?:accept[ée]e|autoris[ée]e|possible)|"
    r"impossible|refus[ée]e|interdite))\b"
)
ALLOWED = re.compile(
    r"\b(?:coll?oc(?:ation)?\s+(?:(?:est|pour (?:deux|trois|\d)(?: personnes)?|[ée]tudiante?)\s+)?"
    r"(?:accept[ée]e?|autoris[ée]e?|possible|bienvenue)|colocataires? accept[ée]e?s?|"
    r"(?:acceptons|accepte|accepter|possibilit[ée] de) (?:la )?coloc(?:ation)?|"
    r"id[ée]al(?:e)? (?:pour|en) (?:une |la )?coloc(?:ation)?)\b"
)
WHOLE = re.compile(
    r"\b(?:appartement|appart|studio|studette|maison|duplex|triplex|loft|"
    r"(?:[tf]\s*[1-9]|[1-9]\s*(?:pi[èe]ces?|p)))(?=\b|m[²2])"
)
ROOM_TYPES = {"chambre", "chez_habitant", "colocation"}
WHOLE_TYPES = {"entier", "entier_colocation"}


def normalize(text):
    text = unicodedata.normalize("NFC", text).lower().replace("’", "'")
    return " ".join(text.split())


def decimal_value(text):
    value = re.search(NUMBER, text)[0].replace(" ", "")
    if re.search(r"\.\d{3}(?:,|$)", value):
        value = value.replace(".", "")
    return Decimal(value.replace(",", "."))


def single(values):
    values = set(values)
    return next(iter(values)) if len(values) == 1 else None


def matching_amounts(amounts, price):
    if price is None:
        return set()
    raw = Decimal(str(price))
    exact = {value for value in amounts if value == raw}
    if exact or raw != raw.to_integral_value():
        return exact
    # Le flux arrondit parfois un montant renseigné au centime.
    return {value for value in amounts if abs(value - raw) < Decimal("0.50")}


def housing_type(title, body):
    if ALTERNATIVE.search(title) or ALTERNATIVE.search(body):
        return "indetermine"
    subject_room = ROOM_TITLE.search(title)
    body_room = ROOM_TITLE.search(body) or ROOM_BODY.search(body)
    if HOST.search(title) or HOST.search(body):
        return "chez_habitant"
    individual = ROOM_FOR_YOU.search(body) or subject_room or body_room
    if (SHARED_ROOM.search(title) or SHARED_ROOM.search(body)
            or (individual and (SHARED_CONTEXT.search(title) or SHARED_CONTEXT.search(body)))):
        return "colocation"
    if subject_room or body_room:
        return "chambre"
    whole = WHOLE.search(title) or WHOLE.search(body[:140])
    accepts = ALLOWED.search(title) or ALLOWED.search(body)
    if whole:
        return "entier_colocation" if accepts and not NOT_ALLOWED.search(title + " " + body) else "entier"
    return "indetermine"


def scope_of(match):
    label = match.groupdict().get("scope") or match.groupdict().get("suffix")
    if not label:
        return None
    return "room" if re.search(r"chambre|personne|colocataire", label) else "whole"


def is_rent_candidate(text, match):
    before = text[max(0, match.start() - 90):match.start()]
    after = text[match.end():]
    if OTHER_PERIOD.match(after):
        return False
    if OTHER_PAYMENT.search(before):
        return False
    if re.search(r"\b\d+\s+mois\s+de\s*$", before):
        return False
    if re.search(r"\b[àa] partir de\s*$", before):
        return False
    if RANGE.search(before) and re.match(r"\s*(?:à|et)\s*\d", after):
        return False
    if re.search(rf"{MONEY}\s*(?:à|et|-)\s*$", before):
        return False
    return True


def price_details(title, body, kind, price):
    default_scope = "room" if kind in ROOM_TYPES else "whole" if kind in WHOLE_TYPES else "unknown"
    scoped_prices = set()
    rated = set()
    pairs = set()
    charges_only = set()
    provisions = set()
    bases = set()
    for text in (title, body):
        for pattern in (BEFORE_LABEL, AFTER_LABEL, PLUS, SCOPED_AMOUNT, DETACHED_SCOPE):
            for match in pattern.finditer(text):
                if not is_rent_candidate(text, match):
                    continue
                scope = scope_of(match)
                amount = decimal_value(match["amount"])
                end = text[match.end():]
                # Les mots par chambre/personne viennent aussi après « CC ».
                if not scope:
                    trailing = re.match(rf"\s*\)?\s*(?P<suffix>{SCOPE_SUFFIX})", end)
                    scope = scope_of(trailing) if trailing else None
                if scope:
                    scoped_prices.add((scope, amount))
                if pattern is PLUS:
                    if match["rent"] or match["period"] or match["status"]:
                        charge = decimal_value(match["before"] or match["after"])
                        pairs.add((scope, amount, charge, amount + charge))
                    continue
                status = match.groupdict().get("status")
                if status is None:
                    continue
                label = "HC" if re.match(HC, status) else "CC"
                rated.add((scope, label, amount))
                if label == "CC" and (part := INCLUDED.match(end)):
                    charge = decimal_value(part["before"] or part["after"])
                    if amount > charge:
                        pairs.add((scope, amount - charge, charge, amount))
        for match in MONTHLY_CHARGES.finditer(text):
            if not OTHER_PERIOD.match(text[match.end():]):
                charges_only.add(decimal_value(match["amount"] or match["amount_period"]))
        for match in UNQUALIFIED_CHARGES.finditer(text):
            if not OTHER_PERIOD.match(text[match.end():]):
                provisions.add(decimal_value(match["amount"]))
        bases.update(decimal_value(match["amount"]) for match in BASE_RENT.finditer(text))

    for scope, hc, _, cc in pairs:
        if scope:
            scoped_prices.update(((scope, hc), (scope, cc)))
    matching = matching_amounts({amount for _, amount in scoped_prices}, price)
    scopes = {scope for scope, amount in scoped_prices if amount in matching}
    explicit_scope = single(scopes)
    scope = explicit_scope if explicit_scope else default_scope if not scopes else "unknown"
    result = {"priceScope": scope if price is not None else "unknown", "chargeStatus": None,
              "rentExcludingCharges": None, "monthlyCharges": None, "rentIncludingCharges": None}
    if scope == "unknown":
        explicitly_rated = matching_amounts({amount for _, _, amount in rated}, price)
        result["chargeStatus"] = single(label for _, label, amount in rated if amount in explicitly_rated)
        return result

    # Une annonce mixte ne permet de réutiliser que les valeurs qualifiées.
    compatible = {scope, None} if scope == default_scope else {scope}
    linked = {(hc, charge, cc) for origin, hc, charge, cc in pairs if origin in compatible}
    hc_values = {value for origin, label, value in rated if origin in compatible and label == "HC"}
    cc_values = {value for origin, label, value in rated if origin in compatible and label == "CC"}
    one_scope = scope == default_scope and all(origin == scope for origin, _ in scoped_prices)
    base = single(bases)
    charge = single(charges_only)
    if (one_scope and scope == "whole" and price is not None and base is not None and charge is not None
            and base + charge == Decimal(str(price)) and not hc_values and not cc_values):
        linked.add((base, charge, base + charge))
    hc_values.update(hc for hc, _, _ in linked)
    cc_values.update(cc for _, _, cc in linked)
    all_matches = matching_amounts(hc_values | cc_values, price)
    hc = single(all_matches & hc_values)
    cc = single(all_matches & cc_values)
    if price is not None and cc is None and hc is None and not (hc_values or cc_values):
        if scope == default_scope and (ALL_INCLUDED.search(title) or ALL_INCLUDED.search(body)):
            cc = Decimal(str(price))
    if cc is None and hc is None:
        if price is None and one_scope:
            base, total = single(hc_values), single(cc_values)
            if base is None or total is None or base <= total:
                result["rentExcludingCharges"] = float(base) if base is not None else None
                result["rentIncludingCharges"] = float(total) if total is not None else None
            if result["rentExcludingCharges"] is not None or result["rentIncludingCharges"] is not None:
                result["priceScope"] = scope
        if one_scope and scope == "whole" and charge is not None:
            result["monthlyCharges"] = float(charge)
        return result
    result["chargeStatus"] = "CC" if cc is not None else "HC"
    candidates = {(base, charge, total) for base, charge, total in linked if base == hc or total == cc}
    if candidates:
        reconstructed = single(candidates)
        if reconstructed:
            hc, monthly, cc = reconstructed
            result["monthlyCharges"] = float(monthly)
    else:
        if hc is None:
            other = single(hc_values)
            hc = other if other is not None and other <= cc else None
        elif cc is None:
            other = single(cc_values)
            cc = other if other is not None and other >= hc else None
        monthly = charge if one_scope and scope == "whole" else None
        if monthly is not None:
            if hc is not None and cc is None:
                cc = hc + monthly
            elif cc is not None and hc is None and cc > monthly:
                hc = cc - monthly
            if hc is not None and cc == hc + monthly:
                result["monthlyCharges"] = float(monthly)
        if one_scope and hc is not None and cc is not None and cc - hc in provisions:
            result["monthlyCharges"] = float(cc - hc)
    result["rentExcludingCharges"] = float(hc) if hc is not None else None
    result["rentIncludingCharges"] = float(cc) if cc is not None else None
    return result


def area_details(title, body, kind, area):
    private = {decimal_value(match["area"] or match["before"])
               for text in (title, body) for match in ROOM_AREA.finditer(text)}
    total = {decimal_value(match["area"] or match["habitable"])
             for text in (title, body) for match in TOTAL_AREA.finditer(text)
             if kind in WHOLE_TYPES or match["area"] is not None}
    private_area = single(private) if kind not in WHOLE_TYPES else None
    total_area = single(total)
    if total_area is None and kind in WHOLE_TYPES and not total:
        total_area = area
    return {"privateArea": float(private_area) if private_area is not None else None,
            "totalArea": float(total_area) if total_area is not None else None}


def extract_listing_details(title, body, price, area):
    title, body = normalize(title), normalize(body)
    kind = housing_type(title, body)
    return {"type": kind, **price_details(title, body, kind, price),
            **area_details(title, body, kind, area)}


# Le « e » collé au nombre vaut euro seulement s’il est suivi d’une périodicité : « 13e » reste un arrondissement.
QUOTED = rf"(?:€\s?(?P<euro_before>{NUMBER})|(?P<euro_after>{NUMBER})(?:\s?(?:€|euros?\b|eur\b)|e\b))"
ALL_IN = rf"(?:\s*,?\s*\(?(?:{LABEL}|tout (?:compris|inclus)|all included)\)?)?"
COUNT = r"(?:\d{1,2}|une?|deux|trois|quatre|cinq|six|sept|huit|neuf|dix|one|two|three)"
UNITS = (
    ("la nuit", r"(?:(?:/|par|la|per|a)\s*)?(?:nuit(?:[ée]e)?|night)\b"),
    ("par jour", r"(?:/|par|la|per|a)\s*(?:jour|journ[ée]e|day)\b"),
    ("la semaine", r"(?:/|par|la|per|a)\s*(?:semaine|week)\b"),
    ("la quinzaine", r"(?:/|par|la|per|a)\s*(?:quinzaine|fortnight)\b"),
    ("pour la période", r"(?:pour|sur|for)\s+(?:toute\s+)?(?:la|the)\s+(?:whole\s+|entire\s+)?(?:p[ée]riode|period|term)\b"),
    ("pour le séjour", r"(?:pour|sur|for)\s+(?:tout\s+)?(?:le|the)\s+(?:whole\s+|entire\s+)?(?:s[ée]jour|stay)\b"),
    (None, rf"(?:pour|for)\s+(?:les\s+)?{COUNT}\s+(?:nuit(?:[ée]e)?|jour|semaine|night|day|week)s?\b"),
)
PER_MONTH = re.compile(rf"{QUOTED}{ALL_IN}\s*(?:{MONTH}|(?:le|per|a|for one|pour un)\s+(?:mois|month)\b|/\s*month\b|monthly\b)")
MONTHLY_RENT = re.compile(rf"\b(?:loyer mensuel|monthly rent)\b[^€\d.;]{{0,30}}{QUOTED}")
OTHER_RATES = [(label, re.compile(rf"{QUOTED}{ALL_IN}\s*(?P<unit>{unit})")) for label, unit in UNITS] + [
    ("la nuit", re.compile(rf"\b(?:à|prix de|tarif de|loyer de) la nuit\s*[:=]?\s*{QUOTED}")),
    ("pour la période", re.compile(rf"\b(?:loyer|prix|tarif) (?:pour|sur) la p[ée]riode\s*(?:est de|[:=])?\s*{QUOTED}")),
    ("pour le séjour", re.compile(rf"\b(?:loyer|prix|tarif) (?:pour|sur) le s[ée]jour\s*(?:est de|[:=])?\s*{QUOTED}")),
]
# Nombre de ces tarifs dans un mois, pour écarter un service facturé à la semaine.
PER_MONTH_COUNT = {"la nuit": 30, "par jour": 30, "la semaine": 4, "la quinzaine": 2}
# Un service, une garantie ou une simple équivalence ne donne pas le loyer.
SERVICE = re.compile(
    r"\b(?:deposit|m[ée]nage|draps|linge|petit[- ]d[ée]jeuner|breakfast|cleaning|wifi|internet|[ée]lectricit[ée])\b[^.;€]{0,40}$"
)
EQUIVALENT = re.compile(r"\b(?:revient|[ée]quivaut|soit|so)\b[^.;€\d]{0,20}$")

MONTHS = ("janvier", "f[ée]vrier", "mars", "avril", "mai", "juin", "juillet", "ao[ûu]t", "septembre", "octobre",
          "novembre", "d[ée]cembre")
MONTH_NAME = "|".join(MONTHS)
STAY = re.compile(
    rf"\bdu (?:\w+di )?(?P<day>\d{{1,2}})(?:er)?(?: (?P<month>{MONTH_NAME}))?(?: \d{{4}})?(?: \([^)]*\))?"
    rf" (?:au|jusqu'au) (?:\w+di )?(?P<last_day>\d{{1,2}})(?:er)? (?P<last_month>{MONTH_NAME})\b"
)
SUBLET = re.compile(r"\bsous[- ]?lo(?:u|c)")


def short_sublet(text):
    """Vrai si toutes les dates d’une sous-location couvrent moins de quatre semaines."""
    if not SUBLET.search(text):
        return False
    lengths = []
    for stay in STAY.finditer(text):
        last, first = (next(rank for rank, name in enumerate(MONTHS, 1) if re.fullmatch(name, month))
                       for month in (stay["last_month"], stay["month"] or stay["last_month"]))
        try:
            # L’année est rarement écrite : seul compte le passage au 1er janvier.
            days = date(2026 if first <= last else 2027, last, int(stay["last_day"])) - date(2026, first, int(stay["day"]))
        except ValueError:
            return False
        lengths.append(days.days)
    return bool(lengths) and all(0 < days < 27 for days in lengths)


def quoted_rents(texts, pattern):
    """Montants présentés comme un loyer avec la périodicité du motif."""
    for text in texts:
        for match in pattern.finditer(text):
            before = text[max(0, match.start() - 90):match.start()]
            if not OTHER_PAYMENT.search(before) and not SERVICE.search(before):
                yield decimal_value(match["euro_before"] or match["euro_after"]), match


def set_aside_unconfirmed_rent(item, title, body):
    """Écarte du budget mensuel un montant que le texte de l’annonce ne donne pas au mois.

    Les sites ajoutent « /mois » à tout montant saisi. Un tarif écrit par l’annonceur peut le contredire, et des
    dates de moins d’un mois le rendent incertain. Ni un prix bas ni le mot « sous-location » ne suffisent.
    """
    published = [Decimal(str(value)) for value in (item["price"], item["rentExcludingCharges"]) if value is not None]
    if item["price"] is None:
        return
    texts = normalize(title), normalize(body)
    others = {}
    for label, pattern in OTHER_RATES:
        for amount, match in quoted_rents(texts, pattern):
            if not EQUIVALENT.search(match.string[:match.start()]):
                others.setdefault(amount, label or match["unit"])
    dated = short_sublet(" ".join(texts))
    if not others and not dated:
        return
    monthly = {amount for pattern in (PER_MONTH, MONTHLY_RENT) for amount, _ in quoted_rents(texts, pattern)}
    contradicted = next((amount for amount in published if amount in others), None)
    confirmed = any(amount in monthly for amount in published)
    if contradicted is not None and not confirmed:
        quoted, period = contradicted, others[contradicted]
        note = "Tarif donné par le texte de l’annonce, hors budget mensuel."
    else:
        quoted, period = published[0], None
        if contradicted is None:
            # Un loyer mensuel est aussi écrit : la périodicité du site est plausible. Un abonnement ne compte pas.
            if confirmed or any(amount * 2 >= quoted for amount in monthly):
                return
            contradicted = next((amount for amount, label in others.items()
                                 if amount * PER_MONTH_COUNT.get(label, 1) * 2 >= quoted), None)
        if contradicted is not None:
            shown = f"{contradicted.normalize():,f}".replace(",", "\u202f").replace(".", ",")
            note = f"Périodicité à vérifier : l’annonce indique {shown} € {others[contradicted]}."
        elif dated:
            note = "Périodicité à vérifier : séjour de moins d’un mois, sans tarif détaillé dans l’annonce."
        else:
            return
    item.update(price=None, rentIncludingCharges=None, rentExcludingCharges=None, monthlyCharges=None,
                chargeStatus=None, quotedPrice=int(quoted) if quoted == int(quoted) else float(quoted), priceNote=note)
    if period:
        item["pricePeriod"] = period
