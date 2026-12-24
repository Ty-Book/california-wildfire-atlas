"""Public data refresh + read-only local archive. No customer data or credentials.

Daily snapshots supplement, never overwrite, the fixed historical models.
The updater only writes validated public files under data/ember_updates.
"""
from __future__ import annotations
from datetime import datetime, timezone
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from urllib.error import HTTPError, URLError
from time import sleep
from urllib.request import Request, urlopen
from urllib.parse import urlencode
import base64, csv, io, json, lzma, math, os, re, tempfile

ROOT=Path(__file__).resolve().parent/"data"
UPDATE=ROOT/"ember_updates"
YTD="https://services3.arcgis.com/T4QMspbfLg3qTGWY/arcgis/rest/services/WFIGS_Incident_Locations_YearToDate/FeatureServer/0"
NRI="https://services.arcgis.com/XG15cJAlne2vxtgt/arcgis/rest/services/National_Risk_Index_Counties/FeatureServer/0"
RISK_FIELDS=("WFIR_RISKS","WFIR_RISKR","WFIR_EALT","WFIR_EALB")
RATINGS={"Very High","Relatively High","Relatively Moderate","Relatively Low","Very Low","Not Applicable","Insufficient Data","No Rating","Unrated",""}
def utc_now():return datetime.now(timezone.utc).isoformat(timespec="seconds")
def num(v,lo=0,hi=1e15):
    try:
        n=float(v)
        return n if not isinstance(v,bool) and math.isfinite(n) and lo<=n<=hi else None
    except (TypeError,ValueError,OverflowError):return None

def stamp_ms(v):
    try:return datetime.fromtimestamp(float(v)/1000,timezone.utc).isoformat(timespec="seconds") if v is not None else None
    except (ValueError,TypeError,OverflowError,OSError):return None

def fetch(url,params):
    req=Request(url+"?"+urlencode(params),headers={"User-Agent":"EmberAtlas public-data refresh (https://github.com/Ty-Book/california-wildfire-atlas)"})
    for attempt in range(3):
        try:
            with urlopen(req,timeout=45) as r:
                data=json.loads(r.read(16_000_001))
            break
        except HTTPError as exc:
            code=exc.code
            exc.close()
            if code not in (408,429,500,502,503,504) or attempt==2:
                raise ValueError(f"HTTP {code} during {stage(params)}") from None
            delay=exc.headers.get("Retry-After") if exc.headers else None
            if delay and (not delay.isdecimal() or int(delay)>30):
                raise ValueError(f"HTTP {code} during {stage(params)}; retry deferred") from None
            sleep(int(delay) if delay else 2**attempt)
        except (URLError,TimeoutError):
            if attempt==2:
                raise ValueError(f"Connection failed during {stage(params)}") from None
            sleep(2**attempt)
    if not isinstance(data,dict) or data.get("error") or data.get("exceededTransferLimit"):
        raise ValueError("Source returned error or partial response")
    return data

def stage(params):
    return "ID lookup" if "returnIdsOnly" in params else "record download"

def id_batches(endpoint,params,ids):
    # Long GETs can return 404 even with valid IDs. Count encoded commas too.
    budget=1900-len(endpoint)-1-len(urlencode({**params,"objectIds":""}))
    part=[]
    used=0
    for oid in ids:
        if type(oid) is not int or oid<0 or len(str(oid))>budget:
            raise ValueError("Invalid source object ID or oversized query")
        size=len(str(oid))
        if part and (len(part)==500 or used+3+size>budget):
            yield part
            part=[]
            used=0
        used+=size+(3 if part else 0)
        part.append(oid)
    if part:
        yield part

def features(url,where,fields,geometry,retrieve=fetch,limit=100000):
    # ID list + bounded exact-ID batches prevents pagination shifts.
    result=retrieve(url+"/query",{"where":where,"returnIdsOnly":"true","f":"json"})
    ids=result.get("objectIds")
    field=result.get("objectIdFieldName")
    if result.get("error") or result.get("exceededTransferLimit") or not isinstance(ids,list) or not field or len(ids)>limit or len(set(ids))!=len(ids):
        raise ValueError("Invalid or oversized source ID list")
    endpoint=url+"/query"
    params={"outFields":",".join([field,*fields]),"returnGeometry":str(geometry).lower(),
            "outSR":4326,"f":"json"}
    parts=list(id_batches(endpoint,params,ids))

    def download(part):
        data=retrieve(endpoint,{**params,"objectIds":",".join(map(str,part))})
        batch=data.get("features")
        if data.get("error") or data.get("exceededTransferLimit") or not isinstance(batch,list):
            raise ValueError("Incomplete source batch")
        if {x["attributes"][field] for x in batch}!=set(part) or len(batch)!=len(part):
            raise ValueError("Source changed during fetch; retry without publishing partial data")
        return batch

    # Limit concurrent reads to fit the daily job window. Keep adapters serial.
    if retrieve is fetch and len(parts)>1:
        with ThreadPoolExecutor(max_workers=3) as pool:
            return [row for batch in pool.map(download,parts) for row in batch]
    return [row for part in parts for row in download(part)]

def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))

def write_json(path,obj):
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile("w",encoding="utf-8",dir=path.parent,delete=False) as h:
        temp=Path(h.name)
        try:json.dump(obj,h,ensure_ascii=True,sort_keys=True,separators=(",",":"),allow_nan=False);h.write("\n")
        except Exception:
            temp.unlink(missing_ok=True);raise
    os.replace(temp,path)

def archive_refresh(out=UPDATE,retrieve=fetch,now=None):
    now=now or datetime.now(timezone.utc)
    stamp=now.isoformat(timespec="seconds")
    year=now.year
    data=features(YTD,"POOState LIKE 'US-%' AND IncidentTypeCategory='WF'",
                  ["UniqueFireIdentifier","IncidentName","POOState","POOCounty","IncidentSize","PercentContained",
                   "FireDiscoveryDateTime","FireOutDateTime","ModifiedOnDateTime_dt"],True,retrieve)
    valid={}
    excluded=0
    for x in data:
        a=x["attributes"];g=x.get("geometry") or {}
        identifier=a.get("UniqueFireIdentifier");date=stamp_ms(a.get("FireDiscoveryDateTime"))
        y=num(g.get("y"),-90,90);xcoord=num(g.get("x"),-180,180)
        state=str(a.get("POOState") or "")[3:]
        if not identifier or not date or date[:4]!=str(year) or y is None or xcoord is None or not re.fullmatch(r"[A-Z]{2}",state):
            excluded+=1;continue
        r={"id":str(identifier),"name":str(a.get("IncidentName") or "Unnamed"),"state":state,
           "county":str(a.get("POOCounty") or ""),"lat":y,"lon":xcoord,"discovered":date,
           "updated":stamp_ms(a.get("ModifiedOnDateTime_dt")),"out":stamp_ms(a.get("FireOutDateTime")),
           "acres":num(a.get("IncidentSize")),"contained":num(a.get("PercentContained"),0,100),"last_seen":stamp}
        prior=valid.get(r["id"])
        if prior is None or (r["updated"] or "")>(prior["updated"] or ""):valid[r["id"]]=r
    if data and not valid:raise ValueError("No usable incidents in nonempty feed; not publishing")
    path=out/f"incidents_{year}.json"
    old=read_json(path) if path.exists() else {}
    if old and (old.get("year")!=year or old.get("source")!=YTD):raise ValueError("Unknown existing archive schema")
    prev={r["id"]:r for r in old.get("records",[])}
    if prev and not valid:raise ValueError("Empty feed after prior records; preserving archive")
    # A disappeared record remains an archived observation, not an active fire.
    # Never overwrite a newer source revision with an older one.
    for key,r in valid.items():
        older=prev.get(key)
        if older and (older.get("updated") or "")>(r.get("updated") or ""):
            prev[key]={**older,"last_seen":stamp}
        else:prev[key]=r
    result={"year":year,"source":YTD,"checked":stamp,"first_checked":old.get("first_checked",stamp),
            "returned":len(data),"excluded":excluded,"unique_returned":len(valid),
            "records":sorted(prev.values(),key=lambda r:r["id"])}
    write_json(path,result)
    return {"year":year,"returned":len(data),"retained":len(prev),"excluded":excluded,"checked":stamp}

def bundled_rows(root=ROOT):
    raw=b"".join(p.read_bytes() for p in sorted(root.glob("us_risk_*.txt")))
    return list(csv.DictReader(io.StringIO(lzma.decompress(base64.b64decode(raw)).decode("utf-8"))))

def risk_refresh(root=ROOT,out=UPDATE,retrieve=fetch,now=None):
    base={r["GEOID"]:r for r in bundled_rows(root)}
    if len(base)<3000:raise ValueError("Bundled county snapshot incomplete")
    states=sorted({r["STUSPS"] for r in base.values()})
    where="STATEABBRV IN ("+",".join("'"+s+"'" for s in states)+")"
    records=features(NRI,where,["STCOFIPS","STATEABBRV","NRI_VER",*RISK_FIELDS],False,retrieve,limit=10000)
    found={};versions=set()
    for item in records:
        a=item["attributes"];k=str(a.get("STCOFIPS") or "")
        if k in found or k not in base or a.get("STATEABBRV")!=base[k]["STUSPS"]:
            raise ValueError("County IDs or state boundaries differ; review before replacement")
        version=str(a.get("NRI_VER") or "").strip()
        if not version:raise ValueError("Source version missing")
        versions.add(version)
        rating=a.get("WFIR_RISKR")
        if rating is not None and rating not in RATINGS:raise ValueError("Unknown risk rating schema")
        row={key:a.get(key) for key in RISK_FIELDS}
        for field in ("WFIR_RISKS","WFIR_EALT","WFIR_EALB"):
            if row[field] is not None:
                n=num(row[field],0,100 if field=="WFIR_RISKS" else 1e15)
                if n is None:raise ValueError("Invalid FEMA numeric value")
                row[field]=n
        found[k]=row
    if set(found)!=set(base) or len(versions)!=1:
        raise ValueError("Incomplete county match or mixed source versions; keeping prior validated data")
    for field in ("WFIR_RISKS","WFIR_EALT","WFIR_EALB"):
        if sum(row[field] is not None for row in found.values())<len(base)*.8:
            raise ValueError("Unexpectedly low FEMA field coverage")
    result={"source":NRI,"checked":(now or datetime.now(timezone.utc)).isoformat(timespec="seconds"),
            "version":versions.pop(),"count":len(found),"rows":found}
    write_json(out/"nri_counties.json",result)
    return {k:v for k,v in result.items() if k!="rows"}

def risk_overlay(out,expected_ids):
    try:
        d=read_json(out/"nri_counties.json")
        rows=d["rows"]
        if d["source"]!=NRI or not d["version"] or set(rows)!=set(expected_ids):return None
        if any(set(r)!=set(RISK_FIELDS) for r in rows.values()):return None
        return d
    except (OSError,ValueError,KeyError,TypeError):return None

def archive_status(out=UPDATE):
    result=[]
    for path in sorted(out.glob("incidents_*.json")):
        try:
            d=read_json(path)
            if d["source"]==YTD and isinstance(d["records"],list):
                result.append({k:d[k] for k in ("year","checked","first_checked","returned","excluded")} | {"count":len(d["records"])})
        except (OSError,ValueError,KeyError,TypeError):continue
    return result

def miles(y,x,a,b):
    r=math.radians
    v=math.sin(r(a-y)/2)**2+math.cos(r(y))*math.cos(r(a))*math.sin(r(b-x)/2)**2
    return 7917.52*math.asin(math.sqrt(max(0,min(1,v))))

def nearby_archive(y,x,out=UPDATE):
    result=[]
    for status in archive_status(out):
        d=read_json(out/f"incidents_{status['year']}.json")
        hits=[miles(y,x,r["lat"],r["lon"]) for r in d["records"]]
        within=[v for v in hits if v<=5]
        result.append({**status,"within_1":sum(v<=1 for v in within),"within_3":sum(v<=3 for v in within),
                       "within_5":len(within),"nearest":min(within,default=None)})
    return result

def fresh_label(checked, hours, now=None):
    try:
        when=datetime.fromisoformat(str(checked).replace("Z","+00:00"))
        age=((now or datetime.now(timezone.utc))-when).total_seconds()/3600
        if age < -0.1:return "Clock mismatch"
        return "Current check" if age<=hours else "Stale check"
    except (ValueError,TypeError,OverflowError):return "Not checked"

if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("source",choices=["archive","nri"])
    args=parser.parse_args()
    try:
        result=archive_refresh() if args.source=="archive" else risk_refresh()
        write_json(UPDATE/f"status_{args.source}.json",{"attempted":utc_now(),"status":"Success"})
        print(json.dumps(result,sort_keys=True))
    except Exception as exc:
        # Only own validation reasons are surfaced; do not publish response bodies or credentials.
        reason=str(exc)[:160] if type(exc) is ValueError else type(exc).__name__
        write_json(UPDATE/f"status_{args.source}.json",{"attempted":utc_now(),"status":"Failed","reason":reason})
        raise SystemExit("Public refresh failed; last validated snapshot retained")
