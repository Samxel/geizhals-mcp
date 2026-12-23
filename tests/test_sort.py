"""Only the sort keys Geizhals honours are offered, per endpoint."""

import pytest

from conftest import ToolFailed
from samples import category_hit, search_hit, search_response

pytestmark = pytest.mark.anyio


async def test_search_offers_relevance_and_both_price_orders(api, call):
    api.on("search_product", search_response([]))
    for key in ("", "p", "-p"):
        await call("search_geizhals", query="rtx", sort=key)
    # a price sort also asks for the plain total, see the test below
    sent = [payload["params"]["sort"] for payload in api.sent("search_product")]
    assert [key for key in sent if key] == ["p", "-p"] and len(sent) == 5
    # search_product ignores these without an error, so they must not be offered
    for key in ("n", "r", "t"):
        with pytest.raises(ToolFailed, match="sort"):
            await call("search_geizhals", query="rtx", sort=key)


async def test_a_price_sort_that_matches_anything_falls_back_to_relevance(api, call):
    api.on("search_product", lambda payload: search_response(
        [search_hit(1, "HP ink", best=2.79, offers=1)], total=995) if payload["params"]["sort"] else search_response(
        [search_hit(2, "GTX 1080 Founders Edition")], total=37))
    result = await call("search_geizhals", query="gtx 1080 founders edition", sort="p")
    assert ([h["id"] for h in result["results"]], result["total"]) == ([2], 37)
    assert "live price" in result["note"]


async def test_browse_offers_newest_and_rating_but_not_r(api, call):
    api.on("categorylist", {"response": {"total": 1, "products": [category_hit(1, "Washer", best=400.0)]}})
    for key in ("t", "p", "-p", "n", "bew"):
        await call("browse_category", category="hwaschf", sort=key)
    assert [payload["params"]["sort"] for payload in api.sent("categorylist")] == ["t", "p", "-p", "n", "bew"]
    # categorylist reads "r" as a price sort
    with pytest.raises(ToolFailed, match="sort"):
        await call("browse_category", category="hwaschf", sort="r")
