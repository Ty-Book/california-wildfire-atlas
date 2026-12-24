"""Commercial review and demo model. Pure, local functions; no customer contact."""
from __future__ import annotations

from datetime import datetime, timezone
from math import isfinite

import ember_screen as screening
from ember_conditions import context_values

STAGES = ("Not started", "In progress", "Reviewed", "On hold")
CHECKS = (
    ("location", "Location and intended parcel reviewed"),
    ("value", "Replacement-cost input reviewed"),
    ("hazard", "Local hazard information reviewed"),
    ("followup", "Follow-up plan documented"),
)
# All assets and values are fictional. Pins are rough city locations, not structures.
DEMO = (
    ("Demo warehouse - Northern California", 38.485, -122.718, 3_800_000, 30),
    ("Demo retail - Colorado", 39.755, -105.221, 2_100_000, 30),
    ("Demo industrial - Arizona", 34.570, -112.461, 5_100_000, 30),
    ("Demo distribution - Texas", 30.267, -97.743, 2_600_000, 30),
    ("Demo proposed site - Oregon", 44.058, -121.315, 0, 30),
)
DEMO_CSV = screening.TEMPLATE + "".join(f"{n},,{lat},{lon},{v or ''},{d}\n" for n,lat,lon,v,d in DEMO)


def value_number(raw, maximum=1e15):
    try:
        n = float(raw)
        return n if isfinite(n) and 0 <= n <= maximum else None
    except (TypeError, ValueError, OverflowError):
        return None


def review_state(site):
    raw = site.get("review") or {}
    stage = raw.get("stage")
    checks = [key for key, _ in CHECKS if key in raw.get("checks", [])]
    return {"stage": stage if stage in STAGES else STAGES[0], "checks": checks,
            "updated": raw.get("updated", ""), "note": str(raw.get("note", ""))[:500]}


def update_review(sites, site_id, stage, checks, note, stamp=None):
    """Return a new list; checkboxes are user attestations, not app verification."""
    checks = [key for key, _ in CHECKS if key in checks]
    if stage not in STAGES:
        raise ValueError("Select a review status.")
    if stage == "Reviewed" and len(checks) != len(CHECKS):
        raise ValueError("Mark all four review steps before setting Reviewed.")
    if len(note) > 500:
        raise ValueError("Keep notes within 500 characters.")
    if not any(s["id"] == site_id for s in sites):
        raise ValueError("The selected site is no longer saved.")
    updated = stamp or datetime.now(timezone.utc).isoformat(timespec="seconds")
    return [{**site, "review": {"stage": stage, "checks": checks, "note": note, "updated": updated}}
            if site["id"] == site_id else site for site in sites]


def demo_sites(locate):
    rows, errors = screening.parse_csv(DEMO_CSV.encode())
    assert not errors
    out = []
    for i, row in enumerate(screening.screen_rows(rows, locate)):
        # Include unsuccessful county matches as unrated, not synthetic risk classes.
        site = {**row, "id": f"demo-{i+1}", "demo": True,
                "valuation": {"basis": "Illustrative demo assumption"} if row["value"] else {},
                "location_resolved": row["status"] == "Ready for location review"}
        out.append(site)
    return out


def rows_for(sites, county_context):
    rows = []
    for site in sites:
        try:
            loc = county_context(site)
        except Exception:
            loc = {}
        rating = screening.normalize_rating(loc.get("rating"))
        score = screening.normalize_score(loc.get("score"))
        review = review_state(site)
        value = value_number(site.get("value"))
        damage = value_number(site.get("damage"), 100)
        value = value if value and value > 0 else None
        # An unmatched demo point means the local county lookup was not successful.
        resolved = site.get("location_resolved", True)
        if not resolved:
            rating, score = "Unrated", None
        flags = []
        if not resolved:
            flags.append("County match unavailable")
        elif rating == "Unrated":
            flags.append("County rating unavailable")
        if value is None:
            flags.append("Building value missing")
        if damage is None:
            flags.append("Damage assumption missing")
        if rating in screening.HIGH_RATINGS:
            flags.append("Higher county rating")
        if len(review["checks"]) < len(CHECKS):
            flags.append("Review steps pending")
        context=context_values(site)
        bulk_info=site.get("bulk_analysis") or {}
        if (context["WHP class"] in ("High","Very high") or bulk_info.get("whp") in ("High","Very high")): flags.append("High local USFS potential")
        if context["Mapped perimeters"]=="Mapped intersection found" or bulk_info.get("perimeters")=="Mapped intersection found": flags.append("Historical perimeter intersects pin")
        if bulk_info.get("failures"):flags.append("Incomplete bulk source results")
        if bulk_info.get("footprint",{}).get("proposal") and not value:flags.append("Unconfirmed bulk construction scenario")
        if context["WHP class"] in ("Not requested","Unavailable"): flags.append("Local hazard check pending")
        val=site.get("valuation") or {}
        row = {"id": site["id"], "name": str(site["name"]),
               "place": site.get("place") or (str(site.get("county", "Unknown")) + " County, CA" if resolved else "Unmatched"),
               "state": site.get("state") or loc.get("state") or "", "nri_vintage":loc.get("nri_vintage") or site.get("nri_vintage") or "Original bundled snapshot; exact release not recorded",
               "rating": rating, "score": score, "value": value, "damage": damage,
               "scenario": value * damage / 100 if value is not None and damage is not None else None,
               "value_basis": (site.get("valuation") or {}).get("basis", "User or existing site") if value else "Unavailable",
               "whp":context["WHP class"], "perimeters":context["Mapped perimeters"], "perimeter_year":context["Latest perimeter year"], "condition_checked":context["Checked"],
               "bulk_proposal":bulk_info.get("footprint",{}).get("proposal"),"bulk_checked":bulk_info.get("checked",""),
               "bulk_whp":bulk_info.get("whp","Not requested"),"bulk_perimeters":bulk_info.get("perimeters","Not requested"),
               "nsi_id":val.get("nsi_id") if value else None,"nsi_distance":val.get("nsi_distance") if value else None,
               "stage": review["stage"], "checks": len(review["checks"]), "flags": flags,
               "location_resolved": resolved, "demo": bool(site.get("demo") or
                    (site.get("valuation") or {}).get("basis") == "Illustrative demo assumption")}
        rows.append(row)
    return sorted(rows, key=lambda r: (r["stage"] == "Reviewed",
        0 if not r["location_resolved"] or r["rating"] == "Unrated" or r["value"] is None or r["damage"] is None
        else 1 if "High local USFS potential" in r["flags"] or "Historical perimeter intersects pin" in r["flags"] else 2 if r["rating"] in screening.HIGH_RATINGS else 3, r["name"].casefold(), r["id"]))


def summarize(rows):
    priced = [r for r in rows if r["value"] is not None]
    higher = [r for r in rows if r["rating"] in screening.HIGH_RATINGS]
    unrated = [r for r in rows if r["rating"] == "Unrated"]
    scenarios = [r for r in rows if r["scenario"] is not None]
    return {"count": len(rows), "priced": len(priced), "higher": len(higher), "unrated": len(unrated),
            "reviewed": sum(r["stage"] == "Reviewed" for r in rows),
            "value": sum(r["value"] for r in priced) if priced else None,
            "higher_value": sum(r["value"] for r in higher if r["value"] is not None) if any(r["value"] is not None for r in higher) else None,
            "unrated_value": sum(r["value"] for r in unrated if r["value"] is not None) if any(r["value"] is not None for r in unrated) else None,
            "scenario": sum(r["scenario"] for r in scenarios) if scenarios else None, "scenario_count": len(scenarios),
            "by_rating": {rating: sum(r["rating"] == rating for r in rows) for rating in screening.RATINGS}}


def display_records(rows):
    # Customer-entered private notes are intentionally not included.
    return [{"Property": r["name"], "County location": r["place"], "FEMA county rating": r["rating"],
             "Relative score / 100": r["score"], "Building value ($)": r["value"], "Value basis": r["value_basis"],
             "USFS WHP class (2023, 270 m)":r["whp"], "NIFC historical perimeter":r["perimeters"],
             "Latest mapped perimeter year":r["perimeter_year"], "Site checks (UTC)":r["condition_checked"],
             "Bulk WHP reading":r.get("bulk_whp"),"Bulk historical perimeter":r.get("bulk_perimeters"),
             "Bulk checked UTC":r.get("bulk_checked"),"Unconfirmed bulk construction scenario ($)":r.get("bulk_proposal"),
             "USACE NSI modeled structure ID":r["nsi_id"], "NSI point distance (m)":r["nsi_distance"],
             "Assumed damage (%)": r["damage"], "Illustrative impact ($)": r["scenario"],
             "Review status (user marked)": r["stage"], "Review steps marked": f"{r['checks']}/{len(CHECKS)}",
             "Review flags": "; ".join(r["flags"]), "Example data": "Yes" if r["demo"] else "No",
             "Rating source": screening.SOURCE, "Source URL": screening.SOURCE_URL,
             "Data vintage": r.get("nri_vintage") or "Original bundled snapshot; exact release not recorded", "Rating limitations": screening.LIMITATION}
            for r in rows]


def workflow_estimate(sites_per_month, old_minutes, new_minutes, hourly_cost, fee):
    """A transparent what-if calculator, not measured ROI or a revenue forecast."""
    vals = [value_number(n) for n in (sites_per_month, old_minutes, new_minutes, hourly_cost, fee)]
    if any(v is None for v in vals):
        raise ValueError("Use finite, nonnegative inputs.")
    sites, old, new, cost, fee = vals
    hours = sites * (old - new) / 60
    labor = hours * cost
    return {"hours": hours, "labor": labor, "after_fee": labor - fee}
