"""Listing matching and model pricing against marketplace noise."""

import pytest

from geizhals import matching
from samples import search_hit, search_response

pytestmark = pytest.mark.anyio

PREBUILT = ("MIFCOM-KS Helldivers 2 Edition Ryzen 7 7700 - RTX 5070 CPU: AMD Ryzen 7 7700, 8x 3,8 GHz "
            "GRA: NVIDIA GeForce RTX 5070, 12GB (Gigabyte Windforce OC) RAM: 32GB DDR5-6000, SSD: 1TB")


async def test_marketplace_prebuilts_do_not_pass_as_the_card(api, call):
    api.on("search_product", search_response([
        search_hit(6773734585, PREBUILT, best=2449.0, offers=1, cat=None),
        search_hit(3381918, "GIGABYTE GeForce RTX 5070 Windforce OC SFF 12G, 12GB GDDR7, HDMI, 3x DP",
                   best=864.9, offers=18),
    ]))
    result = await call("match_geizhals", title="Gigabyte RTX 5070 Windforce OC 12GB NEU OVP mit Rechnung")
    # no other tool takes the id of a shop's own listing
    [card] = result["candidates"]
    assert card["id"] == 3381918 and card["confidence"] > 0.9
    api.on("search_product", search_response([search_hit(6773734585, PREBUILT, best=2449.0, offers=1, cat=None)]))
    [prebuilt] = (await call("match_geizhals", title="Gigabyte RTX 5070 Windforce OC 12GB"))["candidates"]
    assert prebuilt["confidence"] < 0.6


async def test_a_model_with_hardly_any_offers_says_so(api, call):
    api.on("search_product", search_response(
        [search_hit(1, "Apple iPhone 13 128GB blau", best=399.0, offers=1, cat="umtsover")]
        + [search_hit(i, "Apple iPhone 13 256GB rot", cat="umtsover") for i in range(2, 9)]))
    result = await call("get_model_price_range", model="iPhone 13", category="umtsover")
    assert "Only 1 of 8 variants" in result["note"]


def test_more_ad_prose_is_dropped():
    tokens = matching.title_tokens(
        "Verkaufe meine PS5 Slim Digital Edition 1TB wie neu inkl 2 Controller, nur Abholung")
    assert tokens == ["ps5", "slim", "digital", "edition", "1tb", "controller"]


@pytest.mark.parametrize("title, expected", [
    ("iPhone 8 64GB Space Grau", ["iphone", "8", "64gb", "space", "grau"]),
    ("Xbox Series X mit 2 Controllern", ["xbox", "series", "x", "controllern"]),
    ("iPhone 15 Pro 256GB, Akku 91%", ["iphone", "15", "pro", "256gb"]),
    ("Galaxy S24 6.8 Zoll Akkukapazität bei 87 %", ["galaxy", "s24", "zoll"]),
    ("iPhone13 128 GB", ["iphone", "13", "128gb"]),
    ("Zotac RTX5070Ti Trinity", ["zotac", "rtx", "5070", "ti", "trinity"]),
])
def test_only_model_numbers_survive_in_a_title(title, expected):
    assert matching.title_tokens(title) == expected


def test_generations_do_not_match_each_other():
    for ad, right, wrong in [
        ("iPhone 8 64GB", "Apple iPhone 8 64GB rot", "Apple iPhone X 64GB grau"),
        ("Apple Watch Series 9 45mm", "Apple Watch Series 9 (GPS) 45mm", "Apple Watch Series 8 (GPS) 45mm"),
        ("MacBook Air M2 256GB", "Apple MacBook Air, M2, 256GB SSD", "Apple MacBook Air, M4, 256GB SSD"),
    ]:
        tokens = set(matching.title_tokens(ad))
        assert matching.match_score(tokens, right) > 0.8, ad
        assert matching.match_score(tokens, wrong) < 0.5, ad


async def test_product_type_and_colour_words_do_not_favour_an_accessory(api, call):
    api.on("search_product", search_response([
        search_hit(1, "TRADEBIT 2x Ersatz OHRPOLSTER für SONY WH-1000XM5 Schwarz Kopfhörer",
                   best=22.99, offers=1, cat=None),
        search_hit(2, "Sony WH-1000XM5 Black (WH1000XM5B.CE7)", best=210.76, offers=10, cat="sphd"),
    ]))
    result = await call("match_geizhals", title="Sony WH-1000XM5 Kopfhörer schwarz neuwertig")
    assert result["candidates"][0]["id"] == 2
    assert result["candidates"][0]["confidence"] > 0.8 and "note" not in result


async def test_a_game_does_not_pass_as_its_console(api, call):
    api.on("search_product", search_response([
        search_hit(1, "Mario Kart World (Switch 2)", best=70.0, offers=9, cat="nsw2g"),
        search_hit(2, "Nintendo Switch 2 - Mario Kart World Bundle schwarz", best=499.0, offers=9, cat="connsw2"),
    ]))
    result = await call("match_geizhals", title="Nintendo Switch 2 mit Mario Kart")
    assert [c["id"] for c in result["candidates"]] == [2, 1]
    assert result["candidates"][1]["confidence"] < 0.8


async def test_an_unconvincing_match_is_searched_again_with_fewer_words(api, call):
    api.on("search_product", lambda payload: search_response(
        [search_hit(1, "Sony PlayStation 5 Slim - 1TB", best=549.0, offers=9, cat="conps5")]
        if payload["query"] == "playstation 5 slim disc" else
        [search_hit(2, "Hama Controller Ladestation", best=20.0, offers=3, cat="conps5")]))
    result = await call("match_geizhals", title="PlayStation 5 Slim Disc Edition mit 2 Controllern")
    assert result["query"] == "playstation 5 slim disc"
    assert result["candidates"][0]["id"] == 1


async def test_model_range_counts_variants_beyond_the_first_hundred(api, call):
    cards = [search_hit(i, f"Brand{i} GeForce RTX 5070 Model{i}, 12GB", best=800.0 + i, offers=3)
             for i in range(150)]
    api.on("search_product", search_response(cards, total=150))
    result = await call("get_model_price_range", model="RTX 5070", category="gra16_512")
    assert result["variants"] == result["considered"] == 150
    assert result["max"] == 949.0
    assert api.sent("search_product")[0]["params"]["pagesize"] == 300
