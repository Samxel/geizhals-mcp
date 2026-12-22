"""Review texts and test reports are long, so they only come when asked for."""

import pytest

from samples import search_hit

pytestmark = pytest.mark.anyio


def rating(stars, text, title="Titel"):
    return {"star_rating": stars, "timestamp": "2026-09-24T23:52:29+02:00", "title": title,
            "text": text, "author": "someone", "user_id": 1}


@pytest.fixture
def rated(api):
    return api.on("query_product_ratings", {
        "product_name": "Sony WH-1000XM5", "aggregate_star_rating": 4.4, "total_star_ratings": 99,
        "per_star_rating_count": {"5": 70}, "ratings_url": "https://geizhals.de/x-a1.html#ratings",
        "ratings": [rating(5, "Top"), rating(3, "Rutscht<br>leicht"), rating(4, ""), rating(1, "Defekt " * 200)]})


async def test_ratings_leave_the_texts_out_by_default(rated, call):
    assert "reviews" not in await call("get_product_ratings", product_id=1)
    assert rated.sent("query_product_ratings")[0]["pagesize"] == 1


async def test_reviews_are_short_and_anonymous(rated, call):
    reviews = (await call("get_product_ratings", product_id=1, reviews=5))["reviews"]
    assert [r["stars"] for r in reviews] == [5, 3, 1]
    assert reviews[1] == {"stars": 3, "date": "2026-09-24", "title": "Titel", "text": "Rutscht / leicht"}
    assert len(reviews[2]["text"]) <= 400 and reviews[2]["text"].endswith("…")


async def test_max_stars_looks_through_a_full_page(rated, call):
    result = await call("get_product_ratings", product_id=1, reviews=1, max_stars=3)
    assert [r["stars"] for r in result["reviews"]] == [3]
    assert rated.sent("query_product_ratings")[0]["pagesize"] == 100


async def test_product_lists_tests_only_on_request(api, call):
    raw = search_hit(1, "Sony WH-1000XM5 Black", best=210.0, offers=3)
    raw["average_test_reviews_metascore"] = 93
    raw["test_reviews"] = [{"title": "heise.de: Der beste Kopfh&ouml;rer&#63;", "ctime": 1679342173,
                            "metascore": 100, "abstract": "Kopf\xadhörer im Test", "url": "https://heise.de/x",
                            "logo_url": {"u": "https://gzhls.at/ls/376.png"}}] * 28
    api.on("query_product", {"response": [raw]})
    plain = await call("get_product", product_id=1)
    assert (plain["test_reviews"], plain["test_score"]) == (28, 93) and "tests" not in plain
    tests = (await call("get_product", product_id=1, tests=50))["tests"]
    assert len(tests) == 10
    assert tests[0] == {"title": "heise.de: Der beste Kopfhörer?", "date": "2023-03-20", "score": 100,
                        "abstract": "Kopfhörer im Test", "url": "https://heise.de/x"}
