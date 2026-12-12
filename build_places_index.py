#!/usr/bin/env python3
"""Build one offline business-search file per US state from Overture Places.

Usage: build_places_index.py OUT_DIR [RELEASE]   (needs `pip install duckdb`)
Writes OUT_DIR/<State name>.db (SQLite, FTS4), named like the state part of CoMaps map ids
("US_New York_East" -> "New York.db"). Overture Places is CDLA-Permissive-2.0.
"""
import pathlib, sqlite3, sys
import duckdb

STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado",
    "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia", "FL": "Florida", "GA": "Georgia",
    "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts",
    "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri", "MT": "Montana",
    "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico",
    "NY": "New York", "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma",
    "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota",
    "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington",
    "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
}

SCHEMA = """
CREATE TABLE places(id INTEGER PRIMARY KEY, name TEXT, category TEXT, address TEXT, lat REAL, lon REAL,
                    phone TEXT, website TEXT);
CREATE VIRTUAL TABLE places_fts USING fts4(content="places", name, category, address);
PRAGMA user_version = 2;
"""
# Bump with the app's PrivatePlaces.SCHEMA when the columns change; older files get re-downloaded.


def extract_us(out_dir, release):
    """Pull US places once into a local parquet file (the slow, network part)."""
    us = out_dir / f"us-places-{release}-v2.parquet"
    if us.exists():
        return us
    c = duckdb.connect()
    c.sql("INSTALL httpfs; LOAD httpfs; SET s3_region='us-west-2';")
    c.sql(f"""
      COPY (
        SELECT names."primary" AS name,
               coalesce(replace(basic_category, '_', ' '), replace(taxonomy."primary", '_', ' ')) AS category,
               concat_ws(', ', addresses[1].freeform, addresses[1].locality) AS address,
               regexp_replace(upper(addresses[1].region), '^US-', '') AS region,
               (bbox.ymin + bbox.ymax) / 2 AS lat, (bbox.xmin + bbox.xmax) / 2 AS lon,
               phones[1] AS phone, websites[1] AS website
        FROM read_parquet('s3://overturemaps-us-west-2/release/{release}/theme=places/type=place/*',
                          hive_partitioning=1)
        WHERE bbox.xmin BETWEEN -180 AND -64 AND bbox.ymin BETWEEN 17 AND 72
          AND addresses[1].country = 'US' AND names."primary" IS NOT NULL
          AND confidence >= 0.5 AND coalesce(operating_status, 'open') = 'open'
      ) TO '{us}' (FORMAT parquet)""")
    return us


def build_state(us, code, name, out_dir):
    rows = duckdb.sql(f"SELECT name, category, address, lat::DOUBLE, lon::DOUBLE, phone, website "
                      f"FROM '{us}' WHERE region = '{code}'").fetchall()
    db = out_dir / f"{name.replace(' ', '_')}.db"  # GitHub release assets turn spaces into dots
    tmp = db.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    con = sqlite3.connect(tmp)
    con.executescript(SCHEMA)
    con.executemany("INSERT INTO places(name, category, address, lat, lon, phone, website) VALUES (?,?,?,?,?,?,?)", rows)
    con.execute("INSERT INTO places_fts(places_fts) VALUES ('rebuild')")
    con.execute("INSERT INTO places_fts(places_fts) VALUES ('optimize')")
    con.commit()
    con.execute("VACUUM")
    con.close()
    tmp.replace(db)
    return len(rows)


def self_test(out_dir):
    us = out_dir / "_selftest.parquet"
    duckdb.sql(f"COPY (SELECT 'Joe''s Diner' AS name, 'restaurant' AS category, '1 Main St, Town' AS address, "
               f"'ZZ' AS region, 40.0 AS lat, -80.0 AS lon, '+1 555 0100' AS phone, 'https://joes.example' AS website) "
               f"TO '{us}' (FORMAT parquet)")
    assert build_state(us, "ZZ", "_selftest", out_dir) == 1
    con = sqlite3.connect(out_dir / "_selftest.db")  # no spaces in the test name
    hit = con.execute("SELECT p.name, p.phone FROM places_fts f JOIN places p ON p.id = f.docid "
                      "WHERE places_fts MATCH 'diner*'").fetchall()
    version = con.execute("PRAGMA user_version").fetchone()[0]
    con.close()
    assert hit == [("Joe's Diner", "+1 555 0100")] and version == 2, (hit, version)
    us.unlink(); (out_dir / "_selftest.db").unlink()


if __name__ == "__main__":
    out = pathlib.Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
    self_test(out)
    us = extract_us(out, sys.argv[2] if len(sys.argv) > 2 else "2026-11-18.0")
    for code, name in STATES.items():
        print(f"{name}: {build_state(us, code, name, out)} places", flush=True)
