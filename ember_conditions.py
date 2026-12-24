"""Site-condition fields and session-only report context handling.

No network calls happen here. Checked readings are snapshots; missing data is
never interpreted as a safe location or zero hazard.
"""
from __future__ import annotations

from math import isfinite

UNAVAILABLE = "Unavailable"
NOT_REQUESTED = "Not requested"
ZONE_NOT_COVERED = "CA layer not applicable"
LAND_NOT_COVERED = "Outside configured land-cover layer"
FIELDS = (
    ("Zone", "Local zone"), ("Zone layer", "Zone layer"),
    ("Elevation", "Elevation"), ("Slope", "Slope"),
    ("Forest", "Forest"), ("Shrub", "Shrub"), ("Grass", "Grass"),
    ("Developed", "Developed"), ("Drought", "Drought"),
    ("Forecast", "Forecast"), ("Wind", "Wind"), ("Humidity", "Humidity"),
    ("Forecast hour", "Forecast hour"),
    ("WHP class", "USFS WHP class"), ("Mapped perimeters", "Fire perimeter"),
    ("Latest perimeter year", "Perimeter year"),
)
GROUPS = {
    "terrain": ("Elevation","Slope"),
    "weather": ("Forecast","Wind","Humidity","Forecast hour"),
    "drought": ("Drought",),
    "land": ("Forest","Shrub","Grass","Developed"),
    "hazard": ("Zone","Zone layer"),
    "whp": ("WHP class",), "perimeters": ("Mapped perimeters","Latest perimeter year"),
}
OBSERVATIONS = tuple(k for k,_ in FIELDS if k != "Zone layer")

SOURCES = (
    "Elevation and slope: AWS Terrain Tiles; weather: NWS; drought: US Drought Monitor; "
    "land cover: configured 2021 NLCD layer (contiguous US); local hazard zone: CAL FIRE (CA only). "
    "USFS 2023 Wildfire Hazard Potential (270 m class); NIFC historical mapped fire perimeter polygons. "
    "WHP measures potential, not a probability; mapped history is incomplete and intersection does not establish that a structure burned. Availability varies by source and location."
)


def state_for(site, locate=None):
    value = site.get("state")
    if isinstance(value,str) and len(value)==2 and value.isalpha():
        return value.upper()
    if locate is not None:
        try:
            state = locate(site["lat"],site["lon"]).get("state")
            if isinstance(state,str) and len(state)==2 and state.isalpha():
                return state.upper()
        except Exception:
            pass
    # Unknown state must not automatically be treated as CA.
    return ""


def context_key(site):
    return (str(site["id"]), float(site["lat"]), float(site["lon"]))


def context_values(site):
    """Normalize older saved contexts and represent unsupported coverage explicitly."""
    info = site.get("context") or {}
    state = state_for(site)
    checked = info.get("Checked")
    values = {"Checked": checked or ""}
    for key,_ in FIELDS:
        raw = info.get(key)
        if raw is None or raw == "" or (isinstance(raw,float) and not isfinite(raw)):
            raw = UNAVAILABLE if checked else NOT_REQUESTED
        values[key] = str(raw)
    if state and state != "CA":
        # Never carry CA zone classifications across state boundaries.
        values["Zone"] = ZONE_NOT_COVERED
        values["Zone layer"] = ZONE_NOT_COVERED
    if state in ("AK","HI"):
        for key in GROUPS["land"]:
            if key not in info or values[key] in (NOT_REQUESTED,UNAVAILABLE):
                values[key] = LAND_NOT_COVERED
    return values


def readings_summary(site):
    values = context_values(site)
    missing = {UNAVAILABLE,NOT_REQUESTED,ZONE_NOT_COVERED,LAND_NOT_COVERED}
    covered = [k for k in OBSERVATIONS if values[k] not in (ZONE_NOT_COVERED,LAND_NOT_COVERED)]
    available = sum(values[k] not in missing for k in covered)
    return {"checked":values["Checked"],"available":available,"applicable":len(covered)}


def with_cached_context(site, cache):
    cached = cache.get(context_key(site))
    if cached and cached.get("context",{}).get("Checked","") >= (site.get("context") or {}).get("Checked",""):
        return {**site, "state":cached.get("state") or site.get("state",""), "context":cached["context"]}
    return site


def refresh_context(site, enrich, locate=None):
    """Fetch explicitly via caller and preserve all other site fields."""
    state = state_for(site,locate)
    info = enrich(site["lat"],site["lon"],state)
    return {**site, **({"state":state} if state else {}), "context":info}
