#!/usr/bin/env python3
"""Build one offline house-number file per US state from Overture Addresses.

Usage: build_addresses_index.py OUT_DIR [RELEASE]   (needs `pip install duckdb`)
Writes OUT_DIR/<State_name>_addresses.db: streets (FTS4 on street + city) and one point per house number
(units merged). Overture Addresses is CDLA-Permissive-2.0 / ODbL depending on source; see the release README.
"""
import pathlib, sqlite3, sys
import duckdb

from build_places_index import STATES

SCHEMA = """
CREATE TABLE streets(id INTEGER PRIMARY KEY, street TEXT, city TEXT, postcode TEXT);
CREATE VIRTUAL TABLE streets_fts USING fts4(content="streets", street, city);
CREATE TABLE addr(street_id INTEGER, number TEXT, lat INTEGER, lon INTEGER, PRIMARY KEY(street_id, number))
  WITHOUT ROWID;
PRAGMA user_version = 1;
"""
# lat/lon are stored as degrees * 1e6 integers to keep the files small.


def extract_us(out_dir, release):
    """Pull US addresses once into a local parquet file (the slow, network part)."""
    us = out_dir / f"us-addresses-{release}.parquet"
    if us.exists():
        return us
    c = duckdb.connect()
    c.sql("INSTALL httpfs; LOAD httpfs; SET s3_region='us-west-2';")
    c.sql(f"""
      COPY (
        SELECT street, number, coalesce(postal_city, address_levels[2].value) AS city, postcode,
               upper(address_levels[1].value) AS region,
               (bbox.ymin + bbox.ymax) / 2 AS lat, (bbox.xmin + bbox.xmax) / 2 AS lon
        FROM read_parquet('s3://overturemaps-us-west-2/release/{release}/theme=addresses/type=address/*',
                          hive_partitioning=1)
        WHERE country = 'US' AND street IS NOT NULL AND number IS NOT NULL
      ) TO '{us}' (FORMAT parquet)""")
    return us


def build_state(us, code, name, out_dir):
    c = duckdb.connect()
    c.sql(f"""CREATE TABLE a AS SELECT street, number, coalesce(city, '') AS city, coalesce(postcode, '') AS postcode,
              lat, lon FROM '{us}' WHERE region = '{code}'""")
    c.sql("""CREATE TABLE s AS SELECT row_number() OVER () AS id, street, city, postcode
             FROM (SELECT DISTINCT street, city, postcode FROM a)""")
    streets = c.sql("SELECT id, street, city, postcode FROM s").fetchall()
    points = c.sql("""SELECT s.id, a.number, round(avg(a.lat) * 1e6)::BIGINT, round(avg(a.lon) * 1e6)::BIGINT
                      FROM a JOIN s USING (street, city, postcode) GROUP BY s.id, a.number""").fetchall()
    db = out_dir / f"{name.replace(' ', '_')}_addresses.db"
    tmp = db.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    con = sqlite3.connect(tmp)
    con.executescript(SCHEMA)
    con.executemany("INSERT INTO streets VALUES (?,?,?,?)", streets)
    con.executemany("INSERT INTO addr VALUES (?,?,?,?)", points)
    con.execute("INSERT INTO streets_fts(streets_fts) VALUES ('rebuild')")
    con.execute("INSERT INTO streets_fts(streets_fts) VALUES ('optimize')")
    con.commit()
    con.execute("VACUUM")
    con.close()
    tmp.replace(db)
    return len(points)


def self_test(out_dir):
    us = out_dir / "_selftest.parquet"
    duckdb.sql(f"""COPY (SELECT * FROM (VALUES ('MAIN ST', '12', 'TOWN', '00001', 'ZZ', 40.0, -80.0),
                                              ('MAIN ST', '12', 'TOWN', '00001', 'ZZ', 40.0002, -80.0))
                   t(street, number, city, postcode, region, lat, lon)) TO '{us}' (FORMAT parquet)""")
    assert build_state(us, "ZZ", "_selftest", out_dir) == 1  # two units, one house number
    con = sqlite3.connect(out_dir / "_selftest_addresses.db")
    hit = con.execute("SELECT s.street, a.number, a.lat FROM streets_fts f JOIN streets s ON s.id = f.docid "
                      "JOIN addr a ON a.street_id = s.id WHERE streets_fts MATCH 'main* st*' AND a.number = '12'"
                      ).fetchall()
    con.close()
    assert hit == [("MAIN ST", "12", 40000100)], hit
    us.unlink(); (out_dir / "_selftest_addresses.db").unlink()


if __name__ == "__main__":
    out = pathlib.Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
    self_test(out)
    us = extract_us(out, sys.argv[2] if len(sys.argv) > 2 else "2026-11-18.0")
    for code, name in STATES.items():
        print(f"{name}: {build_state(us, code, name, out)} addresses", flush=True)
