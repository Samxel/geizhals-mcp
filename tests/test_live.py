"""Smoke tests against the real API. The signing secret and the param sets are
reverse-engineered, so these are what notices Geizhals changing them; they only
run with GEIZHALS_LIVE=1 (the scheduled CI job sets it)."""

import os

import httpx
import pytest

import geizhals.api

pytestmark = [
    pytest.mark.anyio,
    pytest.mark.skipif(not os.environ.get("GEIZHALS_LIVE"), reason="set GEIZHALS_LIVE=1 to hit the real API"),
]

# A long-listed, widely stocked product, so the id stays valid for years.
PRODUCT_ID = 2872867  # AMD Ryzen 7 7800X3D, tray


@pytest.fixture(autouse=True)
async def fresh_client(monkeypatch):
    """geizhals.api.client binds to the first event loop it runs on, and every test
    gets its own loop."""
    client = httpx.AsyncClient(http2=True)
    monkeypatch.setattr(geizhals.api, "client", client)
    yield
    await client.aclose()


async def test_search_is_signed_and_priced(call):
    result = await call("search_geizhals", query="ryzen 7 7800x3d", rows=5)
    assert result["total"] > 0
    assert any(hit["best_price"] for hit in result["results"])


async def test_product_history_and_ratings(call):
    product = await call("get_product", product_id=PRODUCT_ID, n_offers=5)
    assert product["name"].startswith("AMD Ryzen 7 7800X3D")
    assert product["gtin"]
    offers = product["offers"]
    assert len(offers) == 5 and offers[0]["price"] == product["best_price"]
    assert all(o["shop"] and o["availability"] for o in offers)
    history = await call("get_price_history", product_id=PRODUCT_ID, include_series=False)
    assert history["points"] > 0
    ratings = await call("get_product_ratings", product_id=PRODUCT_ID)
    assert ratings["total"] > 0


async def test_reviews_and_tests_on_request(call):
    ratings = await call("get_product_ratings", product_id=PRODUCT_ID, reviews=3)
    assert 0 < len(ratings["reviews"]) <= 3 and all(r["text"] for r in ratings["reviews"])
    product = await call("get_product", product_id=PRODUCT_ID, tests=2, offer_sort="total")
    assert product["tests"][0]["url"]
    totals = [o["total"] for o in product["offers"] if "total" in o]
    assert totals == sorted(totals)


async def test_spec_filters_narrow_a_category(call):
    # Geizhals ignores a filter it does not know, so a changed id scheme would
    # show up as an unfiltered list
    everything = await call("browse_category", category="gra16_512", rows=1)
    [memory] = [f for f in (await call("get_category_filters", category="gra16_512",
                                       query="speichergröße ab 16gb"))["filters"]
                if f["name"] == "Speichergröße ab"]
    [[value_id, _, count]] = memory["values"]
    filtered = await call("browse_category", category="gra16_512", filters=[value_id], rows=1)
    assert 0 < filtered["total"] < everything["total"]
    assert abs(filtered["total"] - count) <= 5


async def test_browse_compare_and_deals(call):
    browse = await call("browse_category", category="cpuamdam4", rows=5)
    assert browse["results"]
    compared = await call("compare_products", product_ids=[PRODUCT_ID, browse["results"][0]["id"]])
    assert len(compared["products"]) == 2
    deals = await call("get_deals", limit=5)
    assert deals["deals"]
    # the feed pages with pg; all of it is scanned, not just the first 300. It
    # is live, so a deal moving pages mid-fetch is dropped as a duplicate
    assert deals.get("total_available", 0) - 10 <= deals["scanned"]
    assert deals["scanned"] > 300
    more = await call("get_deals", limit=5, offset=deals["next_offset"])
    assert not {d["id"] for d in more["deals"]} & {d["id"] for d in deals["deals"]}


async def test_pages_from_odd_offsets_line_up(call):
    whole = [h["id"] for h in (await call("search_geizhals", query="rtx 4070", rows=30))["results"]]
    part = [h["id"] for h in (await call("search_geizhals", query="rtx 4070", rows=20, offset=7))["results"]]
    # Geizhals shuffles equally relevant hits between two calls, by a place or
    # two; test_tools checks the exact offsets offline
    shifts = [whole.index(hit) - 7 - i for i, hit in enumerate(part[:10]) if hit in whole]
    assert len(shifts) >= 8 and max(map(abs, shifts)) <= 3 and len(set(part)) == 20
    browse = await call("browse_category", category="nb", rows=5, offset=8, specs=["RAM"])
    assert len(browse["results"]) == 5 and all("RAM" in h["specs"] for h in browse["results"])


async def test_sold_out_hits_survive_a_price_sort(call):
    result = await call("search_geizhals", query="gtx 1080 founders edition", sort="p")
    assert "note" in result and "1080" in result["results"][0]["name"]


async def test_german_site_answers_in_euro(call):
    result = await call("search_geizhals", query="ryzen 7 7800x3d", loc="de", rows=5)
    priced = [hit for hit in result["results"] if hit["best_price"]]
    assert priced and not any("currency" in hit for hit in priced)  # named only if not EUR
    deals = await call("get_deals", loc="de", limit=3)
    assert deals["deals"]


async def test_lang_names_categories(call):
    code = (await call("search_geizhals", query="ryzen 7 7800x3d", rows=1))["results"][0]["category_code"]
    english = await call("browse_category", category=code, rows=1)
    german = await call("browse_category", category=code, rows=1, lang="de")
    assert english["category"][1] == "Processors (CPUs)"
    assert german["category"][1] == "Prozessoren (CPUs)"


async def test_sort_keys_take_effect(call):
    dearest = await call("search_geizhals", query="rtx 5070", sort="-p", rows=10)
    prices = [hit["best_price"] for hit in dearest["results"]]
    # Geizhals sorts by its price index, which can lag a live price by a few
    # euros, so neighbours may swap; the dearest still has to come first
    assert prices[0] == max(prices) and prices[-1] < prices[0]
    assert sum(a < b for a, b in zip(prices, prices[1:])) <= 2
    rated = await call("browse_category", category="gra16_512", sort="bew", rows=5)
    assert all(hit.get("rating_stars") for hit in rated["results"])
    newest = await call("browse_category", category="gra16_512", sort="n", rows=5)
    ids = [hit["id"] for hit in newest["results"]]
    assert ids == sorted(ids, reverse=True)


async def test_model_price_range_and_matching(call):
    model = await call("get_model_price_range", model="Ryzen 7 7800X3D")
    assert model["category_code"] == "cpuamdam4"
    assert model["min"]
    match = await call("match_geizhals", title="AMD Ryzen 7 7800X3D tray NEU OVP")
    assert match["candidates"][0]["confidence"] > 0.8


async def test_marketplace_prebuilts_score_below_a_safe_match(call):
    match = await call("match_geizhals", title="Gigabyte RTX 5070 Windforce OC 12GB NEU OVP mit Rechnung",
                       limit=20)
    assert match["candidates"][0]["category_code"] == "gra16_512"
    assert all(c["confidence"] < 0.8 for c in match["candidates"] if not c.get("category_code"))
