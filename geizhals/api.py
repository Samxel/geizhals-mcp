"""Signed requests to the Geizhals app API, and the param sets it accepts."""

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import time
from typing import Literal, Optional

import httpx
from mcp.server.mcpserver.exceptions import ToolError

BASE_URL = "https://api.geizhals.net/gh/v9"
# Price alarms live outside gh/v9 but take the same signed requests.
USERCONTENT_URL = "https://api.geizhals.net/usercontent/v1"

# Host used in the request_fingerprint signing string. Constant across
# /gh/v9, /usercontent/v0, etc. (only the oauth client uses a different host).
API_HOST = "api.geizhals.net"

GH_CLIENT = "Geizhals/3.13.1 (Android 14; sdk_gphone64_x86_64; emu64xa; x86_64; at)"

# --- Request authentication ------------------------------------------------
GH_TOKEN_ID = "mobileapp-2026-android-3.12.7"
GH_AUTH_ROLE = "mobileapp-2026-android-3.12.7"
GH_HMAC_SECRET = "2Uq.p2gD1z5Im,m73u5eSVzeuFZJpcQVtzx.M3OtyW.4LvzO"

MAX_RETRIES = 2
RETRYABLE_STATUS = {500, 502, 503, 504}

client = httpx.AsyncClient(http2=True)

logger = logging.getLogger(__name__)

# Country / market: Geizhals runs one API for several country sites. `loc` is the
# pricing/site, `hloc` the shops to include. Only the Austrian and German sites
# are offered: on the others the endpoints disagree on currency (search answers
# in EUR labelled as PLN/GBP, the price history in PLN/GBP), sk answers every
# call with a 400, and the at/de sites ignore any other shop country in `hloc`.
Country = Literal["at", "de"]

# Sort keys each endpoint actually honours (checked against the live API).
# search_product silently ignores anything but relevance and price, so "n" and
# "r" there would only look like they worked; categorylist rejects unknown keys
# with a 400 and reads "r" as a price sort, its rating sort is "bew".
Sort = Literal["", "p", "-p"]
CategorySort = Literal["t", "p", "-p", "n", "bew"]


# ---------------------------------------------------------------------------
# Auth token
# ---------------------------------------------------------------------------
def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def request_fingerprint(method: str, body_json_str: str = "", query_string: str = "") -> str:
    """Canonical per-request fingerprint the JWT payload carries: a sha256 hex
    digest over a signing string built from the method, host, query and body,
    so the token only validates for this exact request."""
    if method == "POST":
        s = f"POST|{API_HOST}||{body_json_str}"
    else:  # GET
        s = f"{method}|{API_HOST}|{query_string}|"
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def _auth_header(body_bytes: bytes, method: str = "POST", query_string: str = "") -> str:
    """Build the ``Bearer`` JWT the app sends: an HS256 token whose payload
    carries a ``request_fingerprint`` that binds it to this exact request,
    signed with ``GH_HMAC_SECRET``."""
    now = int(time.time())

    body_str = body_bytes.decode("utf-8")
    fp = request_fingerprint(method, body_str, query_string)

    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "token_id": GH_TOKEN_ID,
        "timestamp": now,
        "request_fingerprint": fp,
        "iat": now,
    }

    header_b64 = _b64url(json.dumps(header, separators=(",", ":")).encode())
    payload_b64 = _b64url(json.dumps(payload, separators=(",", ":")).encode())

    signing_input = f"{header_b64}.{payload_b64}"

    signature = hmac.new(
        GH_HMAC_SECRET.encode("utf-8"),
        signing_input.encode("utf-8"),
        hashlib.sha256
    ).digest()

    signature_b64 = _b64url(signature)

    return f"Bearer {signing_input}.{signature_b64}"


# ---------------------------------------------------------------------------
# Requests
# ---------------------------------------------------------------------------
class UpstreamError(ToolError):
    """An upstream Geizhals failure, already phrased for the caller. As a
    ``ToolError`` it reaches the model as an ``is_error`` result carrying this
    text; any other exception would only say "Error executing tool"."""

    def __init__(self, message: str, status: Optional[int] = None):
        super().__init__(message)
        self.status = status


async def post(endpoint: str, payload: dict, *, base: str = BASE_URL) -> dict:
    """POST a signed request to a gh/v9 endpoint (or one under `base`),
    retrying transient failures."""
    body = json.dumps(payload, separators=(",", ":")).encode()
    headers = {
        "authorization": _auth_header(body),
        "auth-role": GH_AUTH_ROLE,
        "user-agent": GH_CLIENT,
        "content-type": "application/json",
        "accept-encoding": "gzip",
    }
    url = f"{base}/{endpoint}"
    for attempt in range(MAX_RETRIES + 1):
        try:
            response = await client.post(url, content=body, headers=headers)
        except httpx.TransportError as exc:
            if attempt == MAX_RETRIES:
                raise UpstreamError(f"Could not reach Geizhals ({type(exc).__name__}).") from exc
        else:
            if response.status_code == 403:
                raise UpstreamError(
                    "Geizhals rejected the request signature (403) -- the app's "
                    "signing credentials in geizhals/api.py are most likely outdated.", 403
                )
            if response.status_code not in RETRYABLE_STATUS or attempt == MAX_RETRIES:
                if response.status_code >= 500:
                    # still failing after the retries: their side, not the arguments
                    raise UpstreamError(
                        f"Geizhals could not answer the '{endpoint}' request (HTTP "
                        f"{response.status_code}); this is on their side, not the arguments.",
                        response.status_code
                    )
                if response.status_code == 429:
                    raise UpstreamError(
                        "Geizhals is rate limiting (HTTP 429); the arguments are fine. Wait some minutes before "
                        "the next call, every further one can prolong it.", 429
                    )
                if response.status_code >= 400:
                    raise UpstreamError(
                        f"Geizhals rejected the '{endpoint}' request (HTTP "
                        f"{response.status_code}); check the arguments you passed."
                        f"{_reason(response)}",
                        response.status_code
                    )
                return response.json()
        delay = 0.5 * (2 ** attempt)
        logger.warning("Request to '%s' failed (attempt %d/%d), retrying in %.1fs",
                        url, attempt + 1, MAX_RETRIES + 1, delay)
        await asyncio.sleep(delay)


def _reason(response: httpx.Response) -> str:
    """The upstream's own explanation of a 4xx, when it gives a specific one.
    usercontent answers e.g. "not a valid email_address"; its generic "wrong or
    missing parameters" and gh/v9's error bodies add nothing, so they are left out."""
    try:
        message = (response.json() or {}).get("message")
    except ValueError:
        return ""
    if not isinstance(message, str) or message == "wrong or missing parameters":
        return ""
    return f" Geizhals says: {message}."


def params(loc: str, hloc: Optional[list[str]], *, lang: str = "en", **extra) -> dict:
    """Common param block (loc = pricing site, hloc = shop countries, lang =
    display language for names/labels)."""
    p = {"loc": loc, "hloc": hloc or [loc], "lang": lang}
    p.update({k: v for k, v in extra.items() if v is not None})
    return p


# Price history is only served for these fixed windows (1/3/6/12 months); any
# other `days` value gives a 400, so requests are snapped to the nearest one.
HISTORY_WINDOWS = (31, 91, 183, 365)

# `pagesize` is validated server-side against this fixed set, so an arbitrary
# row count gives a 400. Requests ask for the next size up and the extra rows
# are trimmed off the response.
PAGE_SIZES = (1, 5, 10, 30, 100, 300, 1000)


def page_size(rows: int) -> int:
    """Smallest allowed `pagesize` that covers `rows`."""
    return next((s for s in PAGE_SIZES if s >= rows), PAGE_SIZES[-1])


# Geizhals serves no search past this hit, whatever it counts.
MAX_HITS = 1000


async def window(fetch, *, rows: int, offset: int, total_key: str) -> dict:
    """The answer of ``fetch(rows=, offset=)`` with exactly the ``rows`` products
    from ``offset`` on. Geizhals only takes offsets that are a multiple of the
    page size, so an odd one is cut out of the one or two pages it lies in."""
    size = page_size(rows)
    start = offset // size * size
    starts = [start] + ([start + size] if offset + rows > start + size else [])

    async def page(at: int) -> dict:
        try:
            return await fetch(rows=size, offset=at)
        except UpstreamError as exc:
            # a listing answers a page past its end with a 400, a search repeats
            # its last page
            if exc.status != 400 or at == 0:
                raise
            return {}

    pages = await asyncio.gather(*(page(at) for at in starts))
    if offset and not pages[0]:
        raise UpstreamError(f"There is nothing at offset {offset}: it is past the last product.")
    products = [p for data in pages for p in (data.get("productlist") or data.get("products") or [])]
    left = max((pages[0].get(total_key) or offset + rows) - offset, 0)
    return {**pages[0], "products": products[offset - start:][:min(rows, left)]}


async def search_products(query: str, *, loc: str, hloc, lang: str, category=None,
                          manufacturer=None, sort: str = "", rows: int = 10,
                          offset: int = 0) -> dict:
    """Raw product search (shared by the search tool and the model/match tools)."""
    payload = {
        "query": query,
        # bestprice_extrema=1 costs nothing extra and is what lets a hit with no
        # live offers still report its all-time range (see summaries.search_hit)
        "params": params(loc, hloc, lang=lang, offset=offset, pagesize=page_size(rows), n_offers=1,
                         bestprice_extrema=1, add_popularity=False,
                         filter_category=category or "", filter_manufacturer=manufacturer or 0,
                         add_ratings=1, show_parent_category=1, category_suggestions=1,
                         sort=sort, category_suggestions_details=1, add_asin=1,
                         allow_other_hloc=1, has_variants=0),
    }
    return (await post("search_product", payload)).get("response") or {}


# ---------------------------------------------------------------------------
# Category listings
# ---------------------------------------------------------------------------
# A category's spec filters hardly change, and an answer with them is ~150 kB
# for notebooks, so they are kept between looking one up and browsing with it.
FILTERS_CACHE_SECONDS = 600
_filters_cache: dict[tuple[str, str], tuple[float, list[dict]]] = {}


async def category_products(category: str, *, loc: str, hloc=None, lang: str = "en", sort: str = "t",
                            price_min=None, price_max=None, filters=None, rows: int = 1,
                            offset: int = 0, specs: bool = False) -> dict:
    """Raw category listing. Geizhals ignores an unknown `filters` id instead of
    rejecting it, so check them against category_filters first."""
    payload = {
        "category": category,
        "params": params(loc, hloc, lang=lang, offset=offset, pagesize=page_size(rows), sort=sort,
                         deals_as_array=1, add_metadata=True, asd=False, price_range=1,
                         bpmin=price_min or 0.0, bpmax=250000.0 if price_max is None else price_max,
                         reverse_order=0, t="alle", v="e", vl=loc, xf="~".join(filters or []), asuch="",
                         hide_deals=0, omit_description=int(not specs), allow_other_hloc=1, new_filters=0),
    }
    try:
        return (await post("categorylist", payload)).get("response") or {}
    except UpstreamError as exc:
        if exc.status != 400 or offset:
            raise
        raise UpstreamError(
            f"{exc} '{category}' is probably not a valid category code -- use "
            f"list_categories to look one up.", exc.status
        ) from exc


async def category_filters(category: str, loc: str) -> list[dict]:
    """The spec filters of a category, from a fresh cache if any."""
    now = time.monotonic()
    for key in [k for k, (at, _) in _filters_cache.items() if now - at >= FILTERS_CACHE_SECONDS]:
        del _filters_cache[key]
    if (category, loc) not in _filters_cache:
        data = await category_products(category, loc=loc)
        _filters_cache[category, loc] = (now, [f for f in data.get("filters") or [] if isinstance(f, dict)])
    return _filters_cache[category, loc][1]


# ---------------------------------------------------------------------------
# Deal feed
# ---------------------------------------------------------------------------
# bestprice_development pages with `pg` (offset and page are ignored) and serves
# at most 300 drops a page. Filtering and sorting happen in get_deals, so every
# page of the current drops is fetched: the biggest drops are as likely to sit
# on the last page as on the first.
DEALS_PAGE_SIZE = 300
# The feed usually holds about a thousand drops, i.e. four pages. A page takes
# ~3s to answer, so those four are asked for at once instead of reading the
# page count off page 1 first; a page past the end just repeats the last one.
DEALS_USUAL_PAGES = 4
DEALS_MAX_PAGES = 10

# Reading the whole feed takes a few seconds, so it is kept briefly: paging on
# with `offset` should not wait for the same thousand drops again.
DEALS_CACHE_SECONDS = 120
_deals_cache: dict[str, tuple[float, list[dict], Optional[int]]] = {}


async def _deal_pages(feed_params: dict, pages) -> list[dict]:
    return [(r.get("response") or {}) for r in await asyncio.gather(
        *(post("bestprice_development", {"params": {**feed_params, "pg": pg}}) for pg in pages))]


async def all_deals(feed_params: dict) -> tuple[list[dict], Optional[int]]:
    """Every current price drop and how many the pages served, from a fresh
    cache if any. Geizhals' own ``total`` is not used: it also counts drops
    each page filters out after paging (``items_on_page`` says how many are
    left, e.g. 246 of 300), which no page serves."""
    key = json.dumps(feed_params, sort_keys=True)
    cached = _deals_cache.get(key)
    if cached and time.monotonic() - cached[0] < DEALS_CACHE_SECONDS:
        return cached[1], cached[2]
    pages = await _deal_pages(feed_params, range(1, DEALS_USUAL_PAGES + 1))
    last = min(int((pages[0].get("pager") or {}).get("last_page") or 1), DEALS_MAX_PAGES)
    if last > DEALS_USUAL_PAGES:
        pages += await _deal_pages(feed_params, range(DEALS_USUAL_PAGES + 1, last + 1))
    deals, seen = [], set()
    for page in pages[:last]:
        for d in page.get("deals") or []:
            if isinstance(d, dict) and d.get("id") not in seen:
                seen.add(d.get("id"))
                deals.append(d)
    served = sum(int(page.get("items_on_page") or len(page.get("deals") or []))
                 for page in pages[:last])
    _deals_cache[key] = (time.monotonic(), deals, served)
    return deals, served


# ---------------------------------------------------------------------------
# Price alarms
# ---------------------------------------------------------------------------
async def set_price_alarm(product_id: int, *, email: str, price_limit: float, loc: str,
                          expiry_days: int, sizes: Optional[list[str]]) -> str:
    """Create, or update in place, the e-mail price alarm of `email` on one
    product. No account is needed; Geizhals keys the alarm by e-mail and
    product. Returns "created" or "updated"."""
    # what the website sends; availability "k" is the only other value accepted
    payload = {
        "loc": loc, "hloc": [loc], "currency": "EUR", "availability": "l",
        "expiry_days": expiry_days, "including_delivery": False,
        "price_limit": price_limit, "marketplaces": 1, "mail_notification": 1,
        "params": {"lang": "de"}, "email_address": email,
    }
    if sizes:
        payload["sizes"] = sizes
    data = await post(f"pricealarm/product/{product_id}", payload, base=USERCONTENT_URL)
    message = str((data.get("response") or {}).get("message") or "")
    return "created" if "created" in message.lower() else "updated"
