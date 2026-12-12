# Private Maps: offline business listings and house numbers

Two SQLite files per US state (plus DC), for the Private Maps app's offline search.
The app downloads a state's files when the map enters that state; all searching happens on the device.

- Files: attached to the [latest release](../../releases/latest), named after the state with spaces as underscores.
  - `New_York.db`: businesses. Table `places(id, name, category, address, lat, lon, phone, website)` with an FTS4
    index `places_fts(name, category, address)`. `PRAGMA user_version` is 2.
  - `New_York_addresses.db`: house numbers. `streets(id, street, city, postcode)` with FTS4 `streets_fts(street, city)`,
    and `addr(street_id, number, lat, lon)` (one point per house number, lat/lon as degrees × 10⁶). `user_version` 1.
- Built with `build_places_index.py` and `build_addresses_index.py` (need `pip install duckdb`).
- Refreshed monthly by the `Refresh data` workflow when Overture publishes a new release.

## Data and licence

Built from [Overture Maps Foundation](https://overturemaps.org) data.
Places are licensed under [CDLA Permissive 2.0](https://cdla.dev/permissive-2-0/).
Addresses come from many open sources with their own licences, listed in each Overture record's `sources`;
see [Overture's attribution page](https://docs.overturemaps.org/attribution/).
