<h1 align="center">geizhals-mcp</h1>

<p align="center"><sub>Aus derselben Reihe: <a href="https://github.com/Samxel/kleinanzeigen-mcp">kleinanzeigen-mcp</a> · <a href="https://github.com/Samxel/willhaben-mcp">willhaben-mcp</a> · <a href="https://github.com/Samxel/rabatt-mcp">rabatt-mcp</a></sub></p>

Ein MCP-Server, mit dem eine KI die Preisvergleichsdaten von
[Geizhals](https://geizhals.at) durchsuchen kann: Produkte, Bestpreise,
Preisverlauf, Bewertungen und Kategorien. Er nutzt die API der Geizhals-App
(`api.geizhals.net/gh/v9`) und gibt der KI die wichtigen Felder zurück.

<p align="center">
  <a href="https://geizhals.at/"><img alt="Products tracked" src="https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fraw.githubusercontent.com%2FSamxel%2Fgeizhals-mcp%2Fcoverage%2Fcoverage.json&query=%24.products&label=products&color=green&suffix=%20tracked&cacheSeconds=3600"></a>
  <a href="https://geizhals.at/"><img alt="Prices compared" src="https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fraw.githubusercontent.com%2FSamxel%2Fgeizhals-mcp%2Fcoverage%2Fcoverage.json&query=%24.prices&label=prices&color=ff7300&suffix=%20compared&cacheSeconds=3600"></a>
  <a href="https://geizhals.at/"><img alt="Merchants" src="https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fraw.githubusercontent.com%2FSamxel%2Fgeizhals-mcp%2Fcoverage%2Fcoverage.json&query=%24.merchants&label=merchants&color=1e6fff&suffix=%20shops&cacheSeconds=3600"></a>
</p>

<p align="center">
  <a href="#highlights">Highlights</a> ·
  <a href="#einrichtung">Einrichtung</a> ·
  <a href="#in-claude-einbinden-und-andere-mcp-clients">In Claude einbinden</a> ·
  <a href="#selbst-starten">Starten</a> ·
  <a href="#tools">Tools</a> ·
  <a href="#haftungsausschluss">Haftungsausschluss</a> ·
  <a href="#lizenz">Lizenz</a>
</p>

<p align="center"><sub><a href="README.md">Read this in English</a></sub></p>

## Highlights

- **Bestpreis über alle Shops**  
  Ein Produkt finden und dazu **Bestpreis, die günstigsten Shops mit Versand und Lagerstand, die ganze Preisspanne, Sternebewertungen und die Zahl der Testberichte** bekommen, zusammengefasst über alle Geizhals-Händler statt nur eines Angebots.

- **Wissen, wann sich der Kauf lohnt**  
  Den **kompletten Preisverlauf** und die **aktuellen Preissenkungen** (Schnäppchen) abrufen, gefiltert nach Kategorie und danach, wie viele Shops sie führen, und direkt aus dem Chat einen **Geizhals-Preisalarm per E-Mail** setzen. So beantwortet ein Modell „ist das gerade günstig oder soll ich warten“.

- **Vom Suchbegriff zur Kategorie**  
  Per Freitext suchen oder den **kompletten Geizhals-Kategoriebaum** (über 2200 Kategorien, direkt im Server enthalten) durchgehen, um genau das richtige Segment zu treffen, es mit den **Eigenschaftsfiltern von Geizhals** eingrenzen („mindestens 32 GB RAM“) und dann eine Auswahl nebeneinander vergleichen.

- **Gebrauchtangebote einschätzen**  
  `match_geizhals` findet das Geizhals-Produkt hinter einer Gebrauchtanzeige (mit einem Wert dafür, wie sicher der Treffer ist), und `get_model_price_range` zeigt, was dieses Modell neu über alle Varianten kostet. Zusammen beantworten sie „ist dieses Gebrauchtangebot ein guter Deal?“.

## Einrichtung

Zwei Wege, einer reicht. Bei keinem muss etwas im Hintergrund laufen: Der
Client startet den Server, wenn er ihn braucht.

**Mit [uv](https://docs.astral.sh/uv/), ohne Klonen.** Ein Befehl startet die
aktuelle Version direkt von GitHub:

```bash
uvx --from git+https://github.com/Samxel/geizhals-mcp geizhals-mcp --stdio
```

**Aus einem Klon.** Braucht Python 3.10+.

```bash
git clone https://github.com/Samxel/geizhals-mcp
cd geizhals-mcp
pip install -r requirements.txt
python main.py --stdio
```

`uv run main.py --stdio` geht auch ohne `pip install`: `main.py` bringt die
Liste seiner Abhängigkeiten selbst mit.

## In Claude einbinden (und andere MCP-Clients)

### Claude Code

Ein Befehl, keine Konfigurationsdatei:

```bash
claude mcp add geizhals -- uvx --from git+https://github.com/Samxel/geizhals-mcp geizhals-mcp --stdio
```

Aus einem Klon zeigst du stattdessen auf `main.py`:

```bash
claude mcp add geizhals -- python /pfad/zu/geizhals-mcp/main.py --stdio
```

Mit `--scope user` steht der Server in jedem Projekt zur Verfügung, nicht nur
im aktuellen. `claude mcp list` zeigt, ob die Verbindung steht, `claude mcp
remove geizhals` entfernt ihn wieder.

### Claude Desktop

Öffne **Settings > Developer > Edit Config**, trag `geizhals` in
`claude_desktop_config.json` ein und starte Claude Desktop neu:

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

Aus einem Klon nimmst du `"command": "python"` und `"args":
["C:\\pfad\\zu\\geizhals-mcp\\main.py", "--stdio"]` (der volle Pfad zu
`main.py`, unter macOS/Linux mit normalen Schrägstrichen).

Eigene Connectors (**Settings > Connectors**) verbinden sich aus der Cloud von
Anthropic und erreichen deshalb keinen Server, der nur auf deinem Rechner
läuft. Willst du die Tools auch in claude.ai und den Mobil-Apps nutzen, machst
du den HTTP-Server (siehe [Selbst starten](#selbst-starten)) über cloudflared,
ngrok oder einen Rechner mit öffentlichem Hostnamen erreichbar und trägst die
HTTPS-URL unter **Settings > Connectors > Add custom connector** ein. Dann kann
aber jeder, der die URL kennt, den Server nutzen, also stell eine
Authentifizierung davor.

Alle Tools außer `create_price_alarm` sind als rein lesend markiert. Clients,
die das beachten, fragen deshalb nicht vor jedem Aufruf nach. In Claude Desktop
kannst du außerdem unter **Settings > Connectors > geizhals** das Dropdown
rechts bei den Tools auf **Always allow** stellen.

### Cursor, Codex, VS Code und andere Clients mit JSON-Konfiguration

Derselbe Eintrag wie bei Claude Desktop, in der MCP-Konfiguration des Clients:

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

Clients, die sich stattdessen mit einer URL verbinden, bekommen `"type":
"http"` und `"url": "http://127.0.0.1:8000/mcp"`, mit dem Server wie unten
gestartet.

## Selbst starten

Ohne `--stdio` startet der Server über Streamable HTTP und zeigt an, wo er
lauscht:

```bash
python main.py
```

```
Starting geizhals-mcp server on http://127.0.0.1:8000/mcp
```

Diese URL trägst du im Client ein, zum Beispiel mit `claude mcp add
--transport http geizhals http://127.0.0.1:8000/mcp`. Host, Port und Pfad
stehen oben in `geizhals/server.py`. Mit pip oder uv installiert, machen der
Befehl `geizhals-mcp` und `python -m geizhals` dasselbe wie `python main.py`.

## Tools

Die meisten Tools haben drei gemeinsame Parameter: `loc` ist die Länderseite,
`"at"` (Standard) oder `"de"`; `hloc` nennt weitere Shop-Länder, die einbezogen
werden, und ist standardmäßig `[loc]`; `lang` (`"en"` oder `"de"`) bestimmt die
Sprache der Kategorienamen. Ergebnisse kommen als kompaktes JSON, Felder ohne
Wert fallen weg. Jedes Produkt, jeder Treffer und jeder Deal hat seine `url`,
jedes Shop-Angebot eine `url` direkt zum Angebot des Shops; die
Server-Anweisungen bitten die KI, alles zu verlinken, was sie nennt.

<details>
<summary><code>search_geizhals(query, ...)</code>: Produkte per Suchbegriff finden, mit aktuellen Preisen</summary>

Produkte per Suchbegriff oder EAN finden, mit Filtern für Kategorie und Hersteller,
Sortierung und Blättern (`rows` standardmäßig 5, höchstens 50). Jeder Treffer
bringt seinen aktuellen `best_price`, `avg_price`, `offer_count`,
den günstigsten `shop`, `rating_*`, `category_code` und ein `available`-Flag
mit. Eine einfache Frage nach Preis oder Bewertung braucht also keinen
weiteren Aufruf. Treffer ohne aktuelle Angebote bekommen `alltime_price_min` /
`alltime_price_max` / `alltime_last_date` dazu, damit auch ausgelaufene
Produkte einen Preis haben, ohne einen Aufruf pro Treffer. Die Facetten nennen
die sechs größten Kategorien (mit Namen) und Hersteller, um die Suche damit
einzugrenzen.

`sort` nimmt `""` (Relevanz), `"p"` (günstigste zuerst) oder `"-p"` (teuerste
zuerst); eine Sortierung nach Neuheit oder Bewertung gibt es bei Geizhals für
die Suche nicht. Eine Preissortierung grenzt die Ergebnisse zugleich ein:
Geizhals kann Produkte ohne Preis nicht nach Preis ordnen, also fallen nicht
verfügbare Produkte aus `results` und aus `total` heraus. Hat kein Treffer
einen Preis, kommen sie nach Relevanz, mit einem Hinweis in `note`.

</details>

<details>
<summary><code>get_product(product_id, n_offers=3, offer_sort="price", tests=0)</code>: ein Produkt mit allen Details und den günstigsten Shops</summary>

Alle Details zu einem Produkt: aktueller Bestpreis und Zahl der Angebote, Name,
Kategorie, Bewertung, Bild, GTIN, `url`, bisherige Preisspanne und
Zahl der Testberichte samt Durchschnittsnote `test_score` (0 bis 100).
`offers` listet die günstigsten Shops mit
Preis, günstigstem Versand, Gesamtpreis, dem Lagertext des Shops, seiner
Bewertung und einer `url` direkt zum Angebot des Shops. Bei einem Produkt ohne aktuelle Angebote werden `last_known_price` /
`last_known_date` ergänzt. Bei Kleidung stehen die `sizes` dabei.

`offer_sort="total"` reiht die Angebote inklusive Versand statt nur nach Preis,
und `tests` (höchstens 10) liefert so viele Testberichte mit Note,
Kurzbeschreibung und Link mit.

</details>

<details>
<summary><code>get_price_history(product_id, days=31)</code>: sehen, wie sich der Preis entwickelt hat</summary>

Gibt eine Zusammenfassung des gewählten Zeitraums
(`window_min/max/avg/change_percent`) und, getrennt davon, der ganzen
Produktgeschichte (`alltime_min/max`) zurück, dazu eine Reihe aus
`[iso_date, price]`, die nur die Tage mit Preisänderung enthält.
`granularity="day"` oder `"week"` liefern stattdessen einen Punkt pro Tag oder
pro Woche, und `include_series=False` lässt die Reihe weg.

</details>

<details>
<summary><code>get_product_ratings(product_id, reviews=0)</code>: die Nutzerbewertungen eines Produkts</summary>

Durchschnittsbewertung, Gesamtzahl, Anzahl pro Stern und der Link zu den
Bewertungen. Bewertungstexte sind lang und kommen deshalb nur auf Anfrage:
`reviews` (höchstens 20) liefert die neuesten gekürzt mit, `max_stars=3` nur
die kritischen. Die Anweisungen sagen der KI, sie abzurufen, wenn du nach
Qualität oder Schwächen fragst, und sie sonst am Ende anzubieten.

</details>

<details>
<summary><code>browse_category(category, ...)</code>: die Produkte einer Kategorie auflisten</summary>

Listet die Produkte einer Kategorie anhand ihres Codes, mit Preisgrenzen,
Blättern (`rows` standardmäßig 10, höchstens 50) und Sortierung: `"t"`
(Relevanz), `"p"` / `"-p"` (Preis auf- oder absteigend), `"n"` (neueste
Einträge) oder `"bew"` (beste Bewertung). Die Treffer haben dieselben Felder
wie bei `search_geizhals`. Die Kategorie wird einmal oben im Ergebnis genannt
statt in jedem Treffer, und die mitgelieferte `price_range` ist die echte der
Kategorie (die der Suchfacette ist es nicht). `filters` nimmt Wert-IDs aus
`get_category_filters`: Werte desselben Filters sind Alternativen (Marke, Auflösung), außer ein
Produkt kann mehrere haben (HDR-Formate), dann braucht es alle;
verschiedene Filter müssen alle zutreffen. Eine unbekannte ID ist ein Fehler,
weil Geizhals selbst sie stillschweigend ignorieren würde. `specs` ergänzt
jeden Treffer um die genannten Eigenschaften, z. B. `["RAM", "Display"]`.

</details>

<details>
<summary><code>get_category_filters(category, query)</code>: die Eigenschaftsfilter einer Kategorie nachschlagen</summary>

Findet die Eigenschaftsfilter für `browse_category`, etwa „RAM ab 32GB“ bei
Notebooks oder „Fassungsvermögen ab“ bei Waschmaschinen. Eine Kategorie kann
über hundert Filter mit Tausenden Werten haben. Ohne `query` kommen deshalb nur
ihre Namen zurück, mit `query` nur, was dazu passt, jeder Wert als
`[id, name, Produktanzahl]`. Die Namen sind auf Deutsch, weil Geizhals sie nur
so liefert.

</details>

<details>
<summary><code>compare_products(product_ids)</code>: Produkte nebeneinander vergleichen, mit Datenblatt</summary>

Bis zu zehn Produkte nebeneinander vergleichen, inklusive Datenblatt.
Eigenschaften, die auf ein Produkt nicht zutreffen, fallen weg, statt leer
dazustehen. Das Datenblatt ist auf Deutsch, weil Geizhals es nur so liefert.
Ausgelaufene Produkte bringen ihren letzten bekannten Preis mit, IDs, die es
nicht gibt, stehen in `not_found`.

</details>

<details>
<summary><code>get_deals(sort="percent", ...)</code>: aktuelle Preissenkungen auflisten</summary>

Aktuelle Preissenkungen: Produkte, deren Bestpreis gerade gefallen ist, mit
Prozent und Betrag der Senkung. Sortierbar nach `percent` (größte Senkung),
`price`, `latest`, `popularity` oder `top` (Top-Deals zuerst), filterbar mit:
- `min_discount_percent` und `max_price`
- `min_offer_count`: Eine Senkung bei nur einem oder zwei Shops ist oft ein
  Preisfehler oder ein Abverkauf eines einzelnen Shops; ab 3 fällt das meiste
  davon heraus
- `category`: ein Kategoriecode (`"gra16_512"`) oder ein Kategoriename
  auf Englisch oder Deutsch (`"Hardware"`, `"Grafikkarten"`), samt allem darunter

Filter und Sortierung laufen über alle aktuellen Senkungen (rund tausend),
und `limit` (standardmäßig 10, höchstens 50) bestimmt, wie viele Treffer
zurückkommen. Die Flags `alltime_best` und `top_deal` stehen nur bei den Deals,
auf die sie zutreffen. `next_offset` holt die nächste Seite; der Feed wird zwei
Minuten zwischengespeichert, weitere Seiten kommen also sofort.

</details>

<details>
<summary><code>get_model_price_range(model, ...)</code>: was ein Modell über alle Varianten kostet</summary>

Was ein Modell gerade über alle seine Varianten kostet (`min`, `median`, `max`
und die fünf günstigsten), etwa jede RTX 5070 statt nur die Version eines
Herstellers. Geschwistermodelle (`4070 Ti`, `4070 Super`) bleiben draußen. Das
Ergebnis kommt immer aus einer Kategorie, weil eine einfache Suche nach einer
Grafikkarte auch billigere Wasserkühler und Gehäuse und teurere Komplett-PCs
findet. Gibst du keine Kategorie an, wird sie erkannt und als `category_code`
zurückgegeben. Bis zu 300 Suchtreffer fließen ein.

</details>

<details>
<summary><code>match_geizhals(title, ...)</code>: herausfinden, um welches Produkt es in einer Gebrauchtanzeige geht</summary>

Nimmt den Titel einer Gebrauchtanzeige („Gigabyte RTX 5070 Windforce OC 12GB
NEU OVP mit Rechnung“) und gibt die Geizhals-Produkte zurück, die gemeint sein
könnten, jeweils mit einer `confidence` zwischen 0 und 1 und dem aktuellen
Preis. Marktplatz-Einträge ohne Kategorie (meist Komplett-PCs, die die
verbaute Karte nennen) bekommen einen niedrigen Wert, damit sie nicht als die
Karte selbst durchgehen. Liegen die besten Kandidaten zu nah beieinander oder
überzeugt keiner, sagt eine `note` das, statt einen Münzwurf wie eine Antwort
aussehen zu lassen.

</details>

<details>
<summary><code>list_categories(query, lang="en")</code>: Kategoriecodes nach Namen nachschlagen</summary>

Durchsucht den Geizhals-Kategoriebaum nach den Codes, die `browse_category`
braucht. Findet englische und deutsche Namen („graphics cards“ und
„grafikkarten“ gehen beide) und gibt jeden Code mit seinem Pfad in `lang`
zurück. Der ganze Baum liegt dem Server in `geizhals/data/categories.json` bei.

</details>

<details>
<summary><code>create_price_alarm(product_id, email, price_limit, expiry_days=61)</code>: eine E-Mail bekommen, wenn ein Produkt billiger wird</summary>

Setzt einen Geizhals-Preisalarm, ganz ohne Konto: Geizhals schickt eine
E-Mail, sobald der Bestpreis auf `price_limit` fällt. Der Alarm läuft
`expiry_days` lang: 7, 14, 21, 28, 61 (Standard) oder 183 Tage, andere Werte
nimmt Geizhals nicht an. Bei Kleidung beschränkt `sizes` ihn auf die Größen,
die `get_product` listet. Ein erneuter Aufruf für dieselbe Adresse und
dasselbe Produkt aktualisiert den Alarm. Der erste Alarm einer Adresse läuft
erst, nachdem der Bestätigungslink von Geizhals angeklickt wurde, abbestellt
wird er über den Link in den Mails von Geizhals. Die Anweisungen sagen der KI,
einen Alarm anzubieten, wenn ein Produkt deutlich über seinem Tiefstpreis
liegt oder ein Sale bevorsteht, mit einer Laufzeit, die den Sale überdauert,
und nach der Adresse zu fragen, statt sie zu raten.

</details>

## Haftungsausschluss

Das ist ein unabhängiges, inoffizielles Projekt ohne Verbindung zu Geizhals;
Geizhals unterstützt oder empfiehlt es nicht. „Geizhals“ und alle zugehörigen
Marken gehören ihren jeweiligen Inhabern.

Es nutzt eine inoffizielle Schnittstelle der Geizhals-App, die sich jederzeit
ändern oder wegfallen kann. Du bist dafür verantwortlich, wie du es nutzt:
Halte dich an die Nutzungsbedingungen von Geizhals sowie an geltendes Recht
und überlaste die Server nicht.

Falls du Rechteinhaber bist und Bedenken zu diesem Repository hast, eröffne
bitte ein Issue, ich melde mich umgehend.

## Lizenz

[`MIT LICENSE`](LICENSE). Ohne Gewähr.

<p align="center"><sub><a href="README.md">Read this in English</a></sub></p>
