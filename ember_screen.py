"""County-level acquisition screening. No property loss probability is inferred.

Pure functions here deliberately make no HTTP requests except via caller-supplied
geocoding and county lookup functions. No customer CSV is stored on disk.
"""
from __future__ import annotations

import csv
import io
import math
from collections import Counter
from datetime import datetime, timezone

MAX_ROWS = 1000
MAX_ADDRESS_ROWS = 20
MAX_BYTES = 1_000_000
HIGH_RATINGS = {"Very High", "Relatively High"}
RATINGS = ("Very High", "Relatively High", "Relatively Moderate",
           "Relatively Low", "Very Low", "Unrated")
SOURCE = "FEMA National Risk Index • local county snapshot"
SOURCE_URL = "https://hazards.fema.gov/nri/"
LIMITATION = "County relative rating/score, not a parcel hazard designation or a building loss probability."
TEMPLATE = "name,address,latitude,longitude,building_value,damage_pct\n"
FIELDS = ("name", "address", "latitude", "longitude", "building_value", "damage_pct")


def _number(value, field, low, high):
    try:
        n = float(value)
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f"{field} must be a number") from None
    if not math.isfinite(n) or not low <= n <= high:
        raise ValueError(f"{field} must be between {low:g} and {high:g}")
    return n


def normalize_rating(value):
    return value if isinstance(value, str) and value in RATINGS else "Unrated"


def normalize_score(value):
    try:
        return _number(value, "County score", 0, 100)
    except ValueError:
        return None


def parse_csv(raw):
    """Return validated rows plus row-specific issues; reject malformed files."""
    if len(raw) > MAX_BYTES:
        raise ValueError("File exceeds 1 MB. Split it into smaller files.")
    try:
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
        headers = [h.strip().lower() for h in reader.fieldnames or []]
        if not headers or len(set(headers)) != len(headers):
            raise ValueError("Missing or duplicate CSV headers.")
        if "name" not in headers or not ("address" in headers or {"latitude", "longitude"} <= set(headers)):
            raise ValueError("Include name and either address or both latitude and longitude columns.")
        reader.fieldnames = headers
        rows, errors = [], []
        for row in reader:
            line = reader.line_num
            if len(rows) + len(errors) >= MAX_ROWS:
                raise ValueError(f"Maximum {MAX_ROWS:,} rows per file.")
            try:
                if None in row or any(v is None for v in row.values()):
                    raise ValueError("Wrong number of columns")
                name = row["name"].strip()
                address = row.get("address", "").strip()
                lat = row.get("latitude", "").strip()
                lon = row.get("longitude", "").strip()
                if not name or len(name) > 100:
                    raise ValueError("Name is required (100 characters maximum)")
                if len(address) > 220:
                    raise ValueError("Address exceeds 220 characters")
                if bool(lat) != bool(lon):
                    raise ValueError("Provide both coordinates or neither")
                if not lat and not address:
                    raise ValueError("Provide an address or both coordinates")
                rows.append({
                    "row": line, "name": name, "address": address,
                    "address_source": row.get("address_source", "").strip()[:500],
                    "lat": _number(lat, "Latitude", -90, 90) if lat else None,
                    "lon": _number(lon, "Longitude", -180, 180) if lon else None,
                    "value": int(round(_number(row.get("building_value", "").strip() or 0,
                                               "Building value", 0, 1e12))),
                    "damage": _number(row.get("damage_pct", "").strip() or 30,
                                      "Damage percentage", 0, 100),
                })
            except ValueError as e:
                errors.append({"row": line, "name": row.get("name", "")[:100], "status": str(e)})
        if not rows and not errors:
            raise ValueError("The file has no property rows.")
        return rows, errors
    except (UnicodeDecodeError, csv.Error) as e:
        raise ValueError("Use a valid UTF-8 CSV file.") from e


def site_key(row):
    return (row["name"].strip().casefold(), round(float(row["lat"]), 6), round(float(row["lon"]), 6))


def screen_rows(rows, locate, lookup=None):
    """Check county context. A unique geocoder result still requires user review."""
    if lookup is not None and sum(r["lat"] is None for r in rows) > MAX_ADDRESS_ROWS:
        raise ValueError(f"Limit address lookups to {MAX_ADDRESS_ROWS} per file; larger coordinate files are supported.")
    checked = datetime.now(timezone.utc).isoformat(timespec="seconds")
    results, seen = [], set()
    for original in rows:
        r = dict(original)
        r.update(status="Unresolved", rating="Unrated", score=None, state="", county="", fips="",
                 place="", coordinate_basis="", matched_address="", checked=checked)
        if r["lat"] is None:
            if lookup is None:
                r["status"] = "Address lookup not enabled"
                results.append(r)
                continue
            try:
                matches = lookup(r["address"])
                if len(matches) != 1:
                    r["status"] = "No unique address match; provide coordinates"
                    results.append(r)
                    continue
                addr, lat, lon = matches[0]
                r.update(lat=_number(lat, "Latitude", -90, 90), lon=_number(lon, "Longitude", -180, 180),
                         matched_address=str(addr), coordinate_basis="Census address match (approximate)")
            except Exception:
                r["status"] = "Address lookup failed; retry or provide coordinates"
                results.append(r)
                continue
        else:
            r["coordinate_basis"] = "User-provided coordinates"
        key = site_key(r)
        if key in seen:
            r["status"] = "Duplicate name and coordinates"
            results.append(r)
            continue
        seen.add(key)
        try:
            loc = locate(r["lat"], r["lon"])
            r.update(state=str(loc["state"]), county=str(loc["county"]), fips=str(loc["fips"]),
                     place=str(loc["place"]), rating=normalize_rating(loc.get("rating")),
                     score=normalize_score(loc.get("score")), nri_vintage=loc.get("nri_vintage") or "Original bundled snapshot; exact release not recorded", status="Ready for location review")
        except Exception:
            r["status"] = "US county lookup unavailable or unmatched"
        results.append(r)
    return results


def resolve_pending(results, locate, lookup, limit=MAX_ADDRESS_ROWS):
    """Resolve the next bounded address-only batch, preserving prior matches.

    This is a separate opt-in operation; failed/ambiguous matches require corrected
    coordinates or a deliberately restarted run rather than background retries.
    """
    if not isinstance(limit,int) or not 1<=limit<=MAX_ADDRESS_ROWS:
        raise ValueError(f"Maximum {MAX_ADDRESS_ROWS} address lookups per batch.")
    pending=[r for r in results if r.get("status") in ("Address lookup not enabled","Address lookup pending") and r.get("lat") is None][:limit]
    if not pending:return list(results)
    checked=screen_rows(pending,locate,lookup)
    pending_ids={r["row"] for r in pending}
    seen={site_key(r) for r in results if r["row"] not in pending_ids and r.get("status")=="Ready for location review"}
    updates={}
    for r in checked:
        if r["status"]=="Ready for location review":
            key=site_key(r)
            if key in seen:r={**r,"status":"Duplicate name and coordinates"}
            else:seen.add(key)
        updates[r["row"]]=r
    return [updates.get(r["row"],r) for r in results]


def ready(rows):
    return [r for r in rows if r.get("status") == "Ready for location review"]


def summary(rows):
    """Aggregate counts and supplied building values; never estimate expected loss."""
    all_rows = list(rows)
    total = sum(r["value"] for r in all_rows if r["value"] > 0)
    high = [r for r in all_rows if normalize_rating(r.get("rating")) in HIGH_RATINGS]
    unrated = [r for r in all_rows if normalize_rating(r.get("rating")) == "Unrated"]
    return dict(count=len(all_rows), priced=sum(r["value"] > 0 for r in all_rows),
                building_value=total, high_count=len(high),
                high_value=sum(r["value"] for r in high if r["value"] > 0),
                unrated_count=len(unrated),
                unrated_value=sum(r["value"] for r in unrated if r["value"] > 0),
                scenario=sum(r["value"] * r["damage"] / 100 for r in all_rows if r["value"] > 0),
                by_rating=dict(Counter(normalize_rating(r.get("rating")) for r in all_rows)))


def safe_cell(value):
    # Prevent spreadsheet formula interpretation of text, including leading whitespace/control characters.
    if isinstance(value, str) and (value.startswith(("\t", "\r", "\n")) or value.lstrip().startswith(("=", "+", "-", "@"))):
        return "'" + value
    return value


def result_rows(rows):
    return [{
        "Row": r["row"], "Property": r["name"], "Input address": r["address"],
        "Matched address": r["matched_address"], "Supplied address source":r.get("address_source",""), "Latitude": r["lat"], "Longitude": r["lon"],
        "Status": r["status"], "Coordinate basis": r["coordinate_basis"],
        "State": r["state"], "County": r["county"], "County FIPS": r["fips"],
        "FEMA wildfire rating": r["rating"], "FEMA relative score / 100": r["score"],
        "Building value ($)": r["value"] or None, "Value basis": "User supplied" if r["value"] else "Unavailable",
        "Assumed damage (%)": r["damage"],
        "Illustrative scenario ($)": r["value"] * r["damage"] / 100 if r["value"] else None,
        "Rating source": SOURCE, "Source URL": SOURCE_URL, "Data vintage": r.get("nri_vintage") or "Original bundled snapshot; exact release not recorded",
        "Screened UTC": r["checked"], "Limitations": LIMITATION,
    } for r in rows]


def csv_bytes(records):
    if not records:
        return b""
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=list(records[0]))
    writer.writeheader()
    writer.writerows({k: safe_cell(v) for k, v in row.items()} for row in records)
    return out.getvalue().encode("utf-8-sig")


def saved_site(row, site_id, california_county=None):
    """Use existing workspace schema. Do not claim unqueried history is zero."""
    if row["status"] != "Ready for location review":
        raise ValueError("Unresolved location")
    site = {k: row[k] for k in ("name", "lat", "lon", "value", "damage", "state", "county",
                                "fips", "place", "rating", "score")}
    site.update(id=site_id, context={}, matched=False, rounded=False, nri_vintage=row.get("nri_vintage") or "Original bundled snapshot; exact release not recorded",
                acquisition={"address": row["address"],"address_source":row.get("address_source",""), "coordinate_basis": row["coordinate_basis"],
                             "matched_address": row["matched_address"], "screened_utc": row["checked"]},
                valuation={"basis": "User supplied (CSV)", "manual": True} if row["value"] else {})
    if row["state"] == "CA":
        site["county"] = california_county or row["county"]
    else:
        site["nearby"] = {"years": "—", "local": "Unavailable", "fires": "Unknown",
                          "latest": "Unknown", "curve": [], "peak": "Unavailable"}
    return site
