"""Refresh the bundled California perimeter database and county boundaries."""
from __future__ import annotations

import json
import sqlite3
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

BASE = "https://services.arcgis.com/V6ZHFr6zdgNZuVG0/ArcGIS/rest/services/California_Fire_Perimeters/FeatureServer/0"
COUNTY_BASE = "https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/State_County/MapServer/1/query"
DATA_DIR = Path(__file__).resolve().parent / "data"
OUTPUT = DATA_DIR / "california_wildfires_1976_2025.sqlite"
COUNTIES_FILE = DATA_DIR / "california_counties.geojson"
START_YEAR = 1976
PAGE_SIZE = 2000
FIELDS = (
    "OBJECTID,YEAR_,STATE,AGENCY,UNIT_ID,FIRE_NAME,ALARM_DATE,CONT_DATE,"
    "CAUSE,C_METHOD,GIS_ACRES,IRWINID,COMPLEX_NAME"
)


def get_json(url: str) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": "CaliforniaWildfireAtlas/1.0"})
    with urllib.request.urlopen(request, timeout=90) as response:
        return json.loads(response.read().decode("utf-8"))


def as_date(milliseconds):
    if milliseconds is None:
        return None
    return datetime.fromtimestamp(milliseconds / 1000, timezone.utc).date().isoformat()


def inside_ring(x: float, y: float, ring: list) -> bool:
    inside = False
    j = len(ring) - 1
    for i, point in enumerate(ring):
        xi, yi = point[:2]
        xj, yj = ring[j][:2]
        if (yi > y) != (yj > y):
            boundary_x = (xj - xi) * (y - yi) / (yj - yi) + xi
            if x < boundary_x:
                inside = not inside
        j = i
    return inside


def make_county_index(geojson: dict) -> list[dict]:
    indexed = []
    for feature in geojson["features"]:
        geometry = feature["geometry"]
        polygons = [geometry["coordinates"]] if geometry["type"] == "Polygon" else geometry["coordinates"]
        parts = []
        for polygon in polygons:
            outer = polygon[0]
            xs = [point[0] for point in outer]
            ys = [point[1] for point in outer]
            parts.append((min(xs), min(ys), max(xs), max(ys), polygon))
        indexed.append({
            "name": feature["properties"]["NAME"],
            "geoid": feature["properties"]["GEOID"],
            "parts": parts,
        })
    return indexed


def county_for_point(lon, lat, county_index):
    if lon is None or lat is None:
        return None, None
    for county in county_index:
        for minx, miny, maxx, maxy, polygon in county["parts"]:
            if minx - 0.02 <= lon <= maxx + 0.02 and miny - 0.02 <= lat <= maxy + 0.02:
                if inside_ring(lon, lat, polygon[0]) and not any(
                    inside_ring(lon, lat, hole) for hole in polygon[1:]
                ):
                    return county["name"], county["geoid"]
    return None, None


def main():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    meta = get_json(BASE + "?f=json")
    domains = {}
    for field_name in ("CAUSE", "AGENCY", "C_METHOD"):
        field = next(f for f in meta["fields"] if f["name"] == field_name)
        domains[field_name] = {
            item["code"]: item["name"]
            for item in (field.get("domain") or {}).get("codedValues", [])
        }

    county_params = {
        "where": "STATE = '06'", "outFields": "GEOID,NAME,STATE",
        "returnGeometry": "true", "outSR": "4326", "geometryPrecision": "2",
        "f": "geojson",
    }
    county_geojson = get_json(COUNTY_BASE + "?" + urllib.parse.urlencode(county_params))
    COUNTIES_FILE.write_text(json.dumps(county_geojson, separators=(",", ":")), encoding="utf-8")
    county_index = make_county_index(county_geojson)

    where = f"YEAR_ >= {START_YEAR} AND STATE = 'CA'"
    count_url = BASE + "/query?" + urllib.parse.urlencode(
        {"where": where, "returnCountOnly": "true", "f": "json"}
    )
    total = int(get_json(count_url)["count"])
    rows = []
    for offset in range(0, total, PAGE_SIZE):
        params = {
            "where": where, "outFields": FIELDS,
            "returnGeometry": "false", "returnCentroid": "true", "outSR": "4326",
            "orderByFields": "OBJECTID ASC", "resultOffset": str(offset),
            "resultRecordCount": str(PAGE_SIZE), "f": "json",
        }
        url = BASE + "/query?" + urllib.parse.urlencode(params)
        for attempt in range(4):
            try:
                page = get_json(url)
                break
            except Exception:
                if attempt == 3:
                    raise
                time.sleep(2 * (attempt + 1))
        for feature in page.get("features", []):
            a = feature["attributes"]
            point = feature.get("centroid") or {}
            cause_code = a.get("CAUSE")
            agency_code = a.get("AGENCY")
            method_code = a.get("C_METHOD")
            county, geoid = county_for_point(point.get("x"), point.get("y"), county_index)
            rows.append((
                a.get("OBJECTID"), a.get("YEAR_"), a.get("STATE"), agency_code,
                domains["AGENCY"].get(agency_code, agency_code), a.get("UNIT_ID"),
                a.get("FIRE_NAME"), as_date(a.get("ALARM_DATE")), as_date(a.get("CONT_DATE")),
                cause_code, domains["CAUSE"].get(cause_code, "Unknown / Uncoded"),
                method_code, domains["C_METHOD"].get(method_code, "Unknown"),
                a.get("GIS_ACRES"), a.get("IRWINID"), a.get("COMPLEX_NAME"),
                point.get("x"), point.get("y"), county, geoid,
            ))
        print(f"Downloaded {min(offset + PAGE_SIZE, total):,} / {total:,}", flush=True)

    with sqlite3.connect(OUTPUT) as connection:
        connection.execute("DROP TABLE IF EXISTS fires")
        connection.execute("DROP TABLE IF EXISTS metadata")
        connection.execute("""CREATE TABLE fires (
            objectid INTEGER PRIMARY KEY, year INTEGER, state TEXT, agency_code TEXT,
            agency TEXT, unit_id TEXT, fire_name TEXT, alarm_date TEXT,
            containment_date TEXT, cause_code INTEGER, cause TEXT,
            collection_method_code INTEGER, collection_method TEXT, acres REAL,
            irwin_id TEXT, complex_name TEXT, longitude REAL, latitude REAL,
            county TEXT, county_fips TEXT)""")
        connection.executemany("INSERT INTO fires VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
        for index, column in enumerate(("year", "cause", "agency", "acres", "county")):
            connection.execute(f"CREATE INDEX idx_fires_{column} ON fires({column})")
        connection.execute("CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT)")
        max_year = max(r[1] for r in rows if r[1] is not None)
        metadata = {
            "title": f"California Wildfire Perimeters, {START_YEAR}–{max_year}",
            "source": "CAL FIRE Fire and Resource Assessment Program (FRAP), California Fire Perimeters Feature Service",
            "source_url": BASE,
            "county_boundary_source": "U.S. Census Bureau TIGERweb State/County layer",
            "county_boundary_url": COUNTY_BASE,
            "downloaded_utc": datetime.now(timezone.utc).isoformat(),
            "year_min": str(START_YEAR), "year_max": str(max_year),
            "record_count": str(len(rows)),
            "coverage_note": "Documented fire perimeters, not all ignitions. Dataset is incomplete and follows agency size/impact collection thresholds.",
        }
        connection.executemany("INSERT INTO metadata VALUES (?,?)", metadata.items())
    print(f"Saved {len(rows):,} records to {OUTPUT}")
    print(f"Saved {len(county_geojson['features'])} county boundaries to {COUNTIES_FILE}")


if __name__ == "__main__":
    main()
