"""Conditions de candidature et de bail attestées par une phrase de l’annonce."""

import re
import unicodedata

# Une phrase s’arrête à sa ponctuation, pas au point d’un montant comme « 19.90 € ».
WORDS = r"(?:[^.!?\n]|\.(?=\d))"
APPLYING = r"(?:candidat(?:ure|er)\w*|postuler|d[ée]p[ôo]t (?:de|du|d'un) dossier|d[ée]poser (?:un|son|votre|le) dossier|mise en relation|dossiers? locataires?)"
NEEDS = (
    r"(?<!ne )(?<!n')(?:n[ée]cessite(?:nt)?|requi[èe]r(?:t|ent)|exigent?|impose(?:nt)?)\s+(?:de souscrire\s+(?:à\s+)?)?(?:un|l')\s*abonnement"
    r"|accessibles?\s+(?:uniquement\s+|seulement\s+|exclusivement\s+)?(?:par|sur|avec(?: un)?|via(?: un)?)\s+abonnement"
    r"|r[ée]serv[ée]e?s?\s+aux\s+abonn[ée]s"
    r"|(?<!pas )(?<!non )(?:abonnement (?:\w+ ){0,2}(?:est )?(?:obligatoire|n[ée]cessaire|requis|exig[ée])\b)"
)
REQUIRED = re.compile(
    rf"(?:\bl'acc[èe]s\b|\bla candidature\b|\bles candidatures\b|\bpour (?:candidater|postuler|d[ée]poser)\b|\bun abonnement\b|\babonnement\b)"
    rf"{WORDS}{{0,220}}[.!?]?", re.I)
NEED = re.compile(NEEDS, re.I)
ABOUT_APPLYING = re.compile(APPLYING, re.I)
# Un compte gratuit, une option ou une facture du logement n’empêchent pas de candidater.
HARMLESS = re.compile(
    r"\b(?:gratuit\w*|sans abonnement|optionnel\w*|facultati\w+|non obligatoire|internet|fibre|wifi|[ée]lectricit[ée]|[ée]nergie|gaz|eau)\b", re.I)
OPTIONAL = re.compile(
    rf"\babonnement\b{WORDS}{{0,60}}\b(?:facultati\w+|optionnel\w*|gratuit\w*|pas (?:obligatoire|n[ée]cessaire|requis)|non obligatoire)\b", re.I)

MONTHLY_FEE = r"\d+(?:[.,]\d{2})?\s*€\s*(?:/|par)\s*mois"
PAID_SERVICE = re.compile(
    rf"(?:\bvous r[ée]glez\s+{MONTHLY_FEE}{WORDS}{{0,80}}\brecherche\b"
    rf"|{MONTHLY_FEE}(?:\s*\([^)]*\))?,?\s*uniquement pendant{WORDS}{{0,40}}\brecherche\b"
    rf"|\bpour seulement\s+{MONTHLY_FEE}{WORDS}{{0,80}}\brecherche de logement\b"
    rf"|\bl'utilisation du service repose sur un abonnement de\s+{MONTHLY_FEE})", re.I)

# AlloAppart fait payer l’accès aux dossiers (19,90 € par mois dans les annonces relevées) :
# son nom suffit à signaler l’annonce, sans l’écarter tant que l’obligation n’est pas écrite.
PAID_PLATFORM = re.compile(rf"{WORDS}{{0,220}}\ball[oô][ -]?appart\b{WORDS}{{0,220}}[.!?]?", re.I)


def readable(text):
    text = re.sub(r"<[^>]+>", " ", unicodedata.normalize("NFC", text or "")).replace("’", "'")
    return re.sub(r"[^\S\n]+", " ", text)


def quote(text):
    text = " ".join(text.split())
    return text if len(text) <= 240 else text[:239].rsplit(" ", 1)[0] + "…"


def note_conditions(item, title, body):
    for field, condition in (("application", application_access(title, body)), ("lease", lease_condition(title, body))):
        if condition:
            item[field] = condition


def application_access(title, body):
    """Renvoie la condition payante écrite pour candidater, avec la phrase qui la justifie.

    « required » : l’abonnement est dit nécessaire. « paid » : un service payant reçoit les candidatures,
    sans que le texte dise qu’il est le seul moyen de postuler. Sinon, rien.
    """
    text = readable(title) + "\n" + readable(body)
    for match in REQUIRED.finditer(text):
        sentence = match[0]
        if NEED.search(sentence) and ABOUT_APPLYING.search(sentence) and not HARMLESS.search(sentence):
            access = "paid" if OPTIONAL.search(text) else "required"
            return {"access": access, "quote": quote(sentence)}
    service = PAID_SERVICE.search(text) or PAID_PLATFORM.search(text)
    return {"access": "paid", "quote": quote(service[0])} if service else None


def pattern(text):
    return re.compile(text, re.I)


SECONDARY = pattern(r"r[ée]sidences? secondaires?|pied[- ]?[àa][- ]?terre|logement secondaire|secondary residence")
COMPANY = pattern(r"soci[ée]t[ée]s?\b|(?:logement|appartement|bail|location) de fonction|personnes? morales?"
                  r"|bail professionnel|bail corporate|company lease|corporate lease")
# « La société de gestion » ne dit rien du locataire attendu.
COMPANY_TENANT = pattern(
    r"(?:bail|baux|location|louer?|lou[ée]e?) (?:au nom d'une |en |à une |pour |via une |de )?(?:soci[ée]t|fonction)"
    r"|personnes? morales?|(?:company|corporate) lease|logement de fonction")
CIVIL_CODE = pattern(r"code[- ]civil|(?:bail|baux|droit) (?:de droit )?civile?s?\b")
MOBILITY = pattern(r"(?:bail|baux|contrat)(?: de| meubl[ée])? mobilit[ée]")
MAIN_HOME = pattern(r"r[ée]sidences? principales?|bail (?:classique|d'habitation|alur)"
                    r"|loi (?:alur|(?:n° ?)?89|du 6 juillet 1989)|bail (?:meubl[ée] )?loi")
ONLY = pattern(r"uniquement|exclusivement|exclusif|seulement|r[ée]serv[ée]e?s?\b|only\b|ne sera lou[ée]|sera lou[ée] qu'|!!")
# « Contact uniquement par mail » et « à seulement 5 min » ne portent pas sur le bail.
ONLY_ELSEWHERE = pattern(
    r"(?:contact|visites?|rdv|rendez-vous|sms|appel)\w*[^.]{0,20}\b(?:uniquement|exclusivement)"
    r"|(?:uniquement|exclusivement) (?:par|sur) (?:mail|sms|rdv|rendez|e-?mail|message|t[ée]l)|\b(?:à|non) seulement")
NOT_MAIN_HOME = pattern(
    r"(?:ne (?:peut|pourra|convient|sera)[^.]{0,40}(?:pas|constituer)[^.]{0,60}|non destin[ée]e? (?:à|a) (?:la |une )?"
    r"|hors |non |pas (?:en|de|pour une) )r[ée]sidence principale"
    r"|r[ée]sidence principale (?:est |effective )?(?:ailleurs|à une autre|distincte)"
    r"|(?:disposant|poss[ée]dant|ayant) (?:d[ée]j[àa] )?d'une r[ée]sidence principale|implique[^.]{0,60}r[ée]sidence principale")
# Une mention de la loi dans un barème, un texte de copropriété ou une exclusion n’offre pas un bail de résidence principale.
NOT_AN_OFFER = pattern(
    r"hors (?:champ )?(?:de la )?loi|exclus?[^.]{0,30}champ|conditions exclues|non soumis|€ ?/ ?m|euros ?/ ?m"
    r"|copropri|selon la nature|dispositions|id[ée]al|parfait|justificatif")
FEES = pattern(r"honoraires?|bar[èe]me|frais d'agence|loyer de r[ée]f[ée]rence|en cas de bail|\bsi bail"
               r"|d[ée]p[ôo]t de garantie|€ ?/ ?m|articles? \d")
TENTATIVE = pattern(r"possib|[ée]ligible|accept|selon profil|n[ée]gociable|id[ée]al|parfait|si besoin|bienvenu")
LETTING = pattern(r"bail|baux|locat|lou[ée]|lease|propos|disponible")
USE = pattern(r"bail|baux|location|usage|louer")
MOBILITY_OFFER = pattern(r"en bail|le cadre|disponible|location bail|^bail mobilit")
NOT_SECONDARY = pattern(r"pas d'une r[ée]sidence secondaire")
SENTENCES = re.compile(r"(?<=[.!?;])\s+(?=[A-ZÉÀ•\-–*])|\n+|\s[•–]\s|\s-\s")
# La condition et le barème se suivent parfois sans point : « (résidence secondaire) Honoraires : … ».
CLAUSES = re.compile(r"(?=\b(?i:honoraires)\b)|(?=\bNB ?:)|(?<=\))\s+(?!OU\b)(?=[A-ZÉ])")


def clauses(text):
    for sentence in SENTENCES.split(text):
        for clause in CLAUSES.split(sentence):
            if clause.strip():
                yield clause.strip()


def excerpt(clause, match):
    start, end = max(0, match.start() - 110), min(len(clause), match.end() + 120)
    return " ".join((("…" if start else "") + clause[start:end].strip() + ("…" if end < len(clause) else "")).split())


def read_clause(clause):
    """Renvoie (offre explicite ou None, rang de la mention à confirmer, extrait), ou rien si le bail n’est pas en cause."""
    subject = next((match for match in (p.search(clause) for p in (SECONDARY, COMPANY, CIVIL_CODE, MOBILITY, MAIN_HOME))
                    if match), None)
    if not subject or NOT_SECONDARY.search(clause):
        return None
    text = excerpt(clause, subject)
    if FEES.match(clause) or (FEES.search(clause[:subject.start()]) and not ONLY.search(clause)):
        return None, 5, text
    secondary, company, civil, mobility, not_main = (
        bool(p.search(clause)) for p in (SECONDARY, COMPANY, CIVIL_CODE, MOBILITY, NOT_MAIN_HOME))
    only = bool(ONLY.search(ONLY_ELSEWHERE.sub("", clause)))
    if company and not (civil or secondary or COMPANY_TENANT.search(clause)):
        return None
    # « Idéal pied-à-terre » vante le logement sans fixer de condition.
    if secondary and not (civil or company or only or not_main or USE.search(clause)):
        return None
    tentative, other = bool(TENTATIVE.search(clause)), civil or secondary or company
    if MAIN_HOME.search(clause) and not not_main and not NOT_AN_OFFER.search(clause) and LETTING.search(clause):
        return "main", 0, text
    if mobility and other and only:
        return "mobility_or_not_main", 0, text
    if mobility and not other and not tentative and (only or MOBILITY_OFFER.search(clause)):
        return "mobility", 0, text
    if (only or not_main) and secondary and company:
        return "secondary_or_company", 0, text
    if (only or not_main) and secondary and not tentative:
        return "secondary", 0, text
    if only and company and not tentative:
        return "company", 0, text
    if not_main:
        return "not_main", 0, text
    return None, 1 if secondary or company else 0 if civil and only else 2 if civil else 3 if mobility else 4, text


def lease_condition(title, body):
    """Classe le bail d’après une phrase explicite. Une mention isolée ou un barème reste « unsure »."""
    offers, mentions = {}, []
    for clause in clauses(readable(title) + " . " + readable(body)):
        reading = read_clause(clause)
        if not reading:
            continue
        kind, rank, text = reading
        if kind:
            offers.setdefault(kind, text)
        else:
            mentions.append((rank, text))
    if not offers:
        return {"kind": "unsure", "quote": min(mentions, key=lambda mention: mention[0])[1]} if mentions else None
    main = offers.pop("main", None)
    if main:
        if offers:
            return {"kind": "unsure", "quote": main}
        others = any(rank < 5 for rank, _ in mentions) or any(p.search(main) for p in (CIVIL_CODE, SECONDARY, COMPANY))
        return {"kind": "main_or_other" if others else "main", "quote": main}
    if "mobility_or_not_main" in offers or ("mobility" in offers and len(offers) > 1):
        return {"kind": "mobility_or_not_main", "quote": offers.get("mobility_or_not_main") or offers["mobility"]}
    if "mobility" in offers:
        return {"kind": "mobility", "quote": offers["mobility"]}
    if "secondary_or_company" in offers or {"secondary", "company"} <= offers.keys():
        return {"kind": "secondary_or_company", "quote": offers.get("secondary_or_company") or offers["secondary"]}
    for kind in ("secondary", "company"):
        if kind in offers:
            return {"kind": kind, "quote": offers[kind]}
    return {"kind": "secondary_or_company", "quote": offers["not_main"]}
