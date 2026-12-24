"""Bounded bulk due diligence, no network calls without caller-supplied adapters.

Rows remain in the current session; proposed construction scenarios are never
accepted building values. Local hazard indicators are evidence, not probabilities.
"""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from math import isfinite

import ember_screen as screen
import ember_conditions as conditions
from ember_cost import suggested_floors, valid_height
from ember_evidence import WHP_CLASSES, PERIMETER_URL

BATCH_LIMIT = 20
WORKERS = 3
WHP_SOURCE = "https://doi.org/10.2737/RDS-2015-0047-4"
FOOTPRINT_SOURCE = "https://services2.arcgis.com/FiaPA4ga0iQKduv3/arcgis/rest/services/USA_Structures_View/FeatureServer/0"
COST_SOURCE = "https://www.bozemanmt.gov/home/showpublisheddocument/15215/639173980337800000"
NO_CHECK = "Not requested"
UNAVAILABLE = "Unavailable"
INTERSECTION = "Mapped intersection found"
NO_INTERSECTION = "No mapped intersection"
PRIORITIES = ("Local evidence review", "Higher county context", "Data / location review", "Standard review")
LIMITATION = ("Point screening only: 2023 WHP (270 m) is relative potential; historic polygons are incomplete. "
              "No intersection or missing/low readings do not establish safety. Footprints and permit-rate "
              "scenarios require building and story verification; no expected loss, market appraisal or underwriting decision.")

# Fictional portfolio labels; coordinates are example public locations, not claims about businesses.
EXAMPLE_CSV = screen.TEMPLATE + """Example North California,,38.485,-122.718,,30
Example Colorado,,39.755,-105.221,,30
Example Arizona,,34.570,-112.461,,30
Example Texas,,30.267,-97.743,,30
Example Oregon,,44.058,-121.315,,30
Example Washington,,47.658,-117.426,,30
Example New York,,43.156,-77.609,,30
Example Florida,,28.538,-81.379,,30
"""


# Public contact addresses, not verified parcel hazard labels. Source column is
# informational; it is carried through as a user-supplied address reference.
PUBLIC_CSV = """name,address,latitude,longitude,building_value,damage_pct,address_source
St. Francis Winery & Vineyards,"100 Pythian Road, Santa Rosa, CA 95409",,,,,https://www.sonomavalley.com/listing/st-francis-winery-%26-vineyards/444/
Kunde Family Winery,"9825 Sonoma Highway, Kenwood, CA 95452",,,,,https://kunde.com/privacy
Benziger Family Winery,"1883 London Ranch Road, Glen Ellen, CA 95442",,,,,https://benziger.com/contact/
Sunriver Resort,"17600 Center Drive, Sunriver, OR 97707",,,,,https://www.sunriverresort.com/getting-here
Tetherow Resort,"61240 Skyline Ranch Road, Bend, OR 97702",,,,,https://tetherow.com/contact/
Juniper Preserve,"65600 Pronghorn Club Drive, Bend, OR 97701",,,,,https://juniperpreserve.com/contact/
Little America Hotel,"2515 East Butler Avenue, Flagstaff, AZ 86004",,,,,https://flagstaff.littleamerica.com/contact-information/
Arizona Snowbowl,"9300 N Snowbowl Road, Flagstaff, AZ 86002",,,,,https://www.snowbowl.ski/contact-us/
"""


def point(row):
    return (float(row["lat"]), float(row["lon"]))


def eligible(row):
    try:
        y,x=point(row)
        return row.get("status") == "Ready for location review" and -90<=y<=90 and -180<=x<=180
    except (ValueError,TypeError,KeyError,OverflowError):
        return False


def positive(value):
    try:
        v=float(value)
        return v if not isinstance(value,bool) and isfinite(v) and v>0 else None
    except (TypeError,ValueError,OverflowError):
        return None


def candidate(matches, use_for, rates):
    """Only unique containing geometry yields a provisional cost; never use closest alone."""
    if not isinstance(matches,list):
        raise ValueError("Footprint source did not return a list")
    inside=[b for b in matches if isinstance(b,dict) and b.get("inside") is True]
    result={"match_count":len(matches),"inside_count":len(inside), "match":"No mapped footprint",
            "building_id":None,"area":None,"height":None,"occupancy":None,"distance":None,
            "use":None,"rate":None,"floors":None,"floor_basis":None,"proposal":None}
    if len(inside)>1:
        return {**result,"match":"Multiple footprints at pin"}
    if not inside:
        return {**result,"match":"Nearby footprint only" if matches else "No mapped footprint"}
    chosen=inside[0]
    area=positive(chosen.get("area"))
    ident=chosen.get("building")
    if not area or ident is None or str(ident) in ("","None"):
        return {**result,"match":"Footprint attributes incomplete"}
    height=valid_height(chosen.get("height"))
    kind=str(chosen.get("kind") or "Unknown")
    use=use_for(kind)
    rate=positive(rates.get(use))
    floors=suggested_floors(height,use)
    floor_basis="Height-assisted story-count assumption, unverified" if floors else "One-floor scenario; actual stories unknown"
    floors=floors or 1
    proposal=round(area*floors*rate) if rate else None
    if proposal is not None and not (0<proposal<=1e12):
        proposal=None
    return {**result,"match":"One footprint contains pin; verify","building_id":str(ident),
            "area":area,"height":height,"occupancy":kind,"distance":chosen.get("distance"),
            "use":use if rate else None,"rate":rate,"floors":floors if rate else None,
            "floor_basis":floor_basis if rate else None,"proposal":proposal}


def inspect(row, whp, perimeters, building, use_for, rates):
    if not eligible(row):
        raise ValueError("Location must be resolved before local checks")
    y,x=point(row)
    result={"point":[y,x],"checked":datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "whp":UNAVAILABLE,"perimeters":UNAVAILABLE,"year":UNAVAILABLE,
            "footprint":{"match":UNAVAILABLE},"matches":[],"failures":[],"source_checked":{}}
    try:
        value=whp(y,x).get("WHP class")
        if value not in WHP_CLASSES.values():raise ValueError("Unexpected WHP")
        result["whp"]=value
        result["source_checked"]["whp"]=result["checked"]
    except Exception:
        result["failures"].append("USFS hazard")
    try:
        data=perimeters(y,x)
        if data.get("Mapped perimeters") not in (INTERSECTION,NO_INTERSECTION):
            raise ValueError("Unexpected perimeter response")
        result["perimeters"]=data["Mapped perimeters"]
        result["year"]=str(data.get("Latest perimeter year") or UNAVAILABLE)
        result["source_checked"]["perimeters"]=result["checked"]
    except Exception:
        result["failures"].append("NIFC perimeters")
    try:
        matches=building(y,x)
        result["footprint"]=candidate(matches,use_for,rates)
        result["source_checked"]["footprint"]=result["checked"]
        # Keep a bounded candidate list for individual review, without ever treating
        # a truncated list as complete when there are many matches.
        if len(matches)<=50:result["matches"]=matches
        else:
            result["footprint"]["match"]="Many footprints; review individual site"
            result["footprint"]["proposal"]=None
            result["failures"].append("Footprint candidates exceed review limit")
    except Exception:
        result["failures"].append("FEMA footprints")
    return result


def result_for(row, results):
    found=results.get(row["row"])
    if not eligible(row) or not found or found.get("point")!=list(point(row)):
        return None
    return found


def local_flag(result):
    return bool(result and (result["whp"] in ("High","Very high") or result["perimeters"]==INTERSECTION))


def next_rows(rows, results, retry=False, limit=BATCH_LIMIT):
    """Higher county context first on first pass; missing queries retry only on request."""
    if not isinstance(limit,int) or not 1<=limit<=BATCH_LIMIT:
        raise ValueError(f"Batch limit is {BATCH_LIMIT}")
    chosen=[]
    for row in rows:
        if not eligible(row):continue
        found=result_for(row,results)
        if (retry and found and found["failures"]) or (not retry and found is None):
            chosen.append(row)
    return sorted(chosen,key=lambda r:(r.get("rating") not in screen.HIGH_RATINGS,r["row"]))[:limit]


def run_batch(rows, results, fetch, *, retry=False, limit=BATCH_LIMIT, progress=None):
    """One bounded explicit batch. Reuse duplicate pins; no retries in the background.

    progress runs on the caller thread, allowing completed results to be saved
    in session state during execution. Existing successful records are retained.
    """
    targets=next_rows(rows,results,retry,limit)
    updated=dict(results)
    grouped={}
    for row in targets:grouped.setdefault(point(row),[]).append(row)
    cached={}
    if not retry:
        for row in rows:
            prior=result_for(row,results)
            if prior:cached[point(row)]=prior
    total=len(targets)
    done=0
    def accept(rows_at_point, outcome):
        nonlocal done
        for row in rows_at_point:
            current=outcome
            # A failed retry must not discard previously successful evidence.
            prior=result_for(row,results)
            if retry and prior:
                current=retain_success(prior,outcome)
            updated[row["row"]]=current
            done+=1
            if progress:progress(row["row"],current,done,total)

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        jobs={}
        for location, members in grouped.items():
            if location in cached:
                accept(members,cached[location])
            else:
                jobs[pool.submit(fetch,members[0])]=members
        for future in as_completed(jobs):
            members=jobs[future]
            try:
                outcome=future.result()
                if outcome.get("point")!=list(point(members[0])):raise ValueError("Point mismatch")
            except Exception:
                outcome={"point":list(point(members[0])),"checked":datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
                         "whp":UNAVAILABLE,"perimeters":UNAVAILABLE,"year":UNAVAILABLE,
                         "footprint":{"match":UNAVAILABLE},"matches":[],"failures":["Site lookup failed"]}
            accept(members,outcome)
    return updated


def retain_success(previous, newer):
    """Preserve prior successful readings when a later request fails, with timestamps."""
    result={**newer,"source_checked":dict(newer.get("source_checked",{}))}
    old_stamps=previous.get("source_checked",{})
    if newer["whp"]==UNAVAILABLE and previous["whp"]!=UNAVAILABLE:
        result["whp"]=previous["whp"]
        result["source_checked"]["whp"]=old_stamps.get("whp",previous["checked"])
    if newer["perimeters"]==UNAVAILABLE and previous["perimeters"]!=UNAVAILABLE:
        result["perimeters"]=previous["perimeters"]
        result["year"]=previous["year"]
        result["source_checked"]["perimeters"]=old_stamps.get("perimeters",previous["checked"])
    if newer["footprint"].get("match")==UNAVAILABLE and previous["footprint"].get("match")!=UNAVAILABLE:
        result["footprint"]=previous["footprint"]
        result["matches"]=previous["matches"]
        result["source_checked"]["footprint"]=old_stamps.get("footprint",previous["checked"])
    return result


def duplicate_points(rows):
    return Counter(point(r) for r in rows if eligible(r))


def priority(row, result, shared_pin=False):
    flags=[]
    if not eligible(row):return PRIORITIES[2],["Resolve location"]
    if shared_pin:flags.append("Shared pin; confirm distinct buildings")
    if "approximate" in row.get("coordinate_basis","").lower():flags.append("Approximate geocode; verify parcel")
    if result is None:flags.append("Local checks pending")
    elif result["failures"]:flags.extend(result["failures"])
    if result and result["footprint"].get("match")!="One footprint contains pin; verify":
        flags.append(result["footprint"].get("match",UNAVAILABLE))
    if not row.get("value"):flags.append("Building value not supplied")
    if result and result["footprint"].get("proposal"):flags.append("Provisional cost needs review")
    if row.get("rating")=="Unrated":flags.append("County rating unavailable")
    if local_flag(result): label=PRIORITIES[0]
    elif row.get("rating") in screen.HIGH_RATINGS:label=PRIORITIES[1]
    elif flags:label=PRIORITIES[2]
    else:label=PRIORITIES[3]
    return label,flags


def records(rows, results, example=False):
    dup=duplicate_points(rows)
    exported=[]
    for row in rows:
        found=result_for(row,results)
        label,flags=priority(row,found,eligible(row) and dup[point(row)]>1)
        f=found["footprint"] if found else {}
        base=screen.result_rows([row])[0]
        base.update({"Review priority":label,"Review flags":"; ".join(flags),
            "Local check status":("Partial / unavailable" if found["failures"] else "Queried") if found else ("Pending" if eligible(row) else "Location unresolved"),
            "Local checks UTC":found["checked"] if found else "",
            "WHP reading UTC":found.get("source_checked",{}).get("whp","") if found else "",
            "Perimeter reading UTC":found.get("source_checked",{}).get("perimeters","") if found else "",
            "Footprint reading UTC":found.get("source_checked",{}).get("footprint","") if found else "",
            "USFS WHP class (270 m)":found["whp"] if found else NO_CHECK,
            "NIFC historical perimeter":found["perimeters"] if found else NO_CHECK,
            "Latest mapped perimeter year":found["year"] if found else NO_CHECK,
            "Footprint match":f.get("match",NO_CHECK),"Footprints returned":f.get("match_count"),
            "Footprint ID":f.get("building_id"),"Footprint area (ft²)":f.get("area"),"Mapped height (m)":f.get("height"),
            "Mapped occupancy":f.get("occupancy"),"Assumed construction class":f.get("use"),
            "Assumed floors":f.get("floors"),"Floor assumption":f.get("floor_basis"),
            "Benchmark rate ($/ft²)":f.get("rate"),"Provisional construction scenario ($)":f.get("proposal"),
            "Provisional value status":"Unconfirmed; excluded from totals" if f.get("proposal") else "No proposal",
            "WHP source":WHP_SOURCE,"Perimeter source":PERIMETER_URL,"Footprint source":FOOTPRINT_SOURCE,
            "Rate source":COST_SOURCE,"Local screening limitations":LIMITATION,"Example portfolio":"Yes" if example else "No"})
        exported.append(base)
    return sorted(exported,key=lambda r:(PRIORITIES.index(r["Review priority"]),r["Row"]))


def summarize(rows, results):
    matched=[r for r in rows if eligible(r)]
    inspected=[result_for(r,results) for r in matched]
    found=[r for r in inspected if r is not None]
    return {"matched":len(matched),"checked":len(found),
            "hazards_returned":sum(r["whp"]!=UNAVAILABLE and r["perimeters"]!=UNAVAILABLE for r in found),
            "priority":sum(local_flag(r) for r in found),"partial":sum(bool(r["failures"]) for r in found),
            "proposals":sum(bool(r["footprint"].get("proposal")) for r in found),
            "pending":len(matched)-len(found)}


def attach(site, row, results):
    """Save provenance, never promote a hypothetical cost to an accepted input."""
    found=result_for(row,results)
    if not found:return site
    context={key:conditions.NOT_REQUESTED for key,_ in conditions.FIELDS}
    hazard_dates={found.get("source_checked",{}).get(k) for k in ("whp","perimeters")} - {None}
    context.update({"Checked":min(hazard_dates) if hazard_dates else found["checked"],"WHP class":found["whp"],
                    "Mapped perimeters":found["perimeters"],"Latest perimeter year":found["year"],
                    "Scope":"Bulk point evidence; other conditions not requested"})
    # Carry all returned candidate footprints only if the list is complete.
    failed=found["footprint"].get("match") in (UNAVAILABLE,"Many footprints; review individual site")
    pricing={"checked":found.get("source_checked",{}).get("footprint",found["checked"]),"matches":found["matches"],
             "failures":["matches"] if failed else [],"bulk_review_required":True}
    # Existing full condition snapshots and pricing records are not overwritten
    # on a repeat portfolio import. New bulk evidence remains independently dated.
    return {**site,"context":site["context"] if (site.get("context") or {}).get("Checked") and not site["context"].get("Scope") else context,
            "pricing":site["pricing"] if site.get("pricing") and not site["pricing"].get("bulk_review_required") else pricing,
            "bulk_analysis":{"checked":found["checked"],"source_checked":found.get("source_checked",{}),
                             "whp":found["whp"],"perimeters":found["perimeters"],"year":found["year"],
                             "footprint":found["footprint"],"failures":found["failures"],
                             "scope":"Local evidence and unconfirmed construction scenario"}}
