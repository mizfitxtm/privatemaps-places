# Private Maps: offline business listings

One SQLite file per US state (plus DC) of business listings, for the Private Maps app's offline search.
The app downloads a state's file when the map enters that state; all searching happens on the device.

- Files: attached to the [latest release](../../releases/latest), named after the state with spaces as underscores (`New_York.db`).
- Format: table `places(id, name, category, address, lat, lon)` with an FTS4 index `places_fts(name, category, address)`.
- Built with `build_places_index.py` (needs `pip install duckdb`).

## Data and licence

Built from [Overture Maps Foundation](https://overturemaps.org) Places data, release 2026-11-18.0,
licensed under [CDLA Permissive 2.0](https://cdla.dev/permissive-2-0/). Some records derive from other sources
listed in each Overture record's `sources`; see Overture's attribution page.
