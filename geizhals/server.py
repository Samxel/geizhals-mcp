import argparse
import asyncio
import functools
import inspect
import json
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Literal, Optional

from mcp.server import MCPServer
from mcp.server.caching import CacheHint
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from geizhals import api, categories, matching, summaries
from geizhals.api import CategorySort, Country, Sort
from geizhals.categories import CATEGORY_PATH

HOST = "127.0.0.1"
PORT = 8000
MCP_PATH = "/mcp"

# Sent once when a client connects, so what every tool shares is said here
# instead of in each tool's description, which the model reads on every turn.
INSTRUCTIONS = """\
Geizhals price comparison for Austria and Germany. All prices are in EUR.

Which tool to use:
- a product or model by name: search_geizhals. Its hits already carry the live \
price, cheapest shop, rating and availability.
- a product type such as "washing machines": list_categories, then browse_category.
- a product type with specs ("notebook with 32 GB RAM"): list_categories, \
get_category_filters, then browse_category with filters.
- what a model costs across all its variants: get_model_price_range.
- a second-hand ad: match_geizhals, then get_model_price_range for the new price.
- more on a known id: get_product, get_price_history, get_product_ratings or \
compare_products.
- current price drops: get_deals.

Shared parameters, where a tool has them: loc is the country site, "at" \
(default) or "de". hloc adds another country's shops, the site's own always count, and defaults to \
[loc]. lang ("en" or "de") sets the language of category names. Page on with \
the next_offset a result returns.

best_price is without shipping; only get_product's offers have it. A hit \
without category_code is a single shop's own listing, whose id the other tools \
do not know.

id is one product. variant_id is shared by all sibling variants of a product \
(the OC and non-OC version of a card), so group by it but never deduplicate by \
it. Category codes come from list_categories, a hit's category_code or the \
search facets; don't guess them.

Review texts and test reports are only sent on request: get_product_ratings \
with reviews, get_product with tests. Get them when the user asks about \
quality, drawbacks or reliability. Otherwise, if a product you recommend has \
plenty of ratings or tests, offer them in one closing sentence.

available: false means a product has no live offers right now (discontinued or \
temporarily unlisted). Such hits carry their all-time price range, and \
get_product adds the last known price.

Fields without a value are left out of results. Every product, hit and deal \
has a url, and every shop offer a url straight to that shop's offer: whenever \
you name a product or an offer to the user, give its link.

Price alarms: if a wanted product is well above its all-time low or a sale \
(Black Friday, Christmas) is near, offer create_price_alarm, with an expiry_days \
that outlasts the sale. Ask for the target price and the user's e-mail, never \
guess it. Clothing: ask for one of \
get_product's sizes.
"""

# The tool list only changes with a new release, so clients on the 2026-07-28
# protocol may keep it for a day instead of asking again on every connect.
mcp = MCPServer("geizhals-mcp", instructions=INSTRUCTIONS,
                cache_hints={"tools/list": CacheHint(ttl_ms=24 * 60 * 60 * 1000, scope="public")})

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s: %(message)s')


def _prune(value):
    """Drop the null fields from every dict in `value`; lists keep their items."""
    if isinstance(value, dict):
        return {k: _prune(v) for k, v in value.items() if v is not None}
    if isinstance(value, list):
        return [_prune(v) for v in value]
    return value


# Every tool but create_price_alarm only reads, so clients can run them without
# asking each time. All but list_categories, which answers from the shipped
# tree, go out to Geizhals.
ONLINE = ToolAnnotations(readOnlyHint=True, openWorldHint=True)
LOCAL = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
# Sets the alarm at Geizhals, so a client asks first. Sending the same alarm
# again only updates it (keyed by e-mail and product), hence idempotent.
WRITES = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True,
                         openWorldHint=True)


def _slim_schema(node):
    """Cut what pydantic adds to every parameter but no model needs: a
    ``title`` that repeats the name, and for an optional parameter the
    ``"default": null`` and the ``null`` branch of its ``anyOf`` (leaving it out
    is how it is omitted). Validation still runs on the full Python signature,
    so this only shortens what the model reads on every turn."""
    if not isinstance(node, dict):
        return node
    node.pop("title", None)
    if "default" in node and node["default"] is None:
        del node["default"]
        branches = [b for b in node.get("anyOf", []) if b != {"type": "null"}]
        if branches:
            del node["anyOf"]
            if len(branches) == 1:
                node.update(branches[0])
            else:
                node["anyOf"] = branches
    for key in ("properties", "$defs"):
        for child in node.get(key, {}).values():
            _slim_schema(child)
    for key in ("items", "additionalProperties"):
        _slim_schema(node.get(key))
    for branch in node.get("anyOf", []):
        _slim_schema(branch)
    return node


def _register(fn, annotations: ToolAnnotations):
    """Register `fn` (its docstring dedented, since only Python 3.13+ does that
    itself) and slim its parameter schema."""
    mcp.tool(description=inspect.cleandoc(fn.__doc__ or ""), annotations=annotations,
             structured_output=False)(fn)
    tool = mcp._tool_manager.get_tool(fn.__name__)
    tool.parameters = _slim_schema(tool.parameters)
    return fn


def _tool(fn=None, *, annotations: ToolAnnotations = ONLINE):
    """Register `fn` as a tool whose dict result goes out as compact JSON with
    its null fields left out. Left to the SDK, a dict is pretty-printed with a
    two-space indent, which is about a third of a typical result's tokens.
    structured_output stays off: it would send every result a second time as
    structuredContent and add an output schema to the tool listing."""
    if fn is None:
        return functools.partial(_tool, annotations=annotations)

    @functools.wraps(fn)
    async def wrapper(*args, **kwargs):
        result = await fn(*args, **kwargs)
        return json.dumps(_prune(result), ensure_ascii=False, separators=(",", ":"))
    return _register(wrapper, annotations)


# One call must not be able to flood the model's context -- a 500-row search is
# ~120k tokens. Larger asks are clamped; `offset` pages through the rest.
MAX_ROWS = 50
MAX_COMPARE = 10
MAX_OFFERS = 20
ALL_OFFERS = 100
MAX_REVIEWS = 20
MAX_TESTS = 10
MAX_FILTERS = 6
MAX_FILTER_VALUES = 30


def _check_offset(offset: int) -> None:
    if offset < 0:
        raise ToolError(f"offset must not be negative (got {offset}).")


def _next_offset(offset: int, rows: int, total: Optional[int]) -> Optional[int]:
    return offset + rows if offset + rows < min(total or 0, api.MAX_HITS) else None


def _no_product(product_id: int) -> ToolError:
    return ToolError(f"No product with id {product_id}.")


async def _raw_product(product_id: int, params: dict) -> dict:
    """The query_product record of one id, or an error that names the id."""
    try:
        found = (await api.post("query_product", {"query": str(product_id), "type": "id", "params": params})
                 ).get("response") or []
    except api.UpstreamError as exc:
        if exc.status != 400:
            raise
        raise _no_product(product_id) from exc
    if not found:
        raise _no_product(product_id)
    return found[0]


def _cap(value: int, name: str) -> int:
    """`value` clamped to 1..MAX_ROWS, for a tool's row count / limit."""
    if value < 1:
        raise ToolError(f"{name} must be at least 1 (got {value}).")
    return min(value, MAX_ROWS)


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------
@_tool
async def search_geizhals(
    query: str,
    *,
    loc: Country = "at",
    hloc: Optional[list[Country]] = None,
    lang: Literal["en", "de"] = "en",
    category: Optional[str] = None,
    manufacturer: Optional[int] = None,
    sort: Sort = "",
    rows: int = 5,
    offset: int = 0,
) -> dict:
    """Search products by name, e.g. "iphone 15" or "rtx 4070". Start here
    unless you already have a product id or a category code. Product types only
    match in German ("Waschmaschine"); browse_category lists them better.

    Returns ``{total, next_offset, results, facets}``. Each hit carries its live
    ``best_price``, ``avg_price``, ``offer_count``, cheapest ``shop`` and rating,
    so "what does X cost" needs no second call. A hit with
    ``available: false`` adds ``alltime_price_min`` / ``alltime_price_max`` /
    ``alltime_last_date``. Geizhals caps ``total`` at 1000.

    ``facets``, on the first page, lists the largest categories and
    manufacturers of the whole result set with counts, to narrow a follow-up
    call with ``category`` or ``manufacturer``.

    Args:
        query: Free-text search term or an EAN.
        category: Category code to restrict to.
        manufacturer: Manufacturer id from ``facets.manufacturers``.
        sort: "" (relevance, default), "p" (cheapest first) or "-p" (most
            expensive first). A price sort drops products without a live
            price and mixes in accessories and other models, even within a
            ``category``: check the names, or take get_model_price_range for
            the cheapest of a model.
        rows: Results per page, at most 50. Default 5.
        offset: Paging offset. Default 0.
    """
    rows = _cap(rows, "rows")
    _check_offset(offset)
    ask = functools.partial(api.search_products, query, loc=loc, hloc=hloc, lang=lang, category=category,
                            manufacturer=manufacturer)
    data, plain = await asyncio.gather(
        api.window(functools.partial(ask, sort=sort), rows=rows, offset=offset, total_key="total"),
        ask(rows=1) if sort else _nothing())
    note = None
    # with no live price among the hits, a price sort falls back to matching
    # almost anything: 37 sold-out graphics cards turn into 995 ink cartridges
    if plain and (data.get("total") or 0) > (plain.get("total") or 0):
        data = await api.window(ask, rows=rows, offset=offset, total_key="total")
        note = "Nothing that matches has a live price, so these are sorted by relevance."
    if category and not data.get("total") and category not in CATEGORY_PATH["en"]:
        raise ToolError(f"Unknown category code '{category}'; look it up with list_categories.")
    # every list below can come back as an explicit null (no hits, uncategorised
    # hits, no facets), so `or []` rather than a dict default
    facets = data.get("facet_aggregates") or {}
    return {
        "total": data.get("total"),
        "next_offset": _next_offset(offset, rows, data.get("total")),
        "note": note,
        "results": [summaries.lean(summaries.search_hit(p, summaries.site_for(loc))) for p in data["products"]],
        "facets": None if offset else {
            "categories": [{"id": c.get("id"),
                            # a leaf alone ("PCIe") does not say what it is
                            "name": " / ".join((CATEGORY_PATH[lang].get(c.get("id") or "") or [c.get("name")])[-2:]),
                            "count": c.get("count")}
                           for c in summaries.largest(facets.get("categories"))],
            "manufacturers": [{"id": m.get("id"), "name": m.get("name"), "count": m.get("count")}
                              for m in summaries.largest(facets.get("manufacturer"))],
        },
    }


async def _nothing() -> None:
    return None


async def _last_known_price(product_id: int, loc: str) -> dict:
    """Last recorded price of a product that has no live offers, so a
    discontinued product still gives an agent something to compare against
    instead of a bare null."""
    try:
        data = await api.post("price_history", {"id": product_id,
                                             "params": {"days": 365, "loc": loc, "hloc": []}})
    except api.UpstreamError:
        return {}
    for point in reversed(data.get("response") or []):
        if isinstance(point, list) and len(point) >= 2 and point[1] is not None:
            date = summaries.iso_date(point[0])
            days = None
            if date:
                days = (datetime.now(timezone.utc).date() - datetime.fromisoformat(date).date()).days
            return {"last_known_price": summaries.to_float(point[1]), "last_known_date": date,
                    "days_since_last_price": days}
    return {}


@_tool
async def get_product(product_id: int, *, loc: Country = "at",
                      hloc: Optional[list[Country]] = None,
                      lang: Literal["en", "de"] = "en", n_offers: int = 3,
                      offer_sort: Literal["price", "total"] = "price", tests: int = 0) -> dict:
    """Full detail of one product: live ``best_price``, ``offer_count``,
    cheapest ``shop``, rating, ``image``, ``gtin``, ``variant_count``, the number of
    test reviews with their ``test_score`` out of 100 and the all-time price
    range (``alltime_*``, not today's price, and of ``loc``
    alone, whatever ``hloc`` adds). Without live offers it adds
    ``last_known_price``, ``last_known_date`` and ``days_since_last_price`` if
    it had any within a year.

    ``offers`` lists the cheapest shops with ``price``, ``shipping`` (cheapest
    method, left out if the shop states none), ``total``, for clothing the
    ``size`` it is for (``best_price`` may be one odd size's), the shop's own
    ``availability`` text, its ``shop_rating`` out of 5 and a ``url`` straight
    to that shop's offer.

    Args:
        product_id: The Geizhals product id, e.g. a search hit's ``id``.
        n_offers: Shop offers to list, cheapest first, at most 20. Default 3.
        offer_sort: "total" ranks them with shipping, which can change the
            winner; shops that state no shipping then come last.
        tests: Magazine tests to include with score, abstract and link, at
            most 10. Default 0.
    """
    n_offers = min(_cap(n_offers, "n_offers"), MAX_OFFERS)
    by_total = offer_sort == "total"
    # Geizhals ranks by price alone, so ranking by total needs every offer
    raw = await _raw_product(product_id, api.params(
        loc, hloc, lang=lang, n_offers=ALL_OFFERS if by_total else n_offers, add_ratings=1, merchant_details=1,
        bestprice_extrema=True, review_details=1, test_reviews=True, image_size="n"))
    product = summaries.product(raw, summaries.site_for(loc))
    offers = [summaries.offer(o, loc) for o in raw.get("offers") or [] if isinstance(o, dict)]
    if by_total:
        offers.sort(key=lambda o: o["total"] if o["total"] is not None else float("inf"))
    product["offers"] = offers[:n_offers]
    if tests > 0:
        product["tests"] = [summaries.test_report(t) for t in
                            (raw.get("test_reviews") or [])[:min(tests, MAX_TESTS)]]
    if not product["available"]:
        product.update(await _last_known_price(product_id, loc))
    return product


def _changes(points: list) -> list:
    """Keep only the points where the price moved, plus the last one. Prices sit
    still for days at a time, so a flat month is two points instead of 31 and
    the series still redraws exactly: each price holds until the next point."""
    out: list = []
    for i, (date, price) in enumerate(points):
        if not out or price != out[-1][1] or i == len(points) - 1:
            out.append([date, price])
    return out


# a few missing days are Geizhals', not the shops'
GAP_DAYS = 14


def _weekly(points: list) -> list:
    """Downsample a daily series to one point per ISO week (the week's last)."""
    by_week: dict = {}
    for date, price in points:
        by_week[datetime.fromisoformat(date).isocalendar()[:2]] = [date, price]
    return list(by_week.values())


@_tool
async def get_price_history(product_id: int, *, days: int = 31,
                            loc: Country = "at", include_series: bool = True,
                            granularity: Literal["change", "day", "week"] = "change") -> dict:
    """Price history of one product, for "has it got cheaper, should I
    wait" and for pricing something that is no longer sold.

    ``window_*`` fields cover the requested window only, ``alltime_*`` the
    product's whole listed history. When the product is not ``available``,
    ``days_since_last_price`` says how old ``last_price`` is. The ``series`` of
    ``[date, price]`` pairs only lists the days the price changed, plus the
    last one. ``gaps`` are the times it was not on sale.

    Args:
        product_id: The Geizhals product id.
        days: 31, 91, 183 or 365; other values snap to the nearest. Default 31.
        include_series: False for the summary alone. ``points`` counts the
            daily observations either way.
        granularity: "change" (default), "day" or "week" (each ISO week's last
            price).
    """
    window = min(api.HISTORY_WINDOWS, key=lambda w: abs(w - days))
    payload = {"id": product_id, "params": {"days": window, "loc": loc, "hloc": []}}
    try:
        data = await api.post("price_history", payload)
    except api.UpstreamError as exc:
        if exc.status != 400:
            raise
        raise api.UpstreamError(
            f"No product with id {product_id}, or it has no Geizhals price history, like any single "
            f"shop's own listing (no category_code on the search hit).", exc.status
        ) from exc
    meta = data.get("meta") or {}
    points = [[summaries.iso_date(p[0]), summaries.to_float(p[1])] for p in (data.get("response") or [])
              if isinstance(p, list) and len(p) >= 2 and p[1] is not None]
    prices = [p[1] for p in points]

    # meta.current_best is the live best offer and is null once a product stops
    # being offered; the series still holds what it last cost.
    current_best = summaries.to_float(meta.get("current_best"))
    last_date, last_price = points[-1] if points else (None, None)
    stale = ((datetime.now(timezone.utc).date() - datetime.fromisoformat(last_date).date()).days
             if last_date else None)

    result = {
        "window_days": window,
        "points": len(points),
        "available": current_best is not None,
        "current_best": current_best,
        "last_price": last_price,
        "last_price_date": last_date,
        "days_since_last_price": stale,
        "window_min": min(prices) if prices else None,
        "window_max": max(prices) if prices else None,
        "window_avg": round(sum(prices) / len(prices), 2) if prices else None,
        "window_change_percent": (round((prices[-1] - prices[0]) / prices[0] * 100, 1)
                                  if len(prices) > 1 and prices[0] else None),
        "alltime_min": summaries.to_float(meta.get("min")),
        "alltime_max": summaries.to_float(meta.get("max")),
        "alltime_first_date": summaries.iso_date(meta.get("first_ts")),
        "alltime_last_date": summaries.iso_date(meta.get("last_ts")),
    }
    if not points:
        # gone for longer than the window: still say when and at what price
        last = await _last_known_price(product_id, loc)
        result.update({"last_price": last.get("last_known_price"), "last_price_date": last.get("last_known_date"),
                       "days_since_last_price": last.get("days_since_last_price")})
    dates = [datetime.fromisoformat(p[0]) for p in points if p[0]]
    result["gaps"] = [[a.date().isoformat(), b.date().isoformat()] for a, b in zip(dates, dates[1:])
                      if (b - a).days > GAP_DAYS] or None
    if include_series:
        result["series"] = {"change": _changes, "day": list, "week": _weekly}[granularity](points)
    return result


@_tool
async def get_product_ratings(product_id: int, *, loc: Country = "at", reviews: int = 0,
                              max_stars: Optional[int] = None) -> dict:
    """User ratings of one product: ``average``, ``total`` and the count
    per star, plus a ``reviews_url``. Review texts only come with ``reviews``;
    some are about the shop, not the product.

    Args:
        product_id: The Geizhals product id.
        reviews: Newest reviews to include, long ones shortened, at most 20.
            Default 0; 5 are enough for an impression.
        max_stars: Only reviews of at most this many stars, e.g. 3 to see
            what buyers complain about.
    """
    reviews = min(max(reviews, 0), MAX_REVIEWS)
    # pagesize/sort only page the review texts; the aggregates always cover
    # every rating. Geizhals cannot filter by stars, so that takes a full page.
    payload = {
        "product_id": product_id, "filter_ghonly": 0, "offset": 0,
        "pagesize": api.page_size(100 if reviews and max_stars else reviews),
        "sort": "latest", "params": {"comments": True},
    }
    try:
        data = await api.post("query_product_ratings", payload)
    except api.UpstreamError as exc:
        if exc.status != 404:
            raise
        raise _no_product(product_id) from exc
    per_star = data.get("per_star_rating_count") or {}
    # total_star_ratings is sometimes 0 even when per_star holds the real
    # counts, so fall back to summing them.
    total = data.get("total_star_ratings")
    if not total and per_star:
        total = sum(v for v in per_star.values() if isinstance(v, (int, float)))
    # the endpoint always answers with a geizhals.de url, whatever loc says
    url = data.get("ratings_url")
    if url:
        url = re.sub(r"^https://[^/]+", f"https://{summaries.site_for(loc)}", url)
    return {
        "product_name": summaries.clean_html(data.get("product_name")),
        "average": data.get("aggregate_star_rating"),
        "total": total,
        "per_star": {star: per_star[star] for star in sorted(per_star, reverse=True)},
        "reviews_url": url,
        "reviews": [summaries.review(r) for r in data.get("ratings") or []
                    if r.get("text") and (r.get("star_rating") or 0) <= (max_stars or 5)][:reviews]
                   if reviews else None,
    }


@_tool
async def browse_category(category: str, *, loc: Country = "at",
                          hloc: Optional[list[Country]] = None,
                          lang: Literal["en", "de"] = "en", sort: CategorySort = "t",
                          price_min: Optional[float] = None, price_max: Optional[float] = None,
                          filters: Optional[list[str]] = None,
                          specs: Optional[list[str]] = None,
                          rows: int = 10, offset: int = 0) -> dict:
    """List the products of one category, for when the user names a
    product type ("washing machines") rather than a product. Take the code
    from ``list_categories`` or a hit's ``category_code`` instead of guessing.

    Hits have the fields of ``search_geizhals`` hits except ``avg_price``,
    ``manufacturer`` and ``listed_since``. ``price_range`` spans the matches.

    Args:
        category: Category code, e.g. "gra16_512" for graphics cards.
        sort: "t" (relevance, default), "p" (cheapest first), "-p" (most
            expensive first), "n" (newest listings) or "bew" (best rated).
        price_min / price_max: Optional bounds on the best price.
        filters: Value ids from ``get_category_filters``. Different filters must all
            apply. Values of one filter are alternatives if a product has only
            one of them (brand, resolution); of a list of features (HDR formats,
            panel) it needs all, so ask once per value. Of an "ab" or "bis"
            filter pass only one.
        specs: German spec names (not filter names) to add to each hit, e.g. ["RAM", "Display"],
            instead of a ``compare_products`` call.
        rows: Results per page, at most 50. Default 10.
        offset: Paging offset. Default 0.
    """
    rows = _cap(rows, "rows")
    if price_min is not None and price_max is not None and price_min > price_max:
        raise ToolError(f"price_min ({price_min}) is above price_max ({price_max}); swap them.")
    if min(price_min or 0, price_max or 0) < 0:
        raise ToolError("price_min and price_max must not be negative.")
    _check_offset(offset)
    if filters:
        owner = {v.get("id"): f for f in await api.category_filters(category, loc) for v in f.get("values") or []}
        unknown = [f for f in filters if f not in owner]
        if unknown:
            raise ToolError(f"'{category}' has no filter value {', '.join(unknown)}; take the ids "
                            f"from get_category_filters.")
        ranges = [owner[f]["title"] for f in dict.fromkeys(filters) if str(owner[f].get("type")).startswith("range")]
        doubled = {title for title in ranges if ranges.count(title) > 1}
        if doubled:
            # Geizhals quietly answers these with nothing
            raise ToolError(f"Pass only one value of {', '.join(sorted(doubled))}: it is a limit, not a choice.")
    data = await api.window(functools.partial(
        api.category_products, category, loc=loc, hloc=hloc, lang=lang, sort=sort, price_min=price_min,
        price_max=price_max, filters=filters, specs=bool(specs)), rows=rows, offset=offset, total_key="count")
    products = [p for p in data["products"] if isinstance(p, dict)]
    hits = [summaries.category_hit(p, None, summaries.site_for(loc)) for p in products]
    note = None
    if specs:
        words = [categories.fold(name) for name in specs]
        sheets = [summaries.spec_sheet(p) for p in products]
        for hit, sheet in zip(hits, sheets):
            hit["specs"] = {k: v for k, v in sheet.items() if any(w in categories.fold(k) for w in words)} or None
        names = dict.fromkeys(name for sheet in sheets for name in sheet)
        missing = [name for name, w in zip(specs, words) if not any(w in categories.fold(n) for n in names)]
        if names and missing:
            note = f"No spec called {', '.join(missing)} here; there are: {', '.join(names)}."
    return {
        # named once here rather than on every hit, which all share it
        "category_code": category,
        "category": CATEGORY_PATH[lang].get(category),
        # total is the size of the category, whatever the bounds; count is what
        # matches them and has an offer, which is also as far as offset pages
        "total": data.get("count"),
        "next_offset": _next_offset(offset, rows, data.get("count")),
        "note": note,
        # unlike the search facet, this one is real
        "price_range": data.get("price_range"),
        "results": [summaries.lean(hit) for hit in hits],
    }


@_tool
async def get_category_filters(category: str, query: Optional[str] = None, *,
                               loc: Country = "at") -> dict:
    """Spec filters of a category, for ``browse_category``. Without ``query``
    only their names, as a category can have over a hundred. With one, the
    filters matching every word of it, their ``values`` as ``[id, name,
    product count]``.

    Args:
        category: Category code.
        query: Filter or value name in German, as Geizhals names them:
            "RAM ab" (at least), "Display-Größe bis" (at most), "RTX 5070 Ti".
    """
    filters = await api.category_filters(category, loc)
    if not query:
        return {"category_code": category, "filters": [f.get("title") for f in filters]}
    found = categories.search_filters(filters, query)
    result = {"category_code": category, "matched": len(found), "filters": [
        {"name": f["title"], "values": [[v.get("id"), v.get("name"), v.get("count")]
                                        for v in f["values"][:MAX_FILTER_VALUES]],
         "more_values": max(len(f["values"]) - MAX_FILTER_VALUES, 0) or None}
        for f in found[:MAX_FILTERS]]}
    if not found:
        result["note"] = "Nothing matched. Leave query out for the names of all filters."
    return result


@_tool
async def compare_products(product_ids: list[int], *, loc: Country = "at") -> dict:
    """Compare products side by side. Each one gets a ``specs`` map with
    German labels and values; what all of them share is in ``same_specs``
    instead, and specs that do not apply to a product are left out. A product
    without live offers gets ``last_known_price`` and ``last_known_date``; ids
    that do not exist are listed in ``not_found``.

    Args:
        product_ids: 1 to 10 Geizhals product ids.
    """
    if not 1 <= len(product_ids) <= MAX_COMPARE:
        raise ToolError(f"Pass 1 to {MAX_COMPARE} product ids (got {len(product_ids)}); "
                        f"each one adds its full spec sheet.")
    products = (await api.post("compare_products",
                            {"ids": product_ids, "params": api.params(loc, None)})).get("response") or []

    # The compare endpoint does not return pricing reliably for every id, so
    # backfill the best price / offer count from products_details.
    price_map: dict = {}
    try:
        details = (await api.post("products_details",
                               {"id": product_ids, "params": api.params(loc, None, images=1, availability=1)})
                   ).get("response") or {}
        # products_details keys its response by product id.
        entries = details.values() if isinstance(details, dict) else details
        for d in entries:
            if not isinstance(d, dict):
                continue
            # best_price is a {value, ...} object on some responses, a bare
            # price on others, and absent when the product has no live offers.
            bp = d.get("best_price")
            bp = bp.get("value") if isinstance(bp, dict) else bp
            if bp is None:
                bp = (d.get("pricing") or {}).get("loc_value")
            offer_count = d.get("offer_count")
            price_map[str(d.get("id"))] = {
                "best_price": summaries.to_float(bp),
                "offers": int(offer_count) if str(offer_count or "").isdigit() else None,
            }
    except Exception:
        logger.warning("products_details pricing backfill failed for compare_products", exc_info=True)

    # an unknown id comes back as an empty product rather than not at all
    compared = [summaries.compared(p, price_map, summaries.site_for(loc)) for p in products if p.get("name")]
    not_found = [i for i in dict.fromkeys(product_ids) if i not in {p["id"] for p in compared}]
    if not compared:
        raise ToolError(f"No product with id {', '.join(map(str, not_found))}.")
    # a product with no live offers is exactly the EOL case a used-market
    # comparison cares about -- give it its last known price instead of a null
    unavailable = [p for p in compared if not p["available"] and p.get("id")]
    for product, last in zip(unavailable, await asyncio.gather(
            *(_last_known_price(p["id"], loc) for p in unavailable))):
        product.update(last)
    same = {}
    if len(compared) > 1:
        first, *others = (p["specs"] for p in compared)
        same = {k: v for k, v in first.items() if all(o.get(k) == v for o in others)}
    for p in compared:
        p["specs"] = {k: v for k, v in p["specs"].items() if k not in same}
    return {"products": [summaries.lean(p) for p in compared], "same_specs": same or None,
            "not_found": not_found or None}


@_tool
async def get_deals(
    *,
    sort: Literal["percent", "price", "latest", "popularity", "top"] = "percent",
    loc: Country = "at",
    hloc: Optional[list[Country]] = None,
    lang: Literal["en", "de"] = "en",
    min_discount_percent: Optional[float] = None,
    max_price: Optional[float] = None,
    min_offer_count: Optional[int] = None,
    category: Optional[str] = None,
    limit: int = 10,
    offset: int = 0,
) -> dict:
    """Current price drops, for "what's on sale right now". Each deal has
    ``change_percent`` (negative means cheaper), ``change_amount``,
    ``old_price``, ``best_price`` and the ``alltime_best`` / ``top_deal`` flags.

    Every current drop (about a thousand) is scanned, then filtered and
    sorted here. ``scanned`` is how many that were, ``matched`` how many passed
    the filters and ``top_deal_count`` how many of all drops are top deals.
    While more matches are left, ``next_offset`` says where the next page starts.

    Args:
        sort: "percent" (biggest drop, default), "price" (cheapest),
            "latest", "popularity" or "top" (top deals first).
        min_discount_percent: Keep drops of at least this many percent.
        max_price: Keep deals with a ``best_price`` of at most this.
        min_offer_count: Keep deals offered by at least this many shops. A
            drop at one or two shops is often a pricing error or a single
            shop's stock clearance; 3 or more filters most of that out.
        category: A category code ("gra16_512") or a category name, English
            or German ("Hardware", "Grafikkarten"), with all below it.
        limit: Deals to return, at most 50. Default 10.
        offset: Skip this many matches, to page on. Default 0.
    """
    limit = _cap(limit, "limit")
    _check_offset(offset)
    codes = categories.codes_for(category) if category else set()
    if category and not codes:
        raise ToolError(f"No category is called '{category}'; look it up with list_categories.")
    raw, total = await api.all_deals(api.params(loc, hloc, lang=lang, limit=api.DEALS_PAGE_SIZE,
                                                price_range=1))
    deals = [summaries.deal(d, summaries.site_for(loc)) for d in raw]
    scanned = len(deals)
    top_deal_count = sum(1 for d in deals if d["top_deal"])

    if min_discount_percent is not None:
        floor = -abs(min_discount_percent)
        deals = [d for d in deals if (d.get("change_percent") or 0) <= floor]
    if max_price is not None:
        deals = [d for d in deals if d["best_price"] is not None and d["best_price"] <= max_price]
    if min_offer_count is not None:
        deals = [d for d in deals if (d.get("offer_count") or 0) >= min_offer_count]
    if category:
        deals = [d for d in deals if d.get("category_code") in codes]

    if sort == "percent":
        deals.sort(key=lambda d: d["change_percent"] if d["change_percent"] is not None else 0)
    elif sort == "price":
        deals.sort(key=lambda d: d["best_price"] if d["best_price"] is not None else float("inf"))
    elif sort == "latest":
        deals.sort(key=lambda d: d["changed_at"] or "", reverse=True)
    elif sort == "popularity":
        deals.sort(key=lambda d: d["rank"] or 10 ** 9)
    elif sort == "top":
        deals.sort(key=lambda d: (0 if d["top_deal"] else 1,
                                  d["change_percent"] if d["change_percent"] is not None else 0))

    matched = len(deals)
    deals = deals[offset:offset + limit]
    return {"count": len(deals), "matched": matched, "scanned": scanned,
            "total_available": total if total != scanned else None, "top_deal_count": top_deal_count,
            "next_offset": offset + limit if offset + limit < matched else None,
            "deals": [summaries.deal_out(d) for d in deals]}


@_tool
async def get_model_price_range(
    model: str,
    *,
    category: Optional[str] = None,
    loc: Country = "at",
    hloc: Optional[list[Country]] = None,
    max_variants: int = 300,
) -> dict:
    """What a model costs right now across all its variants (every "RTX
    5070", not one manufacturer's version): ``min``, ``median``, ``max`` and
    the five ``cheapest`` with their ids. This is the new-price reference for
    a used item.

    The numbers come from one category, because accessories and prebuilt
    systems that borrow the model's name would skew them badly. Without a
    ``category`` it is detected and returned as ``category_code`` with a
    ``note``, so check it. ``considered`` is how many hits were looked at and
    ``total_hits`` how many exist.

    Args:
        model: The model as people write it, e.g. "RTX 5070" or "iPhone 15
            Pro". Every word must appear in a variant's name, so leave vendor
            and edition words out.
        category: Category code to scope to; saves a request and the guess.
        max_variants: Hits to consider, most relevant first. Default and
            maximum 300.
    """
    max_variants = max(1, min(int(max_variants), 300))
    wanted = set(matching.title_tokens(model))
    if not wanted:
        raise ToolError(f"Nothing searchable in the model name {model!r}.")

    detected = None
    if category is None:
        category = detected = await matching.detect_category(model, wanted, loc=loc, hloc=hloc)

    # Relevance, not price: sorting by price would show the cheapest hits of a
    # fuzzy query, and for a pricey model those are all the *other* models --
    # an "iPhone 16 Pro" price sort is 60 cheaper iPhones and no 16 Pro at all.
    data = await api.search_products(model, loc=loc, hloc=hloc, lang="en", category=category,
                                  sort="", rows=max_variants)
    hits = [summaries.search_hit(p, summaries.site_for(loc)) for p in (data.get("products") or [])[:max_variants]]
    variants = matching.model_variants(hits, wanted)
    prices = [h["best_price"] for h in variants if h["available"] and h["best_price"] is not None]
    cheapest = sorted((h for h in variants if h["available"]), key=lambda h: h["best_price"])
    result = {
        "model": model,
        "category_code": category,
        "category": CATEGORY_PATH["en"].get(category or ""),
        "min": min(prices) if prices else None,
        "median": matching.median(prices),
        "max": max(prices) if prices else None,
        "variants": len(variants),
        "available": len(prices),
        "considered": len(hits),
        "total_hits": data.get("total"),
        "cheapest": [{"id": h["id"], "name": h["name"], "best_price": h["best_price"],
                      "offer_count": h["offer_count"], "shop": h["shop"], "url": h["url"]} for h in cheapest[:5]],
    }
    notes = []
    if detected:
        notes.append("category_code was detected, not given -- check it fits.")
    elif category is None:
        notes.append("No category could be detected, so these numbers may mix the model with "
                     "accessories and prebuilt systems that borrow its name. Pass 'category'.")
    if not variants and hits:
        notes.append(f"Nothing listed is exactly '{model}' -- every hit was a sibling model, so it "
                     f"is most likely discontinued. search_geizhals gives its all-time range.")
    elif variants and not prices:
        notes.append(f"All {len(variants)} variants are out of stock; get_product on one gives its "
                     f"last known price.")
    elif len(prices) < min(3, len(variants)):
        notes.append(f"Only {len(prices)} of {len(variants)} variants are on sale, so these prices say "
                     f"little about the model.")
    if notes:
        result["note"] = " ".join(notes)
    return result


@_tool
async def match_geizhals(
    title: str,
    *,
    category: Optional[str] = None,
    loc: Country = "at",
    hloc: Optional[list[Country]] = None,
    limit: int = 5,
) -> dict:
    """Find the Geizhals products a second-hand ad (willhaben, eBay and the
    like) could be about, from its title. Condition, packaging and sales words
    are dropped first.

    Candidates are sorted by ``confidence``, a 0-1 token-overlap heuristic:
    0.8 and up is a safe match unless a ``note`` says that the top candidates
    are too close to tell apart, 0.5 to 0.8 needs a look at the name, anything
    lower is a guess. Model-number and variant mismatches ("4070" vs "4070
    Ti") score low.

    Args:
        title: The ad title as written.
        category: Category code to scope to; removes most wrong candidates.
        limit: Candidates to return, at most 50. Default 5.
    """
    limit = _cap(limit, "limit")
    tokens = matching.title_tokens(title)
    if not tokens:
        raise ToolError(f"Nothing searchable left in the title {title!r} once the ad words are dropped.")
    wanted = set(tokens)
    found: dict = {}
    # long ad titles are mostly prose; the leading words carry the product, and
    # when eight of them match nothing convincing, four are less specific
    words = matching.query_words(tokens)
    for query in dict.fromkeys(" ".join(words[:n]) for n in (8, 4)):
        data = await api.search_products(query, loc=loc, hloc=hloc, lang="en", category=category, rows=30)
        for hit in (summaries.search_hit(p, summaries.site_for(loc)) for p in data.get("products") or []):
            score = matching.match_score(wanted, hit["name"] or "", hit["category_code"])
            if not hit["category_code"]:
                score = round(score * matching.UNCATEGORISED_FACTOR, 3)
            if score:
                found[hit["id"]] = {"confidence": score,
                                    **{k: v for k, v in summaries.lean(hit).items() if k in matching.CANDIDATE_FIELDS}}
        if any(c["confidence"] >= 0.5 for c in found.values()):
            break
    # a shop's own listing has an id no other tool takes, so it only stands in
    # when there is nothing else
    candidates = [c for c in found.values() if c["category_code"]] or list(found.values())
    candidates.sort(key=lambda c: (-c["confidence"], c.get("best_price") is None))
    result = {"query": query, "count": len(candidates), "candidates": candidates[:limit]}
    if not candidates:
        result["note"] = ("Nothing matched. Try a shorter title, or scope it with 'category'.")
    elif candidates[0]["confidence"] < 0.5:
        result["note"] = (f"No dependable match -- the best is only {candidates[0]['confidence']}. "
                          f"Treat these as guesses rather than as the product.")
    elif len(candidates) > 1 and candidates[0]["confidence"] - candidates[1]["confidence"] < 0.05:
        result["note"] = ("The top candidates score within 0.05 of each other, so the title does "
                          "not tell them apart and their prices can differ a lot. Confirm the exact "
                          "model from the ad's photos or specs before using one as the reference.")
    return result


@_tool(annotations=LOCAL)
async def list_categories(query: Optional[str] = None, *, lang: Literal["en", "de"] = "en",
                          limit: int = 40) -> dict:
    """Look up category codes by name, for ``browse_category`` and the
    ``category`` filter of ``search_geizhals``. Matches English and German
    names ("graphics cards", "grafikkarten") anywhere in the category path and
    returns ``{count, categories: [{code, path}]}``.

    Args:
        query: Case- and accent-insensitive substring. Omit to list all.
        limit: At most 50. Default 40.
    """
    limit = _cap(limit, "limit")
    rows = categories.search(query, lang)
    return {"count": len(rows), "categories": rows[:limit]}


# Shape check only; Geizhals validates the address itself as well.
EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


@_tool(annotations=WRITES)
async def create_price_alarm(
    product_id: int,
    email: str,
    price_limit: float,
    *,
    loc: Country = "at",
    expiry_days: Literal[7, 14, 21, 28, 61, 183] = 61,
    sizes: Optional[list[str]] = None,
) -> dict:
    """E-mail the user when the best price hits ``price_limit`` (EUR). Only
    after the user agreed. Calling again updates the alarm.

    Args:
        sizes: Clothing only, from get_product.
    """
    email = email.strip()
    if not EMAIL.fullmatch(email):
        raise ToolError(f"{email!r} is not an e-mail address; ask the user for theirs.")
    if price_limit <= 0:
        raise ToolError(f"price_limit must be above 0 (got {price_limit}).")
    # Geizhals accepts alarms on ids that do not exist, so look the product up first.
    product = summaries.product(await _raw_product(product_id, api.params(loc, None, n_offers=1)),
                                summaries.site_for(loc))
    if sizes:
        offered = product.get("sizes") or []
        unknown = [size for size in sizes if size not in offered]
        if unknown:
            raise ToolError(f"Product {product_id} has no size {', '.join(unknown)}; "
                            + (f"it comes in {', '.join(offered)}." if offered
                               else "it is not sold by size, so leave sizes out."))
    try:
        status = await api.set_price_alarm(product_id, email=email, price_limit=price_limit,
                                           loc=loc, expiry_days=expiry_days, sizes=sizes)
    except api.UpstreamError as exc:
        if "already requested" not in str(exc):
            raise
        # an address must confirm its first alarm before Geizhals takes another
        raise ToolError(f"Geizhals is still waiting for {email} to confirm an earlier alarm. "
                        f"Ask the user to click the link in that mail, then try again.") from exc
    best = product["best_price"]
    result = {
        "status": status,
        "name": product["name"],
        "price_limit": price_limit,
        "best_price": best,
        "expires_on": (datetime.now(timezone.utc).date() + timedelta(days=expiry_days)).isoformat(),
    }
    notes = []
    if status == "created":
        notes.append("A new address first gets a confirmation mail; the alarm runs once its link "
                     "is clicked.")
    if best is not None and best <= price_limit and not sizes:
        notes.append("Already at or below the limit; the alarm fires right away.")
    if notes:
        result["note"] = " ".join(notes)
    return result


def main(argv: Optional[list[str]] = None) -> None:
    """Serve over streamable HTTP, or over stdio with ``--stdio``. The
    ``geizhals-mcp`` command and ``python main.py`` both end up here."""
    parser = argparse.ArgumentParser(description="Geizhals MCP server")
    parser.add_argument("--stdio", action="store_true",
                        help="speak MCP over stdin/stdout instead of serving HTTP")
    if parser.parse_args(argv).stdio:
        # stdout carries the protocol; the log already goes to stderr
        mcp.run("stdio")
    else:
        url = f"http://{HOST}:{PORT}{MCP_PATH}"
        logger.info("Starting geizhals-mcp server on %s", url)
        mcp.run("streamable-http", host=HOST, port=PORT, streamable_http_path=MCP_PATH)
