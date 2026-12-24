# Anki Atlas

An **offline** knowledge map and mastery explorer for Anki. See what you know, then study or practice any topic from the map. Works out of the box with any hierarchical `::` tag tree, flat tag set, or subdeck hierarchy—and includes automatic USMLE Step 1 / Step 2 subject mapping and resource tag overlays for AnKing decks.

## Key Features

- **Mastery Grid, 2D Map & 3D Constellation:** Browse everything in a crisp proportional Grid view (click any block to drill down, sort by size/gaps/mastery/weak/due, press `Esc` to step back) or switch to calm 2D/3D topic networks with clickable Shared-Card Bridge counts.
- **Works with Any Deck Structure:** Automatically builds a clean 3-level hierarchy from your nested `::` tags (including multi-root decks), flat tags, or subdecks—no manual configuration required. Cards temporarily inside Filtered/Practice Decks stay mapped to their home deck.
- **Deep Tag, Card Text & Medical Synonym Search (`/`):** Top-level map stays uncluttered at 3 levels, while clicking any leaf topic expands **Specific Tags Inside** (Level 4–5+) and search matches card text, deep tags, and clinical synonyms with full `↑ / ↓ / Enter` keyboard navigation.
- **Due Today, Multi-Select Tag Highlights & Filters:** Filter by **Due Today / Overdue**, **Suspended Gaps**, **Weak / Lapsed**, or **Reviewed (7d / 30d)**, and combine multiple subdecks or resource tags (`Tags`) with exact union counts and one-click **Clear Filters**.
- **Study or Practice Any Topic:** One button starts a temporary deck from the topic you are looking at. **Study** is real reviews: your answers set each card's next due date. **Practice** changes no due dates. The arrow next to it lets you pick all, due, or new cards, only high-yield ones, or a number of cards. Due cards come first, and daily limits don't apply.
- **Borrow Suspended Cards:** Tick **Include suspended** to use a topic's suspended cards. When a Study deck ends, the ones you answered stay active and the rest are suspended again. After Practice, all of them are suspended again.
- **Calm Topic Inspector:** Inspect progress at a glance with **Open Gaps** and **Due** links into the Browser, instant **Suspended Cards by Resource** pills, and expandable **Sample Cards**.
- **Cross-Topic Bridges & Pathway Tracing:** Hover or click any topic on the 2D/3D map to reveal Shared-Card Bridges with card-count pills, browse **Related Topics** in the Inspector, isolate neighborhoods (`F`), or trace shortest pathways between topics.
- **Light / Dark / Auto & 4 Color Palettes (`···`):** Override Light/Dark mode independently of Anki and choose between **Anki** (refined blue New, smooth green Young→Mature, hatched warm yellow Suspended), **Minimal**, **Pastel**, and **Colorblind** (Okabe-Ito).
- **100% Offline & Collection-Safe:** Zero external requests, CDNs, or telemetry. Looking around the map changes nothing, and Atlas never edits your notes or tags. Your cards change only when you start a Study or Practice deck, as described above. There is one Atlas deck at a time; when you finish it, press **End**, or start another topic, its cards go back to their own decks.

## Opening Anki Atlas

- Click **Atlas** in Anki's top toolbar, open **Tools → Anki Atlas**, or press `Ctrl+Shift+M` (`Cmd+Shift+M` on Mac).

## Development & Packaging

```bash
# Run pure-Python unit tests
python3 -m unittest discover -s tests -v

# Run every test, including the real Atlas window and Anki's engine (macOS Anki venv, nothing opens on screen)
~/Library/Application\ Support/AnkiProgramFiles/.venv/bin/python tests/run_all.py

# Package local and AnkiWeb .ankiaddon zips into dist/
python3 build.py
```

`dist/anki-atlas.ankiaddon` is for installing directly from a local file; `dist/anki-atlas-ankiweb.ankiaddon` omits `manifest.json` for AnkiWeb uploads.

## Support & More Add-ons

- **Bug reports:** [GitHub Issues](https://github.com/wheresmydong/anki-atlas/issues)
- **Support development:** [Ko-fi](https://ko-fi.com/wheresmydong)
- **More add-ons:** [Backdrop Video](https://ankiweb.net/shared/info/112379335) · [Loadout](https://ankiweb.net/shared/info/566866599) · [Read Aloud](https://ankiweb.net/shared/info/1227298382) · [GitHub](https://github.com/wheresmydong)

## License

MIT — see [LICENSE](LICENSE).
