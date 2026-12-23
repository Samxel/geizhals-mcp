"""Spec filters: looked up by name, then checked before browsing with them."""

import pytest

from conftest import ToolFailed
from samples import category_hit

pytestmark = pytest.mark.anyio


def spec(title, *values, visible=None):
    kind = "range_from" if title.endswith(" ab") else "enum"
    return {"id": values[0][0].split("_")[0], "title": title, "type": kind, "visible": visible,
            "values": [{"id": id, "name": name, "count": count} for id, name, count in values]}


@pytest.fixture
def notebooks(api):
    api.on("categorylist", {"response": {
        "total": 6884, "count": 1200, "products": [category_hit(5, "ASUS Vivobook", best=899.0)],
        "filters": [
            spec("Hersteller", ("525_Acer", "Acer", 346), ("525_ASUS", "ASUS", 320), visible=1),
            spec("Programmtasten", ("77_Ja", "Ja", 12)),
            spec("RAM", ("11_32", "32GB", 1100)),
            spec("RAM ab", ("12_16", "ab 16GB", 4000), ("12_32", "ab 32GB", 1200), visible=1),
            spec("Codename", *((f"9_{i}", f"Lake {i}", 1) for i in range(40))),
        ]}})
    return api


async def test_without_a_query_only_the_names_are_listed(notebooks, call):
    result = await call("get_category_filters", category="nb")
    assert result["filters"] == ["Hersteller", "Programmtasten", "RAM", "RAM ab", "Codename"]


async def test_a_query_finds_filters_by_title_and_by_value(notebooks, call):
    ram = await call("get_category_filters", category="nb", query="ram")
    assert [f["name"] for f in ram["filters"]] == ["RAM ab", "RAM", "Programmtasten"]
    assert ram["filters"][0]["values"] == [["12_16", "ab 16GB", 4000], ["12_32", "ab 32GB", 1200]]
    exact = await call("get_category_filters", category="nb", query="ram ab 32gb")
    assert exact["filters"] == [{"name": "RAM ab", "values": [["12_32", "ab 32GB", 1200]]}]
    brand = await call("get_category_filters", category="nb", query="asus")
    assert brand["filters"] == [{"name": "Hersteller", "values": [["525_ASUS", "ASUS", 320]]}]
    # one upstream request serves them all
    assert len(notebooks.calls) == 1


async def test_long_value_lists_are_cut_and_misses_say_so(notebooks, call):
    [codename] = (await call("get_category_filters", category="nb", query="codename"))["filters"]
    assert (len(codename["values"]), codename["more_values"]) == (30, 10)
    assert "Nothing matched" in (await call("get_category_filters", category="nb", query="xyz"))["note"]


async def test_browse_sends_known_filters_and_refuses_unknown_ones(notebooks, call):
    result = await call("browse_category", category="nb", filters=["12_32", "525_ASUS"], price_max=1200)
    assert not any("currency" in hit or hit.get("available") for hit in result["results"])
    assert result["total"] == 1200
    assert notebooks.sent("categorylist")[-1]["params"]["xf"] == "12_32~525_ASUS"
    with pytest.raises(ToolFailed, match="no filter value 12_99"):
        await call("browse_category", category="nb", filters=["12_32", "12_99"])
    # two limits of one filter get an empty answer from Geizhals, two brands do not
    with pytest.raises(ToolFailed, match="only one value of RAM ab"):
        await call("browse_category", category="nb", filters=["12_16", "12_32"])
    await call("browse_category", category="nb", filters=["525_Acer", "525_ASUS"])


async def test_browse_without_filters_asks_once(notebooks, call):
    await call("browse_category", category="nb")
    [sent] = notebooks.sent("categorylist")
    assert sent["params"]["xf"] == ""
