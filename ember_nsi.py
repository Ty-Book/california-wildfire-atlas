"""USACE public modeled structure inventory; never treat nearby candidates as verified."""
import math

API = "https://nsi.sec.usace.army.mil/nsiapi/structures"
DOC = "https://www.hec.usace.army.mil/confluence/nsi/technicalreferences/2026/technical-documentation"
API_DOC = "https://www.hec.usace.army.mil/confluence/nsi/technicalreferences/latest/api-reference-guide"
RADIUS_M = 50


def positive(raw):
    try:
        if isinstance(raw, bool): return None
        n=float(raw)
        return n if math.isfinite(n) and n>0 else None
    except (ValueError, TypeError):
        return None


def distance(y,x,lat,lon):
    dlat,dlon=math.radians(lat-y),math.radians(lon-x)
    a=math.sin(dlat/2)**2+math.cos(math.radians(y))*math.cos(math.radians(lat))*math.sin(dlon/2)**2
    return 6371008.8*2*math.asin(math.sqrt(max(0,min(1,a))))


def candidates(payload,y,x):
    if payload.get("type")!="FeatureCollection" or not isinstance(payload.get("features"),list):
        raise ValueError("Unexpected NSI response")
    if len(payload["features"])>200:
        raise ValueError("Too many candidate structures; refine the pin")
    records={}
    for feature in payload["features"]:
        p=feature.get("properties") or {}
        g=feature.get("geometry") or {}
        identifier=p.get("fd_id")
        if identifier is None or g.get("type")!="Point": continue
        try:
            lon,lat=map(float,g["coordinates"][:2])
            if not (-90<=lat<=90 and -180<=lon<=180): continue
            d=distance(y,x,lat,lon)
        except (ValueError,TypeError,KeyError): continue
        if d>RADIUS_M: continue
        identifier=str(identifier)
        records[identifier]={"id":identifier,"lat":lat,"lon":lon,"distance":round(d,1),
                             "area":positive(p.get("sqft")),"stories":positive(p.get("num_story")),
                             "footprint":positive(p.get("ftprntsqft")),
                             "occupancy":str(p.get("occtype") or "Unknown"),
                             "category":str(p.get("st_damcat") or "Unknown"),
                             "full":positive(p.get("fullrep")),
                             "depreciated":positive(p.get("val_struct")),
                             "structure_id":str(p.get("usastrucid") or ""),
                             "source":"USACE National Structure Inventory"}
    return sorted(records.values(),key=lambda r:(r["distance"],r["id"]))


def lookup(y,x,retrieve):
    # Small closed bounding polygon, then an actual circular distance filter.
    if not (-85<y<85 and -180<x<180): raise ValueError("Unsupported coordinates")
    dy=RADIUS_M/110000
    dx=dy/math.cos(math.radians(y))
    if x-dx < -180 or x+dx > 180: raise ValueError("Dateline refine location")
    a,b,c,d=x-dx,y-dy,x+dx,y+dy
    bbox=",".join(f"{n:.7f}" for n in (a,b,a,d,c,d,c,b,a,b))
    return candidates(retrieve(API,{"bbox":bbox,"fmt":"fc"}),y,x)


def confirmed_value(candidate,confirmed):
    """Depreciated value is never a substitute for full replacement cost."""
    full=positive(candidate.get("full")) if candidate and confirmed else None
    return int(round(full)) if full else 0
