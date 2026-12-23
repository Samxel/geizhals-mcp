"""Telling a model or an ad title apart from the products that merely resemble
it: token matching, sibling-variant filtering and category detection."""

import re
from typing import Optional

from geizhals import api, summaries
from geizhals.categories import CATEGORY_PATH, fold, is_accessory

_TOKEN_RE = re.compile(r"[a-z0-9]+")
# Ad titles fuse the series and the model number ("RTX5070", "GTX1080Ti"); Geizhals
# always spaces them. Split those so the two sides are comparable.
_FUSED_RE = re.compile(r"^([a-z]{2,4}(?=\d{3})|[a-z]{4}(?=\d{2})|[a-z]{5,})(\d{1,5})([a-z]{0,3})$")
# Geizhals writes "128GB", ads as often "128 GB"
_SPACED_UNIT_RE = re.compile(r"\b(\d+)\s+(gb|tb|mb|mm|hz)\b")
# A lens is told apart by its aperture, written "f/1.4", "f1.4" or just "50mm 1.4"
_APERTURE_RE = re.compile(r"(?:(?<=mm )f?/?|\bf/?)(\d{1,2})(?:[.,](\d))?(?![\da-z])(?:-\d{1,2}(?:[.,]\d)?)?")
_CONSOLE_RE = re.compile(r"\bps([1-5])\b")
# What tells two generations apart: "5070", but also "M2" and "S24".
_MODEL_NUMBER_RE = re.compile(r"^[a-z]?\d+$")
# Numbers that are not part of a model's name: battery health ("Akku 91%"),
# how many extras come along ("2 Controller") and decimals ("6.1 Zoll").
_ASIDE_RE = re.compile(
    r"\b(?:(?:akku|batterie)\w*\W+(?:(?:bei|noch|auf|zustand|kapazitat|gesundheit)\W+)?)?\d{1,3}\s*%"
    r"(?:\s*(?:akku|batterie)\w*)?"
    r"|\b\d\s*x?\s*(?=controller|spiel|game|stuck|stk|kabel|hulle|akku|jahr|monat)"
    r"|\b(?:\d\s*x\s*)?\d{1,2}[.,]\d{1,2}(?:\s*ah\b|(?![a-z0-9]))")

# Words a marketplace ad title carries but a Geizhals product name never does.
# Dropping them is what makes the token overlap between the two comparable.
_AD_NOISE = {
    "neu", "neuwertig", "gebraucht", "defekt", "ovp", "originalverpackt", "verpackung",
    "rechnung", "garantie", "gewahrleistung", "versand", "abholung", "selbstabholung",
    "reserviert", "verkauft", "vb", "fixpreis", "np", "wie", "sehr", "gut", "guter",
    "zustand", "wenig", "kaum", "benutzt", "genutzt", "gunstig", "verkaufe", "verkauf",
    "biete", "inkl", "und", "mit", "fur", "der", "die", "das", "eur", "euro", "stk",
    "neuwertiger", "top", "moglich", "controllern", "voll", "funktionsfahig", "originalverpackung",
    "ich", "mein", "meine", "meinen", "zu", "von", "nur", "privat", "privatverkauf",
    "tausch", "inklusive", "ungeoffnet", "versiegelt", "neupreis", "kaufbeleg",
}

# Tokens that separate one model from its sibling. A candidate that carries one
# the query does not (or the other way round) is a different product, not a
# near miss -- "4070" vs "4070 Ti" vs "4070 Super".
_VARIANT_TOKENS = {"ti", "super", "xt", "xtx", "pro", "max", "plus", "ultra", "mini", "le"}

# Geizhals names some products' colours in English and some in German.
_COLOURS = {"schwarz": "black", "weiss": "white", "blau": "blue", "rot": "red",
            "grun": "green", "grau": "gray", "grey": "gray", "silber": "silver", "gelb": "yellow",
            "rosa": "pink", "lila": "purple", "violett": "purple"}

# An uncategorised hit is one shop's marketplace feed, not a Geizhals product
# page: mostly prebuilt PCs and bundles whose long names spell out the very card
# or phone being matched, so they cover every query word and would otherwise
# score like the product itself.
UNCATEGORISED_FACTOR = 0.6
ACCESSORY_FACTOR = 0.75

# What a match needs to be acted on; the rest of a search hit is a get_product
# call away once the right candidate is known.
CANDIDATE_FIELDS = {"id", "name", "category_code", "best_price", "offer_count", "available", "shop", "url",
                    "alltime_price_min", "alltime_price_max", "alltime_last_date"}


def title_tokens(text: str) -> list[str]:
    """Comparable tokens of a product name or ad title: folded, de-noised, with
    fused series+number tokens split apart."""
    text = _CONSOLE_RE.sub(r"playstation \1", _SPACED_UNIT_RE.sub(r"\1\2", fold(text or "")))
    text = _APERTURE_RE.sub(lambda m: f" f{m[1]}{m[2] or 0} ", text)
    out = []
    previous = ""
    for token in _TOKEN_RE.findall(_ASIDE_RE.sub(" ", text)):
        before, previous = previous, token
        if token in _AD_NOISE or (len(token) < 2 and not _is_model_suffix(token, before)):
            continue
        fused = _FUSED_RE.match(token)
        out.extend([part for part in fused.groups() if len(part) > 1] if fused else [token])
    return out


def _is_model_suffix(token: str, before: str) -> bool:
    """Whether a single character is the model itself: "iPhone 8", "Switch 2",
    "Xbox Series X"."""
    if token.isdigit():
        return len(before) > 1 and before.isalpha() and before not in _AD_NOISE
    return token in ("x", "s") and before == "series"


def _explained(token: str, category: Optional[str]) -> bool:
    """Whether an ad word only names the product type, which Geizhals puts in the
    category path rather than the name ("Kopfhörer", "Waschmaschine")."""
    if len(token) < 5:
        return False
    for lang in ("de", "en"):
        top, *labels = CATEGORY_PATH[lang].get(category or "") or [""]
        # the middle level of Games is the console ("Nintendo Switch 2"), and a
        # game for it must not pass as the console
        for label in labels[1:] if top == "Games" else labels:
            if any(word.startswith(token) for word in _TOKEN_RE.findall(fold(label))):
                return True
    return False


def match_score(query: set, name: str, category: Optional[str] = None) -> float:
    """Heuristic 0-1 confidence that `name` is the same product as the query
    tokens: how much of the query the name covers, discounted when the name
    carries extra words, and heavily discounted on a model-number or
    variant-marker mismatch. Words that `category` accounts for are not held
    against the name."""
    query = {_COLOURS.get(t, t) for t in query}
    candidate = {_COLOURS.get(t, t) for t in title_tokens(name)}
    query = {t for t in query if t in candidate or not _explained(t, category)}
    if not query or not candidate:
        return 0.0
    covered = query & candidate
    if not covered:
        return 0.0
    # Geizhals appends the specs after the first comma ("..., 12GB GDDR7, HDMI");
    # score how specific the match is against the name proper, not that tail.
    head = {_COLOURS.get(t, t) for t in title_tokens((name or "").split(",")[0])} or candidate
    matched_head = len(query & head)
    # A word the query does not account for is weak evidence against a match --
    # product names are simply longer than ad titles. Half-weight it, so a short
    # name does not out-rank a better match that merely spells more out.
    unexplained = (len(head) - matched_head) * 0.5
    specificity = matched_head / (matched_head + unexplained) if matched_head else 0.0
    score = len(covered) / len(query) * (0.75 + 0.25 * specificity)
    numbers = {t for t in query if _MODEL_NUMBER_RE.match(t)}
    if numbers and not numbers <= candidate:
        score *= 0.4
    if (_VARIANT_TOKENS & candidate) ^ (_VARIANT_TOKENS & query):
        score *= 0.5
    if is_accessory(category):
        # a cage for a camera spells out the camera's name
        score *= ACCESSORY_FACTOR
    return round(min(score, 1.0), 3)


def query_words(tokens: list[str]) -> list[str]:
    """What to search a title's tokens as. Geizhals names colours in either
    language and writes an aperture as "1.4", so these only count in the score."""
    words = [t for t in tokens if t not in _COLOURS and t not in _COLOURS.values()
             and not re.fullmatch(r"f\d{2,3}", t)]
    return words or tokens


def median(values: list[float]) -> Optional[float]:
    if not values:
        return None
    ordered = sorted(values)
    mid = len(ordered) // 2
    return ordered[mid] if len(ordered) % 2 else round((ordered[mid - 1] + ordered[mid]) / 2, 2)


def model_variants(hits: list[dict], wanted: set) -> list[dict]:
    """Hits that really are the wanted model: every model word present, and no
    variant marker the model itself does not carry -- "RTX 4070" must not be
    priced off a 4070 Ti or a 4070 Super."""
    out = []
    for hit in hits:
        tokens = set(title_tokens(hit.get("name") or ""))
        if wanted <= tokens and not (_VARIANT_TOKENS & tokens) - wanted:
            out.append(hit)
    return out


async def detect_category(model: str, wanted: set, *, loc: str, hloc) -> Optional[str]:
    """Guess which category a model name belongs to.

    An unscoped search for an expensive product is dominated by things that are
    not it: cases and water blocks below it, prebuilt systems and notebooks
    above. Both are excluded here -- containing products carry many words the
    model name does not explain and lose on match score, and of the categories
    that survive that cut the product's own is the dearest, because anything
    borrowing a model's name to sell an accessory is cheaper than the model.
    """
    data = await api.search_products(model, loc=loc, hloc=hloc, lang="en", sort="", rows=30)
    hits = [summaries.search_hit(p) for p in (data.get("products") or [])]
    hits = [h for h in hits if h["category_code"] and h["name"]]
    variants = model_variants(hits, wanted)
    # a notebook names its graphics card among the specs, after the first comma
    headed = [h for h in hits if wanted <= set(title_tokens(h["name"].split(",")[0]))]
    named = [h for h in headed if h in variants]
    # an "RTX 4070 Ti" at least shows where an RTX 4070 belongs
    siblings = not named and bool(headed)
    named = named or headed or variants
    named = [h for h in named if not is_accessory(h["category_code"])] or named
    scored = [(match_score(wanted, h["name"]), h) for h in named]
    if not scored:
        return None
    cutoff = 0 if siblings else max(score for score, _ in scored) - 0.03
    by_category: dict = {}
    for score, hit in scored:
        if score >= cutoff:
            by_category.setdefault(hit["category_code"], []).append(hit)

    def rank(entry):
        prices = [h["best_price"] for h in entry[1] if h["best_price"]]
        return (median(prices) or 0, len(entry[1]))

    return max(by_category.items(), key=rank)[0]
