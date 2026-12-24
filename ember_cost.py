"""Transparent floor-count heuristics for screening, never verified building stories."""
from math import isfinite

# Assumed typical floor-to-floor heights in metres. Avoid guessing stories in
# tall single-story industrial, religious, retail, warehouse and similar uses.
TYPICAL_FLOOR_HEIGHT = {
    "Office (B, IIB)": 3.8,
    "Home (R-3, VB)": 3.0,
    "Apartments (R-2, VA)": 3.1,
    "Hotel (R-1, IIB)": 3.2,
}


def valid_height(raw):
    try:
        h=float(raw)
        return h if isfinite(h) and 0<h<=600 and not isinstance(raw,bool) else None
    except (TypeError,ValueError):
        return None


def suggested_floors(height,use):
    h=valid_height(height)
    typical=TYPICAL_FLOOR_HEIGHT.get(use)
    if h is None or typical is None:
        return None
    # Screen only: actual building heights may include roof and other features.
    return max(1,min(200,int(h/typical+0.5)))
