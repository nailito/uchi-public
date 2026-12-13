"""Première date de diffusion connue de chaque annonce, conservée quand le diffuseur la remonte."""


def first_publications(listings, previous):
    """Renvoie la plus ancienne date lue par identifiant, y compris pour les annonces absentes."""
    previous = previous or {}
    known = dict((previous.get("tracking") or {}).get("firstPublished") or {})
    for item in [*previous.get("listings", []), *listings]:
        dates = [value[:10] for value in (known.get(item["id"]), item.get("published"), item.get("createdAt")) if value]
        if dates:
            known[item["id"]] = min(dates)
    return known
