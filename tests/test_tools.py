"""The tools end to end through an MCP client, against the fake API."""

import pytest

import geizhals.api
from conftest import ToolFailed
from samples import category_hit, deal, search_hit, search_response

pytestmark = pytest.mark.anyio


async def test_search_summarizes_hits_and_facets(api, call):
    api.on("search_product", search_response(
        [search_hit(1, "ASUS RTX 5070 Prime, 12GB", best=917.55, avg=1000.4, offers=21,
                    rating_stars=4.9, rating_count=34)],
        categories=[{"id": "gra16_512", "name": "PCIe", "count": 82}],
        manufacturers=[{"id": 272, "name": "ASUS", "count": 69}]))
    result = await call("search_geizhals", query="rtx 5070", rows=3)
    hit = result["results"][0]
    assert hit["id"] == 1
    assert hit["best_price"] == 917.55
    assert hit["category_code"] == "gra16_512"
    assert hit["shop"] == "alza.at"
    assert "available" not in hit and "currency" not in hit  # only the exception is told
    assert result["facets"]["categories"] == [{"id": "gra16_512", "name": "Graphics Cards / PCIe", "count": 82}]
    assert api.sent("search_product")[0]["params"]["pagesize"] == 5


async def test_search_gives_unavailable_hits_their_alltime_range(api, call):
    api.on("search_product", search_response([search_hit(
        2, "Apple iPhone 13 Mini 128GB", cat="umtsover",
        bestprices={"min": 324.3, "max": 1078.0, "last": 1768953600})]))
    hit = (await call("search_geizhals", query="iphone 13 mini"))["results"][0]
    assert hit["available"] is False
    assert hit["alltime_price_min"] == 324.3
    assert hit["alltime_last_date"] == "2026-01-21"


async def test_search_survives_a_zero_hit_response(api, call):
    api.on("search_product", search_response([]))
    result = await call("search_geizhals", query="xqzvwjkplmn")
    assert result["total"] == 0
    assert result["results"] == []


async def test_get_deals_filters_and_sorts_locally(api, call):
    api.on("bestprice_development", {"response": {"total": 1129, "deals": [
        deal(1, percent=-10.0, best=90.0, old=100.0),
        deal(2, percent=-50.0, best=15.0, old=30.0, top=True),
        deal(3, percent=-35.0, best=650.0, old=1000.0),
        deal(4, percent=-40.0, best=60.0, old=100.0),
    ]}})
    result = await call("get_deals", min_discount_percent=30, max_price=100, sort="price")
    assert [d["id"] for d in result["deals"]] == [2, 4]
    assert result["scanned"] == 4
    assert result["top_deal_count"] == 1


async def test_get_deals_by_category_and_offer_count(api, call):
    api.on("bestprice_development", {"response": {"total": 3, "deals": [
        deal(1, percent=-76.0, best=150.0, old=640.0, offers=2,
             cat="htoaster", path="Home & Living > Small Kitchen Appliances > Toasters"),
        deal(2, percent=-20.0, best=80.0, old=100.0, offers=12),
        deal(3, percent=-30.0, best=70.0, old=100.0, offers=1),
    ]}})
    assert [d["id"] for d in (await call("get_deals", min_offer_count=3))["deals"]] == [2]
    for category in ("gra16_512", "Hardware", "grafikkarten"):
        assert [d["id"] for d in (await call("get_deals", category=category))["deals"]] == [3, 2], category
    assert [d["id"] for d in (await call("get_deals", category="Toaster"))["deals"]] == [1]
    with pytest.raises(ToolFailed, match="No category is called 'blabla'"):
        await call("get_deals", category="blabla")


async def test_a_deal_category_is_not_every_category_below_a_similar_name(api, call):
    api.on("bestprice_development", {"response": {"deals": [
        deal(1, percent=-20.0, best=80.0, old=100.0, cat="hdssd"),
        deal(2, percent=-20.0, best=80.0, old=100.0, cat="hde7s")]}})
    assert [d["id"] for d in (await call("get_deals", category="ssd"))["deals"]] == [1]


async def test_search_and_browse_page_from_any_offset(api, call):
    def paged(make, key):
        def respond(payload):
            size, offset = payload["params"]["pagesize"], payload["params"]["offset"]
            if offset % size or key == "count" and offset >= 47:
                raise geizhals.api.UpstreamError("Geizhals rejected it (HTTP 400).", 400)
            # a search past its end repeats the last page
            offset = min(offset, 47 // size * size)
            products = [make(i, f"Card {i}", best=10.0) for i in range(offset, min(offset + size, 47))]
            return {"response": {key: 47, "products": products}}
        return respond

    api.on("search_product", paged(search_hit, "total"))
    api.on("categorylist", paged(category_hit, "count"))
    for tool, args in (("search_geizhals", {"query": "card"}), ("browse_category", {"category": "gra16_512"})):
        seen, offset, sizes = [], 0, [7, 20, 3]
        while offset is not None:
            page = await call(tool, **args, offset=offset, rows=sizes[len(seen) % 3])
            seen += [hit["id"] for hit in page["results"]]
            offset = page.get("next_offset")
        assert seen == list(range(47)), tool
    assert (await call("search_geizhals", query="card", offset=60))["results"] == []
    with pytest.raises(ToolFailed, match="past the last product"):
        await call("browse_category", category="gra16_512", offset=60)


async def test_browse_adds_the_asked_specs(api, call):
    hit = {**category_hit(5, "ThinkPad", best=900.0), "description": [
        {"prop": "RAM", "value": "32GB&nbsp;DDR5"}, {"prop": "Display", "value": "14\""}]}
    api.on("categorylist", {"response": {"count": 1, "products": [hit]}})
    [found] = (await call("browse_category", category="nb", specs=["ram"]))["results"]
    assert found["specs"] == {"RAM": "32GB DDR5"}
    assert api.sent("categorylist")[0]["params"]["omit_description"] == 0
    assert "RAM, Display" in (await call("browse_category", category="nb", specs=["Farbe"]))["note"]


async def test_compare_lists_unknown_ids_apart(api, call):
    api.on("compare_products", {"response": [
        {"id": 9, "name": None, "catname": False, "cat": None, "properties": ["RAM"], "propvalues": [""]},
        {"id": 5, "name": "ThinkPad,  32GB", "cat": "nb", "price_raw": 900.0, "offers": 2, "properties": ["RAM"],
         "propvalues": ["32\u200bGB"], "rating": {"rate_val": "4.8333", "count": 6}}]})
    api.on("products_details", {"response": {}})
    result = await call("compare_products", product_ids=[9, 5])
    assert result["not_found"] == [9]
    [product] = result["products"]
    assert (product["name"], product["specs"], product["rating_stars"]) == ("ThinkPad, 32GB", {"RAM": "32GB"}, 4.8)
    assert product["url"] == "https://geizhals.at/a5.html"


async def test_browse_category_normalizes_hits(api, call):
    api.on("categorylist", {"response": {"total": 1322, "count": 640,
                                          "price_range": {"min": 20.0, "max": 599.99},
                                          "products": [category_hit(5, "Bosch WAN28127", best=467.0,
                                                                    rating_stars=4.7, rating_count=65)]}})
    result = await call("browse_category", category="hwaschf", price_max=600)
    hit = result["results"][0]
    assert hit["best_price"] == 467.0
    assert result["category"] == ["Home & Living", "Washing & Drying", "Washing Machines"]
    assert result["category_code"] == "hwaschf"
    assert result["price_range"] == {"min": 20.0, "max": 599.99}
    # what matches the bounds, not the whole category
    assert result["total"] == 640


async def test_list_categories_matches_english_and_german():
    from conftest import call_tool
    english = await call_tool("list_categories", query="washing machines")
    german = await call_tool("list_categories", query="waschmaschine")
    assert "hwaschf" in [c["code"] for c in english["categories"]]
    assert "hwaschf" in [c["code"] for c in german["categories"]]


async def test_match_geizhals_ranks_the_exact_card_first(api, call):
    api.on("search_product", search_response([
        search_hit(10, "GIGABYTE GeForce RTX 5070 Ti Windforce OC 16G, 16GB GDDR7", best=1100.0, offers=9),
        search_hit(11, "GIGABYTE GeForce RTX 5070 Windforce OC SFF 12G, 12GB GDDR7", best=864.9, offers=18),
    ]))
    result = await call("match_geizhals", title="Gigabyte RTX 5070 Windforce OC 12GB NEU OVP mit Rechnung")
    assert result["query"] == "gigabyte rtx 5070 windforce oc 12gb"
    assert result["candidates"][0]["id"] == 11
    assert result["candidates"][0]["confidence"] > 0.9


async def test_get_model_price_range_detects_the_category(api, call):
    hits = [search_hit(20, "MSI GeForce RTX 5070 Ventus 2X OC, 12GB", best=846.05, offers=20),
            search_hit(21, "ASUS GeForce RTX 5070 Dual OC, 12GB", best=861.08, offers=19),
            search_hit(22, "MSI GeForce RTX 5070 Ti Gaming Trio, 16GB", best=1471.26, offers=16),
            search_hit(23, "Captiva Advanced Gaming R81-412, Ryzen 7 9800X3D, 32GB RAM, GeForce RTX 5070",
                       best=2449.0, offers=1, cat="sysdiv")]
    api.on("search_product", lambda payload: search_response(
        [h for h in hits if payload["params"]["filter_category"] in ("", h["category"][-1]["id"]["cat"])]))
    result = await call("get_model_price_range", model="RTX 5070")
    assert result["category_code"] == "gra16_512"
    assert (result["min"], result["max"], result["variants"]) == (846.05, 861.08, 2)


async def test_compare_says_shared_specs_once(api, call):
    def one(id, colour):
        return {"id": id, "name": f"Phone {colour}", "cat": "umtsover", "price_raw": 1.0, "offers": 1,
                "properties": ["RAM", "Farbe"], "propvalues": ["8GB", colour]}
    api.on("compare_products", {"response": [one(1, "rot"), one(2, "blau")]})
    api.on("products_details", {"response": {}})
    result = await call("compare_products", product_ids=[1, 2])
    assert result["same_specs"] == {"RAM": "8GB"} and [p["specs"] for p in result["products"]] == [
        {"Farbe": "rot"}, {"Farbe": "blau"}]


@pytest.mark.parametrize("word, code", [("laptop", "nb"), ("Smartphones", "umtsover"), ("tv", "tvlcd"), ("GPU", "gra16_512"), ("fridge", "hkuehlsch")])
async def test_everyday_words_find_their_category(call, word, code):
    assert (await call("list_categories", query=word))["categories"][0]["code"] == code
