"""Détails attestés par le texte d’une annonce : chaque valeur garde la phrase qui la justifie.

Un silence ne dit rien : un champ absent reste inconnu.
"""

from datetime import date, timedelta
import re
import unicodedata

EURO = r"(?<![\d.,])(\d{1,3}(?:[ .]\d{3})+|\d+)( ?[.,]\d{1,2})?\s*(?:€|euros?\b)"
PER_SQUARE_METRE = r"(?!\s*(?:TTC\s*)?(?:/|par|le|du)\s*m(?:²|2|[èe]tre))"
# Reste dans la phrase, sans s’arrêter au point d’un montant.
NEAR = r"(?:[^.!?\n]|\.(?=\d))"
# Les séparateurs fantaisistes d’un numéro sont acceptés, une date complète est laissée en place.
CONTACT = re.compile(r"\S+@\S+|(?!\d{2}/\d{2}/\d{4})(?:\(?\+33\)?|\(33\)|\b0033|(?<![\d/])\b0|\b[Zz][ée]ro)"
                     r"\s?\(?0?\)?\s?[1-9](?:[\s./\-]{0,3}\d{2}){4}\b")
MONTHS = {name: rank for rank, names in enumerate((
    ("janvier",), ("février", "fevrier"), ("mars",), ("avril",), ("mai",), ("juin",), ("juillet",), ("août", "aout"),
    ("septembre",), ("octobre",), ("novembre",), ("décembre", "decembre")), 1) for name in names}
ORDINALS = {"premier": 1, "deuxième": 2, "second": 2, "troisième": 3, "quatrième": 4, "cinquième": 5, "sixième": 6,
            "septième": 7, "huitième": 8}


def readable(text):
    text = re.sub(r"<[^>]+>", " ", unicodedata.normalize("NFC", text or "")).replace("’", "'")
    return re.sub(r"[^\S\n]+", " ", text)


def pattern(text):
    return re.compile(text, re.I)


def without_contacts(text):
    return CONTACT.sub("[coordonnée retirée]", text)


def found(text, match, value):
    # Les coordonnées partent avant la coupe : un numéro tronqué ne serait plus reconnu.
    before = without_contacts(text[:match.start()]).rsplit("\n", 1)[-1][-45:]
    after = without_contacts(text[match.start():]).split("\n", 1)[0]
    after = after[:match.end() - match.start() + 45]
    return {"value": value, "quote": " ".join((before + after).split())}


FLOOR = pattern(r"\b(?:(\d{1,2}) ?(?:er|[èe]re|i?[èe]me|nde?|e|ᵉ|ᵉʳ)|(" + "|".join(ORDINALS) + r")) (?:et dernier )?[ée]tage\b")
GROUND_FLOOR = pattern(r"\brez[- ]de[- ]chauss[ée]e|\b(?:au|en|ce|niveau) rez[- ]de[- ]jardin|\bRDC\b")
# Ce qui occupe le rez-de-chaussée de l’immeuble ne situe pas le logement.
ELSEWHERE = pattern(r"commerc|local|locaux|v[ée]los?|gardien|poussette|laverie|buanderie|restaurant|magasin|supermarch"
                    r"|bo[uî]tes? aux lettres|hall|parking|salle (?:de sport|commune)|boulangerie|cave")


def floor(text):
    places = {}
    for match in FLOOR.finditer(text):
        places.setdefault(int(match[1]) if match[1] else ORDINALS[match[2].lower()], match)
    for match in GROUND_FLOOR.finditer(text):
        sentence = re.split(r"[.!?\n]", text[:match.start()])[-1]
        if not ELSEWHERE.search(sentence):
            places.setdefault(0, match)
    if len(places) == 1:
        value, match = places.popitem()
        return found(text, match, value)


NO_ELEVATOR = pattern(r"(?:\bsans|\bpas d'|\bni) ?ascenseur|\bascenseur ?: ?non\b|\bnon desservi par (?:un )?ascenseur")
ELEVATOR = pattern(r"\bascenseur\b")
TOILET = r"(?:\bwc\b|\bw\.c\.?|\btoilettes?\b|\bsanitaires?\b)"
NO_LANDING_TOILET = pattern(rf"\b(?:pas de|sans|aucune?s?) {TOILET}[^.!?\n]{{0,20}} palier")
# Entre les toilettes et le palier, seuls des mots qui les décrivent : « WC et un débarras sur le palier » ne compte pas.
DESCRIBED = (r"(?:[ ,]+(?:communs?|communes?|partag[ée]e?s?|privatifs?|privatives?|priv[ée]e?s?|collecti\w+|ind[ée]pendante?s?"
             r"|s[ée]par[ée]e?s?|situ[ée]e?s?|se trouvent?|sont|est)){0,3},? ")
LANDING_TOILET = pattern(rf"{TOILET}{DESCRIBED}sur (?:le |un )?(?:m[êe]me )?palier\b"
                         rf"|{TOILET}[^.!?\n]{{0,40}}\b(?:[àa] l'[ée]tage\b[^.!?\n]{{0,15}}(?:commun|partag)"
                         rf"|(?:communs?|communes?|partag[ée]e?s?) [àa] l'[ée]tage)")
OWN_TOILET = pattern(rf"\bsalle (?:d'eau|de bains?|de douche)[^.!?\n]{{0,30}}\b(?:avec|et) {TOILET}"
                     rf"|{TOILET} (?:s[ée]par[ée]e?s?|privatifs?|privatives?|priv[ée]e?s?|ind[ée]pendante?s?)\b")
NOW = pattern(rf"\b(?:disponible|libre|disponibilit[ée])s?\b{NEAR}{{0,20}}\b(?:imm[ée]diate(?:ment)?|de suite|(?:d[èe]s )?maintenant|d[èe]s [àa] pr[ée]sent)\b")
DATE = pattern(rf"\b(?:disponible|libre|disponibilit[ée]) ?:?{NEAR}{{0,25}}?\b(?:"
               rf"(?P<d>\d{{1,2}})[/.](?P<m>\d{{1,2}})[/.](?P<y>(?:20)?\d{{2}})\b"
               rf"|(?:(?P<day>\d{{1,2}})(?:er)? |(?:d[ée]but|mi-?|fin|en|courant) ?)(?P<month>{'|'.join(MONTHS)})\b(?: (?P<year>20\d{{2}}))?)")


def available(text, published):
    match = NOW.search(text)
    if match:
        return found(text, match, "immediate")
    match = DATE.search(text)
    if not match:
        return None
    try:
        reference = date.fromisoformat(published) if published else None
        if match["d"]:
            year = int(match["y"]) % 100 + 2000
            return found(text, match, date(year, int(match["m"]), int(match["d"])).isoformat())
        month, day = MONTHS[match["month"].lower()], int(match["day"] or 1)
        if match["year"]:
            value = date(int(match["year"]), month, day)
        elif reference:
            # Sans année : la première date possible, avec deux mois de marge avant la publication.
            value = date(reference.year, month, day)
            if value < reference - timedelta(days=60):
                value = date(reference.year + 1, month, day)
            elif value > reference + timedelta(days=305):
                value = date(reference.year - 1, month, day)
        else:
            return None
    except ValueError:
        return None
    return found(text, match, value.isoformat() if match["day"] else value.isoformat()[:7])


ENERGY = pattern(r"(?:\bDPE\b|\bclasse (?:[ée]nerg[ée]tique|[ée]nergie)|\bperformance [ée]nerg[ée]tique)(?: \(DPE\))?"
                 r" ?[:=-]? ?(?:classe |class[ée]e? )?(?-i:([A-G]))\b(?!'| venir| r[ée]alis| faire| jour)")
NO_VISALE = pattern(r"\b(?:pas (?:de |la )?|sans |hors |refus(?:ons|e|[ée]e?)? (?:de )?(?:la )?)(?:garantie )?visale\b"
                    r"|\bni (?:de )?(?:la )?(?:garantie )?visale\b|\bvisale[^.!?\n]{0,12}\b(?:non accept|refus|pas accept)|\b(?:n'accept\w*|pas accept)[^.!?\n]{0,30}\bvisale\b")
VISALE_OK = pattern(r"\bvisale\b[^.!?\n]{0,40}\b(?:accept|bienvenu|possible|ok\b)|\baccept\w*[^.!?\n]{0,60}\bvisale\b")
VISALE = pattern(r"\bvisale\b")
NEEDED = r"(?:exig|obligatoire|demand|requis|n[ée]cessaire|indispensable)"
NO_GUARANTOR = pattern(rf"\bpas besoin de garants?\b|\b(?:pas de|aucuns?) garants?\b[^.!?(\n]{{0,12}}\b{NEEDED}"
                       rf"|\bgarants?\b[^.!?\n]{{0,12}}\b(?:non|pas) {NEEDED}")
# Un bailleur qui refuse les garants attend des revenus suffisants : l’inverse de « pas nécessaire ».
GUARANTOR_REFUSED = pattern(r"\b(?:pas de|aucuns?|sans) garants?\b[^.!?(\n]{0,60}\b(?:accept|possible)")
NO_GUARANTOR_UNCLEAR = pattern(r"\b(?:pas de|aucuns?|sans) garants?\b")
GUARANTOR = pattern(rf"\b(?:garants?|caution solidaire)\b[^.!?\n]{{0,30}}\b{NEEDED}")
NO_FIXED_TERM = pattern(r"\bCDI (?:uniquement|exig|obligatoire|exclusi|requis|imp[ée]rati|seulement)"
                        r"|\b(?:uniquement|exclusivement|seulement)\b[^.!?\n]{0,25}\bCDI\b"
                        r"|\b(?:pas de|sans|hors) CDD\b|\bCDD (?:non accept|refus|exclu)")
FIXED_TERM = pattern(r"\bCDD\b[^.!?\n]{0,30}\b(?:accept|bienvenu|possible|ok\b)|\baccept\w*[^.!?\n]{0,60}\bCDD\b")
# « Complément de loyer : Aucun Honoraires… » : ce « aucun » répond à la rubrique précédente.
NO_FEES = pattern(r"\b(?:sans|(?<!:)(?<!: )aucuns?|pas de|z[ée]ro) (?:frais d'agence|honoraires?)\b")
FEES = pattern(rf"\b(?:honoraires?|frais d'agence)\b[^.!?\n€]{{0,60}}?{EURO}{PER_SQUARE_METRE}(?!\s*(?:/|par)\s*mois)")
ADVERT = pattern(r"recherche|certifi[ée]|comment [çc]a marche|/ ?mois, sans engagement")
DEPOSIT = pattern(rf"\bd[ée]p[ôo]t de garantie\b[^.!?\n€]{{0,40}}?{EURO}{PER_SQUARE_METRE}")

# Pour chaque champ, la première règle qui s’applique donne la valeur.
CHOICES = {
    "elevator": ((NO_ELEVATOR, False), (ELEVATOR, True)),
    "sharedToilet": ((NO_LANDING_TOILET, False), (LANDING_TOILET, True), (OWN_TOILET, False)),
    "visale": ((NO_VISALE, False), (VISALE_OK, True), (VISALE, None)),
    "guarantor": ((NO_GUARANTOR, "not_required"), (GUARANTOR_REFUSED, "not_accepted"), (NO_GUARANTOR_UNCLEAR, None),
                  (GUARANTOR, "required")),
    "fixedTerm": ((NO_FIXED_TERM, False), (FIXED_TERM, True)),
}


def amount(match):
    return float(re.sub(r"[ .]", "", match[1]) + (match[2] or "").strip().replace(",", "."))


def read_details(title, body, published=None):
    text = readable(title) + "\n" + readable(body)
    details = {"floor": floor(text), "availableFrom": available(text, published)}
    for field, rules in CHOICES.items():
        details[field] = next((found(text, match, value) for rule, value in rules if (match := rule.search(text))), None)
    # Des toilettes sur le palier et d’autres dans le logement : la phrase est montrée, sans conclure.
    if (landing := details["sharedToilet"]) and landing["value"] and OWN_TOILET.search(LANDING_TOILET.sub("", text)):
        landing["value"] = None
    if match := ENERGY.search(text):
        details["energy"] = found(text, match, match[1])
    # « Sans frais d’agence » vante souvent le site qui diffuse, pas ce logement.
    if match := next((match for match in NO_FEES.finditer(text) if not ADVERT.search(text[max(0, match.start() - 80):match.end() + 40])), None):
        details["agencyFees"] = found(text, match, 0)
    elif match := FEES.search(text):
        details["agencyFees"] = found(text, match, amount(match))
    # Quelques euros de dépôt sont une faute de saisie.
    if (match := DEPOSIT.search(text)) and not 0 < amount(match) < 50:
        details["deposit"] = found(text, match, amount(match))
    return {field: detail for field, detail in details.items() if detail}


def note_details(item, title, body):
    if details := read_details(title, body, item.get("published")):
        item["details"] = details
