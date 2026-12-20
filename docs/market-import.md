# Importing market content in bulk

DMs can load a whole catalogue of items, shops and what they stock, loot tables and extra
currencies from spreadsheets or JSON: **Market → Import**. The upload is always previewed first,
and nothing is saved until you press **Import**.

On that page you can download:

- **Template (CSV zip)**: one CSV per sheet, filled with a few worked examples. Open them in Excel,
  Google Sheets, LibreOffice or Numbers, replace the examples, and upload.
- **Template (JSON)**: the same examples as one JSON file.
- **Export this market**: everything already in the campaign's market, in exactly this format.
  Use it as a backup, to move content to another campaign, or to edit a lot of prices at once in a
  spreadsheet and upload it again with *update*.

## What you can upload

- **CSV files** (comma, semicolon or tab separated; UTF-8 or Windows encoding), one per sheet.
- **An Excel workbook (.xlsx)** with one sheet per kind. Old `.xls`, `.ods` and Numbers files:
  save as `.xlsx` or CSV first. Formulas aren't recalculated: the value Excel last saved is used.
- **A JSON file** (format below).
- **A zip** of any of these. Up to 40 MB per upload and 20,000 rows of each kind; split bigger
  collections into several uploads (items first, then shops and loot that refer to them, or all
  together: the order inside one upload doesn't matter).

## How sheets are recognised

Each file or sheet is recognised by its **name**: `items`, `shops`, `stock`, `loot_tables`, `loot`,
`currencies` (case, spaces and plurals don't matter, so `Magic Items.csv` or a sheet called
`Shop stock` work). A sheet with another name (`Sheet1`) is recognised from its columns. Anything
that can't be placed is listed in the preview as "not read", never silently dropped.

Column headers are matched loosely too: case, spaces and punctuation are ignored, and the common
synonyms in the tables below are accepted, so you can often upload a sheet you already have without
renaming anything. Columns Marches doesn't use (page numbers, source books…) are listed in the
preview and otherwise ignored.

**Blank cells mean "not given"**: a new thing gets the default, and with *update* the current value
is kept.

## Matching, re-running and updating

Everything is matched **by name, ignoring case**: items by name, shops by name, stock by
shop + item, loot tables by name, currencies by key. Choose what happens when a name already
exists:

- **Leave it as it is** (default): existing things aren't touched; only new ones are added. Running
  the same file twice changes nothing the second time.
- **Update it from the file**: the cells you filled in replace the current values; blank cells
  keep them. A loot table listed with lines gets **all** its lines replaced by the file's lines.
  Currencies are never changed by an import.

A row with a problem (an unknown item, a price that can't be read) is shown in the preview as a
**problem** with the file and row number, and left out. The rest still imports, so you can fix the
few bad rows and upload just those again.

## Prices and amounts

Write prices the way you would say them: `25 gp`, `1,500gp`, `5 sp`. Or put a bare number in the
price column and the coin in a `currency` column. With neither, gold (`gp`) is assumed.

- Currencies are matched by their key (`gp`, `sp`) or their name (`Gold`, `Silver`).
- Amounts are whole numbers. A fraction of a standard coin is turned into a smaller coin the
  campaign has: `0.5 gp` becomes `5 sp` and `0.01 gp` becomes `1 cp`, if those currencies exist.
- New campaigns only have **gp** (plus XP and milestone levels). To price things in copper or
  silver, add them on the `currencies` sheet in the same upload (admins only) or in campaign
  settings.

## Yes / no columns

`yes`, `y`, `true`, `1`, `x` or ✓ mean yes; `no`, `n`, `false`, `0` or `-` mean no. In Excel, a
TRUE/FALSE cell works too. "Requires attunement" also counts as yes for attunement.

## The sheets

### items

The catalogue. Players see every item that isn't DM-only.

| Column | Also accepted | Meaning |
|---|---|---|
| `name` (required) | item, title | Up to 120 characters |
| `category` | type, kind, group | Free text, stored lower case. The app suggests gear, weapon, armour, potion, scroll, wondrous, tool, treasure, trade good. Default `gear` |
| `rarity` | | common, uncommon, rare, very rare, legendary, artifact (any case/spacing). "Varies" is left blank |
| `value` | price, cost, worth | Listed value: the default shop price and the basis for what shops pay. `50 gp` or `50` |
| `currency` | unit, coin | Coin for a bare-number value |
| `attunement` | requires attunement | yes/no |
| `consumable` | single use | yes/no: used up when a player uses it |
| `dm_only` | gm only, hidden, secret | yes/no: hidden from players' catalogue (unfound loot). A character holding it still sees it |
| `description` | desc, text, details, notes, effect | Up to 20,000 characters, Markdown allowed |

### shops

| Column | Also accepted | Meaning |
|---|---|---|
| `name` (required) | shop, store, merchant | |
| `keeper` | shopkeeper, owner, npc | |
| `hub` | town, location, city | Name of an existing hub town. Players only see the shop once that hub is discovered. An unknown hub is reported and the shop is imported without one |
| `visible` | shown, public | yes/no. Default yes; no = DMs only, e.g. while stocking it |
| `open` | | yes/no. Closed shops can be browsed, not used. Default yes |
| `buys_items` | buys | yes/no: whether players can sell to it. Default yes |
| `sell_rate` | buy rate, buyback | 0–100: what the shop pays, as a percentage of its price. Default 50 |
| `description` | | |

### stock

What each shop sells. One row per shop + item.

| Column | Also accepted | Meaning |
|---|---|---|
| `shop` (required) | store, merchant | A shop name, from the shops sheet or already in Marches |
| `item` (required) | item name | An item name, from the items sheet or already in the catalogue |
| `price` | cost | This shop's price. Blank = the item's listed value |
| `currency` | | Coin for a bare-number price |
| `stock` | quantity, qty, available | How many it has. Blank = unlimited |

### loot_tables

Optional: only needed to set a table's description or number of picks. Tables named on the `loot`
sheet are created anyway, with 1 pick.

| Column | Also accepted | Meaning |
|---|---|---|
| `name` (required) | table | |
| `rolls` | picks | 0–50 weighted picks per roll. Default 1 |
| `description` | | |

### loot

The lines of the loot tables. One row per line; each line is an item **or** an amount of currency.
A table holds up to 200 lines.

| Column | Also accepted | Meaning |
|---|---|---|
| `table` (required) | table name | |
| `item` | | An item name. You can also write an amount here, like `50 gp` |
| `currency` | coins | Instead of an item: the coin to hand out |
| `qty` | quantity, amount | `3`, a range `1-6`, or dice `2d6` (read as the range 2–12, every value equally likely). Default 1 |
| `min`, `max` | | Instead of `qty` |
| `weight` | chance, odds | How likely the line is to be picked compared with the others. Default 1 |
| `always` | guaranteed | yes = included on every roll, besides the picks |

### currencies

Extra currencies (admins only). Existing ones are never changed.

| Column | Meaning |
|---|---|
| `key` (required) | Short code: lower-case letters, digits, `_`, up to 20. E.g. `sp`, `cp`, `downtime` |
| `name` | E.g. Silver |
| `transferable` | yes/no: can players trade it. Default yes |

## JSON

One object with any of these lists. Stock can sit inside its shop and lines inside their loot table
(or use flat `stock` and `loot` lists with `shop` / `table` fields, exactly like the sheets). Numbers
and `true`/`false` can be real JSON values. A bare string is a name.

```json
{
  "currencies": [{ "key": "sp", "name": "Silver" }],
  "items": [
    { "name": "Potion of Healing", "category": "potion", "rarity": "common", "value": "50 gp",
      "consumable": true, "description": "Regain 2d4 + 2 hit points." },
    { "name": "Torch", "value": 1, "currency": "cp" }
  ],
  "shops": [
    { "name": "The Salted Anchor", "keeper": "Marta Grell", "hub": "Saltmarsh", "sell_rate": 50,
      "stock": [
        { "item": "Torch", "price": "2 cp", "stock": 40 },
        "Potion of Healing"
      ] }
  ],
  "loot_tables": [
    { "name": "Fen bandit pockets", "rolls": 2,
      "lines": [
        { "currency": "gp", "qty": "2d6", "always": true },
        { "item": "Torch", "qty": "1-3", "weight": 4 },
        "Potion of Healing"
      ] }
  ]
}
```

A file that is just a list (`[{...}, {...}]`) is read as items.

## Character Forge (Ember) content

Character Forge homebrew bundles (`"_bundle": {"format": "character-forge-homebrew"}`), its
`data/srd` and `data/additional` files (`items.json`, `magic_items.json`, `weapons.json`) and the
packs in `data/homebrew-mirror` can be uploaded as they are, many at once or zipped:

- `items` become catalogue items, priced from `cost_text` (or `cost_gp`). Categories are mapped:
  Adventuring Gear → gear, Tools → tool, Trade Goods → trade good, Poisons → poison, Armor → armour.
- `magic_items` become items with their rarity (read from text like "uncommon (does not require
  attunement)"), attunement and consumable flags, and a category from `item_type` (Wondrous item →
  wondrous, Weapon (arrow) → weapon, Shield → armour). Character Forge has no prices for magic items,
  so they are priced by rarity as in the 2024 Dungeon Master's Guide: common 100 gp, uncommon 400 gp,
  rare 4,000 gp, very rare 40,000 gp, legendary 200,000 gp, half that for consumables (potions,
  scrolls…); artifacts and items with no clear rarity get no value. Magic items come in **DM-only**,
  hidden from players' catalogue until a character holds one (untick DM only on an item to show it,
  or import a sheet with `dm_only` = no and *update*).
- `weapons` and `armor` become items with their stats as the description, and no value.
- Copper, silver, electrum and platinum are added as currencies when the prices need them (admins only).
- Everything else in a bundle (races, spells, feats…) isn't market content and is ignored.
- Items are matched by name, not by Character Forge `id`. The first of two items with the same name wins.

## Tips for large collections

- Start with the **items**: shop stock and loot lines refer to items by name, so a typo in an item
  name shows up as a problem on those rows. The preview's "Show only the rows with problems" box
  lists them with file and row numbers.
- Keep names unique. If two catalogue items share a name, the oldest one is matched.
- Import into a test campaign first if you like: export from there and import into the real one.
- Recipes for crafting aren't imported yet; they'll be added to this format once downtime and
  crafting are on the main branch.
