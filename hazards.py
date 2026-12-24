"""County-level FEMA NRI screening, independent of fire observation feeds."""
import ember_updates as u

HAZARDS = dict(zip(
    "AVLN CFLD CWAV DRGT ERQK HAIL HWAV HRCN ISTM LNDS LTNG IFLD SWND TRND TSUN VLCN WFIR WNTW".split(),
    "Avalanche|Coastal flooding|Cold wave|Drought|Earthquake|Hail|Heat wave|Hurricane|Ice storm|Landslide|Lightning|Inland flooding|Strong wind|Tornado|Tsunami|Volcanic activity|Wildfire|Winter weather".split("|"),
    strict=True))
FIELDS = "RISKR RISKS EVNTS AFREQ EALT EALB EXPB EALA".split()
AG = set("CWAV DRGT HAIL HWAV HRCN IFLD SWND TRND WFIR WNTW".split())
PATH = u.UPDATE / "hazards.json"

def download():
    base = {r["GEOID"]:r["STUSPS"] for r in u.bundled_rows()}
    states = ",".join(repr(s) for s in sorted(set(base.values())))
    records = u.features(u.NRI, f"STATEABBRV IN ({states})", ["*"], False, limit=10000)
    rows = [r["attributes"] for r in records]
    return base, rows

RATED = {"Very Low","Relatively Low","Relatively Moderate","Relatively High","Very High"}
HIGH = {"Relatively High","Very High"}

def validate(base, records):
    versions = set()
    counties = {}
    for row in records:
        code = row["STCOFIPS"]
        if code in counties or code not in base or base[code] != row["STATEABBRV"]:
            raise ValueError("County mismatch")
        version = row["NRI_VER"]
        if not isinstance(version,str) or not version.strip():
            raise ValueError("Missing FEMA release")
        versions.add(version)
        counties[code] = {}
        for hazard in HAZARDS:
            values = []
            for field in FIELDS:
                unsupported = (field=="EALA" and hazard not in AG) or (hazard=="DRGT" and field in ("EXPB","EALB"))
                value = None if unsupported else row[hazard+"_"+field]
                if field=="RISKR":
                    if value not in u.RATINGS or not value:
                        raise ValueError("Unexpected FEMA rating")
                elif value is not None:
                    value = u.num(value,0,100 if field=="RISKS" else 1e15)
                    if value is None:
                        raise ValueError("Invalid FEMA metric")
                values.append(value)
            if values[0] in RATED and any(values[i] is None for i in (1,3,4)):
                raise ValueError("Missing rated county metrics")
            counties[code][hazard] = values
    if len(base)<3000 or counties.keys()!=base.keys() or len(versions)!=1:
        raise ValueError("Incomplete or mixed FEMA release")
    for h in HAZARDS:
        if not any(c[h][0] in RATED for c in counties.values()):
            raise ValueError("No rated counties for "+h)
    return dict(source=u.NRI,version=versions.pop(),checked=u.utc_now(),fields=FIELDS,rows=counties)

def refresh():
    try:
        snapshot = validate(*download())
        u.write_json(PATH,snapshot)
        status = {"status":"Success","attempted":snapshot["checked"]}
    except Exception as error:
        status = {"status":"Failed","attempted":u.utc_now(),"reason":type(error).__name__}
        u.write_json(PATH.with_suffix(".status.json"),status)
        raise
    u.write_json(PATH.with_suffix(".status.json"),status)

def portfolio(rows, sites):
    for h,name in HAZARDS.items():
        rated = high = priced = 0
        total = 0
        for code,value in sites:
            rating = rows[code][h][0] if code in rows else None
            rated += rating in RATED
            if rating in HIGH:
                high += 1
                if u.num(value) and float(value)>0:
                    priced += 1
                    total += float(value)
        yield {"Hazard":name,"Sites":len(sites),"Rated":rated,"Unrated or unmatched":len(sites)-rated,
               "High or very high":high,"High with value":priced,"Known high-site value ($)":total if priced else None}

if __name__=="__main__":
    refresh()
