"""The Geizhals category tree shipped in geizhals/data/categories.json."""

import json
import logging
import re
import unicodedata
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)


def fold(s: str) -> str:
    """Lowercase and strip diacritics, so "Grafikkarte" and "GRAFIKKARTE" match."""
    return unicodedata.normalize("NFKD", str(s).replace("ß", "ss")).encode("ascii", "ignore").decode().lower()


def _norm(s: str) -> str:
    return "".join(fold(s).split())


def _load_categories() -> list[dict]:
    path = Path(__file__).parent / "data" / "categories.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        logger.warning("categories.json not found -- list_categories disabled")
        return []


_CATEGORIES = _load_categories()


def _cat_code(node: dict) -> Optional[str]:
    """The `cat` id is the code a category-listing request needs."""
    idd = node.get("id") or {}
    return idd.get("cat")


def _walk_categories(nodes, trail, trail_de, out):
    for nd in nodes:
        label = nd.get("title") or ""
        label_de = nd.get("title_de") or label
        path = trail + [label]
        path_de = trail_de + [label_de]
        out.append((nd, " / ".join(path), " / ".join(path_de)))
        _walk_categories(nd.get("childs", []), path, path_de, out)


def _category_paths() -> dict[str, dict[str, list[str]]]:
    """lang -> code -> label path. search_product ignores `lang` and always
    labels at/de hits in German, so hits and facets are named from the shipped
    tree instead, which also lets a category listing name its category the same
    way a search hit does."""
    flat: list = []
    _walk_categories(_CATEGORIES, [], [], flat)
    paths: dict[str, dict[str, list[str]]] = {"en": {}, "de": {}}
    for node, path, path_de in flat:
        code = _cat_code(node)
        if code:
            paths["en"].setdefault(code, path.split(" / "))
            paths["de"].setdefault(code, path_de.split(" / "))
    return paths


CATEGORY_PATH = _category_paths()

# Everyday words that no category name contains, or only a wrong one
ALIASES = {"laptop": "nb", "smartphone": "umtsover", "handy": "umtsover", "television": "tvlcd", "tv": "tvlcd",
           "gpu": "gra16_512", "vga": "gra16_512", "fridge": "hkuehlsch"}


def _alias(name: str) -> Optional[str]:
    key = _norm(name)
    return ALIASES.get(key) or ALIASES.get(key.removesuffix("s"))


def is_accessory(code: Optional[str]) -> bool:
    return any("zubehor" in fold(label) for label in CATEGORY_PATH["de"].get(code or "") or [])


def search(query: Optional[str], lang: str = "en") -> list[dict]:
    """Every browseable category whose English or German path contains `query`
    (all of them without one), each code once, with its path in `lang`."""
    flat: list = []
    _walk_categories(_CATEGORIES, [], [], flat)
    seen: set = set()
    canonical = []
    for node, path, path_de in flat:
        code = _cat_code(node)
        if not code or code in seen:
            continue
        seen.add(code)
        canonical.append((code, path, path_de))
    q = _norm(query) if query else None
    alias = _alias(query) if query else None
    canonical.sort(key=lambda entry: entry[0] != alias)
    return [{"code": code, "path": path_de if lang == "de" else path}
            for code, path, path_de in canonical
            if not q or code == alias or q in _norm(path) or q in _norm(path_de)]


def search_filters(filters: list[dict], query: str) -> list[dict]:
    """The spec filters whose title holds every word of `query`, with all their
    values, or that hold them together with a value, with only those values.
    Titles that have the words as whole words come first, so "ram" puts "RAM ab"
    before "Programmspeicher", then the ones Geizhals itself shows up front."""
    words = fold(query).split()
    found = []
    for f in filters:
        title = fold(f.get("title") or "")
        values = [v for v in f.get("values") or [] if isinstance(v, dict)]
        in_title = all(w in title for w in words)
        if not in_title:
            values = [v for v in values if all(w in f"{title} {fold(v.get('name') or '')}" for w in words)]
        if values:
            whole = in_title and set(words) <= set(re.findall(r"\w+", title))
            found.append(((not whole, not in_title, not f.get("visible")), {**f, "values": values}))
    return [f for _, f in sorted(found, key=lambda entry: entry[0])]


def codes_for(wanted: str) -> set[str]:
    """The category codes `wanted` stands for: that exact code, or else the
    categories with that English or German name at any level (a top level such
    as "Hardware" has no code), or else those whose own name contains it. "ssd"
    is thus not every category below "Hard Drives & SSDs"."""
    if wanted.strip() in CATEGORY_PATH["en"]:
        return {wanted.strip()}
    if alias := _alias(wanted):
        return {alias}
    q = _norm(wanted)
    named: set = set()
    containing: set = set()
    for paths in CATEGORY_PATH.values() if q else ():
        for code, path in paths.items():
            labels = [_norm(label) for label in path]
            if q in labels:
                named.add(code)
            elif q in labels[-1]:
                containing.add(code)
    return named or containing
