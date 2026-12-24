"""Display modeled dollar values without changing the underlying estimates."""
import math


def compact_dollars(value):
    try:
        n=float(value)
    except (TypeError,ValueError,OverflowError):
        return "Unavailable"
    if not math.isfinite(n) or n<0:
        return "Unavailable"
    for threshold,suffix in ((1e12,"T"),(1e9,"B"),(1e6,"M"),(1e3,"K")):
        if n>=threshold:
            return f"${n/threshold:,.2f}".rstrip("0").rstrip(".")+suffix
    return f"${n:,.0f}"
