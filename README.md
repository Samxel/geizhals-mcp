<h1 align="center">geizhals-mcp</h1>

<p align="center"><sub>From the same series: <a href="https://github.com/Samxel/kleinanzeigen-mcp">kleinanzeigen-mcp</a> · <a href="https://github.com/Samxel/willhaben-mcp">willhaben-mcp</a> · <a href="https://github.com/Samxel/rabatt-mcp">rabatt-mcp</a></sub></p>

An MCP server that lets an AI search [Geizhals](https://geizhals.at) price
comparison data: products, best prices, price history, ratings and categories.
It wraps the Geizhals mobile app's API (`api.geizhals.net/gh/v9`) and returns the
important fields to the AI.

<p align="center">
  <a href="https://geizhals.at/"><img alt="Products tracked" src="https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fraw.githubusercontent.com%2FSamxel%2Fgeizhals-mcp%2Fcoverage%2Fcoverage.json&query=%24.products&label=products&color=green&suffix=%20tracked&cacheSeconds=3600"></a>
  <a href="https://geizhals.at/"><img alt="Prices compared" src="https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fraw.githubusercontent.com%2FSamxel%2Fgeizhals-mcp%2Fcoverage%2Fcoverage.json&query=%24.prices&label=prices&color=ff7300&suffix=%20compared&cacheSeconds=3600"></a>
  <a href="https://geizhals.at/"><img alt="Merchants" src="https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fraw.githubusercontent.com%2FSamxel%2Fgeizhals-mcp%2Fcoverage%2Fcoverage.json&query=%24.merchants&label=merchants&color=1e6fff&suffix=%20shops&cacheSeconds=3600"></a>
</p>

<p align="center">
  <a href="#highlights">Highlights</a> ·
  <a href="#setup">Setup</a> ·
  <a href="#add-it-to-claude-and-other-mcp-clients">Add to Claude</a> ·
  <a href="#run-it-yourself">Run</a> ·
  <a href="#tools">Tools</a> ·
  <a href="#disclaimer">Disclaimer</a> ·
  <a href="#license">License</a>
</p>

<p align="center"><sub><a href="README.de.md">Diese Anleitung auf Deutsch</a></sub></p>

## Highlights

- **Best price across every shop**  
  Find a product and get its **best price, the cheapest shops with shipping and stock, full price range, star ratings and test-review count**, aggregated over all Geizhals merchants instead of a single listing.

- **Know when to buy**  
  Pull the **full price history** and the **current price drops** (Schnäppchen), filtered by category and by how many shops carry them, and set a **Geizhals e-mail price alarm** right from the chat, so a model can answer "is this cheap right now or should I wait".

- **From keyword to category**  
  Search by free text or browse the **complete Geizhals category tree** (2200+ categories shipped with the server) to drill into exactly the right segment, narrow it with **Geizhals' own spec filters** ("at least 32 GB RAM"), then compare a shortlist side by side.

- **Price a used listing**  
  `match_geizhals` finds the Geizhals product behind a second-hand ad (with a confidence score), and `get_model_price_range` shows what that model costs new across all its variants. Together they answer "is this used offer a good deal?".

## Setup

Pick one of two ways. Neither needs anything running in the background: the
client starts the server when it needs it.

**With [uv](https://docs.astral.sh/uv/), no clone.** One command runs the
current version straight from GitHub:

```bash
uvx --from git+https://github.com/Samxel/geizhals-mcp geizhals-mcp --stdio
```

**From a clone.** Requires Python 3.10+.

```bash
git clone https://github.com/Samxel/geizhals-mcp
cd geizhals-mcp
pip install -r requirements.txt
python main.py --stdio
```

`uv run main.py --stdio` also works without the `pip install`: `main.py`
declares its own dependencies.

## Add it to Claude (and other MCP clients)

### Claude Code

One command, no config file:

```bash
claude mcp add geizhals -- uvx --from git+https://github.com/Samxel/geizhals-mcp geizhals-mcp --stdio
```

From a clone, point it at `main.py` instead:

```bash
claude mcp add geizhals -- python /path/to/geizhals-mcp/main.py --stdio
```

Add `--scope user` to have it in every project instead of only the current one.
`claude mcp list` shows whether the connection came up, `claude mcp remove
geizhals` takes it out again.

### Claude Desktop

Open **Settings > Developer > Edit Config**, add the `geizhals` entry to
`claude_desktop_config.json` and restart Claude Desktop:

```json
{
  "mcpServers": {
    "geizhals": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/Samxel/geizhals-mcp", "geizhals-mcp", "--stdio"]
    }
  }
}
```

From a clone, use `"command": "python"` and `"args":
["C:\\path\\to\\geizhals-mcp\\main.py", "--stdio"]` (the full path to
`main.py`, forward slashes on macOS/Linux).

Custom connectors (**Settings > Connectors**) connect from Anthropic's cloud,
so they cannot reach a server running only on your own machine. To use the
tools in claude.ai and the mobile apps, expose the HTTP server (see [Run it
yourself](#run-it-yourself)) through cloudflared, ngrok or a box with a public
hostname, and add that HTTPS URL under **Settings > Connectors > Add custom
connector**. Anyone who finds the URL can use the server too, though, so put
authentication in front of it.

Every tool but `create_price_alarm` is marked read-only, so clients that
honour that hint won't ask before each call. In Claude Desktop you can also
open **Settings > Connectors > geizhals** and set the tools' dropdown on the
right to **Always allow**.

### Cursor, Codex, VS Code and other JSON-config clients

The same entry as for Claude Desktop, in the client's MCP config:

```json
{
  "mcpServers": {
    "geizhals": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/Samxel/geizhals-mcp", "geizhals-mcp", "--stdio"]
    }
  }
}
```

Clients that connect to a URL instead take `"type": "http"` and `"url":
"http://127.0.0.1:8000/mcp"`, with the server started as below.

## Run it yourself

Without `--stdio`, the server starts over streamable HTTP and prints where it's
listening:

```bash
python main.py
```

```
Starting geizhals-mcp server on http://127.0.0.1:8000/mcp
```

Point your client at that URL, e.g. `claude mcp add --transport http geizhals
http://127.0.0.1:8000/mcp`. Host, port and path live at the top of
`geizhals/server.py`. Installed with pip or uv, the `geizhals-mcp` command and
`python -m geizhals` do the same as `python main.py`.

## Tools

Most tools take three shared parameters: `loc` is the country site, `"at"`
(default) or `"de"`; `hloc` adds another country's shops and defaults to
`[loc]`; `lang` (`"en"` or `"de"`) sets the language of category names. Results
come as compact JSON, and fields without a value are left out. Every product,
hit and deal carries its `url`, and every shop offer a `url` straight to that
shop's offer; the server instructions ask the AI to link whatever it names.

<details>
<summary><code>search_geizhals(query, ...)</code>: search products by keyword, with live prices</summary>

Search products by keyword or EAN, with filters for category and manufacturer, sorting
and paging (`rows` 5 by default, up to 50). Every hit carries its current
`best_price`, `avg_price`, `offer_count`, cheapest `shop`,
`rating_*`, `category_code` and an `available` flag, so a plain
price-or-rating question needs no follow-up call. Hits with no live offers add
`alltime_price_min` / `alltime_price_max` / `alltime_last_date`, so even
discontinued products come with a price, without a call per hit. The facets
list the six largest categories (with their names) and manufacturers, to narrow
the search with.

`sort` takes `""` (relevance), `"p"` (cheapest first) or `"-p"` (most expensive first);
Geizhals has no newest or rating order for a search. A price sort narrows the
result set as well as ordering it: Geizhals cannot price-order a product that
has no price, so unavailable products leave both `results` and `total`. If
nothing that matches has a price, the hits come by relevance with a `note`.

</details>

<details>
<summary><code>get_product(product_id, n_offers=3, offer_sort="price", tests=0)</code>: get one product in full, with its cheapest shops</summary>

Full detail of one product: current best price and offer count, name, category,
rating, image, GTIN, `url`, all-time price range, test-review count and their
average `test_score` out of 100.
`offers` lists the cheapest shops with price, cheapest shipping, total, the
shop's own stock text, its rating and a `url` straight to the shop's offer. A
product with no live offers gets its
`last_known_price` / `last_known_date` filled in. Clothing lists its `sizes`.

`offer_sort="total"` ranks the offers with shipping instead of by price alone,
and `tests` (up to 10) adds that many magazine tests with score, abstract and
link.

</details>

<details>
<summary><code>get_price_history(product_id, days=31)</code>: see how the price moved over time</summary>

Returns a summary of the requested window (`window_min/max/avg/change_percent`)
and, kept separate, of the product's whole history (`alltime_min/max`), plus a
`[iso_date, price]` series that only lists the days the price changed. `granularity="day"` or `"week"` give a point
per day or per week instead, and `include_series=False` leaves the series out.

</details>

<details>
<summary><code>get_product_ratings(product_id, reviews=0)</code>: get a product's user ratings</summary>

Average rating, totals, per-star counts and the reviews link. Review texts are
long, so they are only sent on request: `reviews` (up to 20) adds the newest
ones, shortened, and `max_stars=3` keeps to the critical ones. The instructions
tell the AI to fetch them when you ask about quality or drawbacks, and
otherwise to offer them at the end.

</details>

<details>
<summary><code>browse_category(category, ...)</code>: list the products of one category</summary>

List the products in a category by its code, with price bounds, paging (`rows`
10 by default, up to 50) and sorting: `"t"` (relevance), `"p"` / `"-p"` (price
up or down), `"n"` (newest listings) or `"bew"` (best rated). Hits use the same
field names as `search_geizhals`. The category is named once at the top of the
result rather than in every hit, and the `price_range` returned alongside is
the category's real one (the search facet's is not). `filters` takes value ids
from `get_category_filters`: values of the same filter are alternatives (brand, resolution) unless
a product can have several of them (HDR formats), then it needs all;
different filters must all apply. An unknown id is an error, because Geizhals
itself would silently ignore it. `specs` adds the named specs to every hit,
e.g. `["RAM", "Display"]`.

</details>

<details>
<summary><code>get_category_filters(category, query)</code>: look up a category's spec filters</summary>

Finds the spec filters `browse_category` takes, e.g. "RAM ab 32GB" for
notebooks or "Fassungsvermögen ab" for washing machines. A category can have
over a hundred filters with thousands of values, so without a `query` only
their names come back, and with one only what matches it, each value as
`[id, name, product count]`. The names are German because that is all Geizhals
has ("ab" is at least, "bis" at most).

</details>

<details>
<summary><code>compare_products(product_ids)</code>: compare products side by side, with specs</summary>

Compare up to ten products side by side, specs included. Properties that don't
apply to a product are dropped rather than shown as empty, and the specs are in
German because that is all Geizhals has. Discontinued products carry their
last known price, and ids that don't exist are listed in `not_found`.

</details>

<details>
<summary><code>get_deals(sort="percent", ...)</code>: list current price drops</summary>

Current price drops: products whose best price just fell, with the percent and
amount off. Sort by biggest `percent` drop, `price`, `latest`, `popularity` or
`top` deals, and filter with:
- `min_discount_percent` and `max_price`
- `min_offer_count`: a drop at one or two shops is often a pricing error or one
  shop's clearance; 3 or more filters most of that out
- `category`: a category code (`"gra16_512"`) or a category name, English
  or German (`"Hardware"`, `"Grafikkarten"`), with everything below it

Filters and sorting work over every current drop (about a thousand), and
`limit` (10 by default, up to 50) is how many matches come back. The
`alltime_best` and `top_deal` flags only appear on the deals they apply to.
`next_offset` fetches the next page; the feed is cached for two minutes, so
further pages come back instantly.

</details>

<details>
<summary><code>get_model_price_range(model, ...)</code>: see what a model costs across all its variants</summary>

What a model costs right now across all its variants (`min`, `median`, `max`
and the five cheapest), e.g. every RTX 5070 rather than one manufacturer's
version. Sibling models (`4070 Ti`, `4070 Super`) are kept out. The result
always comes from one category, because a plain search for a graphics card also
turns up cheaper water blocks and cases and pricier complete PCs. If you don't
pass a category, it is detected and returned as `category_code`. Up to 300
search hits are considered.

</details>

<details>
<summary><code>match_geizhals(title, ...)</code>: find which product a second-hand ad is about</summary>

Takes the title of a second-hand ad ("Gigabyte RTX 5070 Windforce OC 12GB NEU
OVP mit Rechnung") and returns the Geizhals products it could be, each with a
0–1 `confidence` and its current price. Marketplace listings without a category (mostly prebuilt PCs that name
the card they contain) score low, so they don't pass for the card itself. When
the top candidates are too close to separate, or nothing scores convincingly,
a `note` says so rather than letting a coin-flip look like an answer.

</details>

<details>
<summary><code>list_categories(query, lang="en")</code>: look up category codes by name</summary>

Browse Geizhals' category tree to find the category codes `browse_category`
takes. Matches English or German names ("graphics cards" and "grafikkarten"
both work) and returns each code with its path in `lang`. The full tree ships
with the server in `geizhals/data/categories.json`.

</details>

<details>
<summary><code>create_price_alarm(product_id, email, price_limit, expiry_days=61)</code>: get an e-mail when a product gets cheaper</summary>

Sets a Geizhals price alarm, no account needed: Geizhals e-mails the address
once the best price drops to `price_limit`. The alarm runs for `expiry_days`:
7, 14, 21, 28, 61 (default) or 183, the only values Geizhals takes. For
clothing, `sizes` limits it to the sizes `get_product` lists. Calling it again
for the same address and product updates the alarm. An address's first alarm
needs a click on Geizhals' confirmation link before it runs, and the alarm is
cancelled from the link in Geizhals' mails. The instructions tell the AI to
offer an alarm when a product is well above its low or a sale is close, long
enough to outlast the sale, and to ask for the address instead of guessing it.

</details>

## Disclaimer

This is an independent, unofficial project and is not affiliated with, endorsed
by, or connected to Geizhals. "Geizhals" and all related trademarks belong to
their respective owners.

It uses an unofficial interface of the Geizhals app, which can change or go
away at any time. You are responsible for how you use it: respect Geizhals'
Terms of Service and applicable law, and don't hammer their servers.

If you're a rights holder and have a concern about this repository, please open
an issue and I'll respond promptly.

## License

[`MIT LICENSE`](LICENSE). Provided "as is", without warranty.

<p align="center"><sub><a href="README.de.md">Diese Anleitung auf Deutsch</a></sub></p>
