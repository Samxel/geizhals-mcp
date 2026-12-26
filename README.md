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
  <a href="#tools">Tools</a> ·
  <a href="#disclaimer">Disclaimer</a> ·
  <a href="#license">License</a>
</p>

<p align="center"><sub><a href="README.de.md">Diese Anleitung auf Deutsch</a></sub></p>

## Highlights

- **Best price across every shop**  
  Find a product and get its **best price, the cheapest shops with shipping and stock, full price range, star ratings and test-review count**, aggregated over all Geizhals merchants instead of a single listing.

- **Know when to buy**  
  Pull the **full price history** and the **current price drops** (Schnäppchen), filtered by category and by how many shops carry them, and set a **Geizhals e-mail price alarm** right from the chat, so the AI can answer "is this cheap right now or should I wait?".

- **From keyword to category**  
  Search by free text or browse the **complete Geizhals category tree** (2200+ categories shipped with the server) to drill into exactly the right segment, narrow it with **Geizhals' own spec filters** ("at least 32 GB RAM"), then compare a shortlist side by side.

- **Price a used listing**  
  `match_geizhals` finds the Geizhals product behind a second-hand ad (with a confidence score), and `get_model_price_range` shows what that model costs new across all its variants. Together they answer "is this used offer a good deal?".

## Setup

### 1. Install uv

[uv](https://docs.astral.sh/uv/getting-started/installation/) downloads and
runs the server, you need nothing else. Open a new terminal after installing it.

Windows:

```powershell
winget install --id=astral-sh.uv -e
```

macOS / Linux:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

### 2. Add the server to your client

The client starts the server by itself when it needs it.

**Claude Code**

```bash
claude mcp add --scope user geizhals -- uvx --from https://github.com/Samxel/geizhals-mcp/archive/main.zip geizhals-mcp --stdio
```

**Claude Desktop**

Open **Settings > Developer > Edit Config**, add this, then quit Claude Desktop
completely and start it again:

```json
{
  "mcpServers": {
    "geizhals": {
      "command": "uvx",
      "args": ["--from", "https://github.com/Samxel/geizhals-mcp/archive/main.zip", "geizhals-mcp", "--stdio"]
    }
  }
}
```

If the file already has `mcpServers`, add only the `geizhals` entry. If `uvx` isn't
found, put its full path in `command` (`which uvx` on macOS, `where.exe uvx` on
Windows).

**Codex**

```bash
codex mcp add geizhals -- uvx --from https://github.com/Samxel/geizhals-mcp/archive/main.zip geizhals-mcp --stdio
```

**Cursor, VS Code and other clients**

Put the JSON from above in the client's MCP config. In VS Code's
`.vscode/mcp.json` the top-level key is `servers` instead of `mcpServers`.

### 3. Try it

Ask "What does an RTX 5070 cost right now?". Every tool except
`create_price_alarm` is read-only, so you can safely set those to always allow.

### Other ways to run it

<details>
<summary>From a clone</summary>

```bash
git clone https://github.com/Samxel/geizhals-mcp
```

In step 2, replace everything from `uvx` on with this:

```bash
uv run /path/to/geizhals-mcp/main.py --stdio
```

In JSON that is `"command": "uv"` and
`"args": ["run", "/path/to/geizhals-mcp/main.py", "--stdio"]`. Use forward slashes
on Windows too.

Without uv you need Python 3.10+: run `pip install -r requirements.txt` in the
cloned folder and use `python` (`python3` on macOS/Linux) instead of `uv run`.

</details>

<details>
<summary>Over HTTP, for claude.ai and the mobile apps</summary>

Without `--stdio`, the server listens on `http://127.0.0.1:8000/mcp`:

```bash
uv run /path/to/geizhals-mcp/main.py
```

Host, port and path are at the top of `geizhals/server.py`.

claude.ai and the mobile apps can't reach your own machine, so they need a
public HTTPS URL, e.g. through cloudflared. The server only accepts requests
addressed to localhost, so the tunnel has to rewrite the Host header:

```bash
cloudflared tunnel --url http://127.0.0.1:8000 --http-host-header 127.0.0.1:8000
```

Add the tunnel's URL with `/mcp` at the end under **Settings > Connectors > Add
custom connector**. Anyone who has the URL can use the server, so put
authentication in front of it.

</details>

## Tools

Several tools take the same parameters: `loc` is the country site, `"at"`
(default) or `"de"`; `hloc` adds another country's shops and defaults to
`[loc]`; `lang` (`"en"` or `"de"`) sets the language of category names. Results
come as compact JSON, and fields without a value are left out. Every product,
hit and deal carries its `url`, and every shop offer a `url` straight to that
shop's offer; the AI is told to link whatever it names.

<details>
<summary><code>search_geizhals(query, ...)</code>: search products by keyword, with live prices</summary>

Search products by keyword or EAN, with filters for category and manufacturer,
sorting and paging (`rows` 5 by default, up to 50). Every hit carries its
current `best_price`, `avg_price`, `offer_count`, cheapest `shop`, `rating_*`,
`category_code` and an `available` flag, so a plain price-or-rating question
needs no follow-up call. Hits with no live offers add `alltime_price_min` /
`alltime_price_max` / `alltime_last_date`, so even discontinued products come
with a price, without a call per hit. The result also names the six largest
categories and manufacturers, to narrow the search with.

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
ones, shortened, and `max_stars=3` keeps to the critical ones. The AI is told
to fetch them when you ask about quality or drawbacks, and otherwise to offer
them at the end.

</details>

<details>
<summary><code>browse_category(category, ...)</code>: list the products of one category</summary>

List the products in a category by its code, with price bounds, paging (`rows`
10 by default, up to 50) and sorting: `"t"` (relevance), `"p"` / `"-p"` (price
up or down), `"n"` (newest listings) or `"bew"` (best rated). Hits use the same
field names as `search_geizhals`. The category is named once at the top of the
result rather than in every hit, and `price_range` covers the whole category.
`filters` takes value ids from `get_category_filters`: values of the same
filter are alternatives (brand, resolution) unless a product can have several
of them (HDR formats), then it needs all; different filters must all apply. An
unknown id is an error, because Geizhals itself would silently ignore it.
`specs` adds the named specs to every hit, e.g. `["RAM", "Display"]`.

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

Compare up to ten products side by side, specs included. What all of them share
is listed once in `same_specs`. Properties that don't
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
a `note` says that the match is uncertain.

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
cancelled from the link in Geizhals' mails. The AI is told to offer an alarm
when a product is well above its low or a sale is close, long enough to outlast
the sale, and to ask for the address instead of guessing it.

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
