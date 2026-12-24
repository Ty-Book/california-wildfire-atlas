"""Transparent report calculations; no network calls or parcel risk predictions."""
from math import isfinite
from calendar import month_abbr
from ember_conditions import context_values, readings_summary
from ember_screen import HIGH_RATINGS, normalize_rating

def number(value, maximum=1e15):
    try:
        v=float(value)
        return v if not isinstance(value,bool) and isfinite(v) and 0 <= v <= maximum else None
    except (ValueError,TypeError,OverflowError):
        return None

def money(value):
    value=number(value, maximum=1e18)
    return "Unavailable" if value is None else f"${value:,.0f}"

def percent(n,d):
    return f"{100*n/d:.1f}%" if d else "Unavailable"

def property_stats(p):
    value=number(p.get("value")) or None
    damage=number(p.get("damage"),100)
    selected=value*damage/100 if value is not None and damage is not None else None
    levels=sorted({10,25,50,100}|({damage} if damage is not None else set()))
    raw=p.get("curve") or []
    curve=[number(v,100) for v in raw]
    if len(curve)!=12 or any(v is None for v in curve):curve=[]
    max_month=max(curve) if curve else None
    peaks=", ".join(month_abbr[i+1] for i,v in enumerate(curve) if v==max_month) if max_month else ("None recorded" if curve else "Unavailable")
    years=33 if p.get("nearby") else 50
    records=number(p.get("fires"))
    active_years=number(p.get("years"),years)
    return dict(value=value,damage=damage,selected=selected,scenarios=[(d,value*d/100 if value is not None else None) for d in levels],
                curve=curve,peak=peaks,peak_pct=max_month,record_rate=records/years if records is not None else None,
                quiet_years=years-active_years if active_years is not None else None,
                years=years,records=records,active_years=active_years)

def continuity(inputs):
    inputs=inputs or {}
    revenue=number(inputs.get("daily_revenue"))
    days=number(inputs.get("closure_days"),3650)
    extra=number(inputs.get("daily_extra_cost"))
    return {"revenue":revenue,"days":days,"extra":extra,
            "gross_revenue":revenue*days if revenue is not None and days is not None else None,
            "extra_cost":extra*days if extra is not None and days is not None else None}

def region_stats(table,fips):
    """Existing FEMA NRI fields only. Missing values never become zero."""
    if fips is None or fips not in table.index:return {}
    row=table.loc[fips]
    if getattr(row,"ndim",1)!=1:return {}
    state=row.get("STUSPS")
    def totals(group,field):
        if field not in group:return (None,0)
        vals=[v for x in group[field] if (v:=number(x)) is not None]
        return (sum(vals) if vals else None,len(vals))
    out={"fips":str(fips),"state":state,
         "county_total":number(row.get("WFIR_EALT")),"county_buildings":number(row.get("WFIR_EALB"))}
    for scope,group in [("state",table[table["STUSPS"]==state]),("national",table)]:
        out[scope+"_count"]=len(group)
        for key,field in [("total","WFIR_EALT"),("buildings","WFIR_EALB")]:
            out[scope+"_"+key],out[scope+"_"+key+"_coverage"]=totals(group,field)
    return out

def evidence_actions(p):
    ctx=context_values(p)
    status=readings_summary(p)
    bulk=p.get("bulk_analysis") or {}
    actions=[]
    if p.get("rounded") or not p.get("location_resolved",True):
        actions.append(("Immediate","Real estate / GIS","Confirm the exact street address, parcel boundary and intended structure before using any pin-based result."))
    if ctx["WHP class"] in ("High","Very high") or ctx["Zone"] in ("High","Very High") or ctx["Mapped perimeters"]=="Mapped intersection found" or bulk.get("whp") in ("High","Very high") or bulk.get("perimeters")=="Mapped intersection found":
        actions.append(("Priority","Facilities / fire specialist","Review local mapped hazard evidence and commission a qualified site assessment; document ember entry, vegetation, roof and access conditions."))
    if status["available"]<status["applicable"] or normalize_rating(p.get("rating"))=="Unrated":
        actions.append(("Before reliance","Risk / GIS","Fill missing or out-of-coverage data using local official maps and current observations. Verify dates and the mapped pin."))
    actions += [("Before renewal / acquisition","Finance / insurance","Confirm building replacement costs, contents, interruption coverage, deductibles, exclusions and limits with a broker or qualified appraiser."),
                ("Before fire season","Operations / facilities","Document evacuation, staff communications, alternate operations, access and water supply with responding agencies."),
                ("Routine review","Facilities / contractor","Inspect roof edges, vents, combustible storage and vegetation; agree mitigation scope and completion dates with qualified professionals.")]
    return actions

def portfolio_stats(rows):
    priced=[r for r in rows if (number(r.get("value")) or 0)>0]
    value=sum(number(r["value"]) for r in priced) if priced else None
    high=[r for r in rows if r.get("rating") in HIGH_RATINGS]
    local=[r for r in rows if r.get("whp") in ("High","Very high") or r.get("bulk_whp") in ("High","Very high") or r.get("perimeters")=="Mapped intersection found" or r.get("bulk_perimeters")=="Mapped intersection found"]
    local_checked=[r for r in rows if r.get("whp") in ("Very low","Low","Moderate","High","Very high","Nonburnable (mapped)","Water (mapped)") or r.get("bulk_whp") in ("Very low","Low","Moderate","High","Very high","Nonburnable (mapped)","Water (mapped)") or r.get("perimeters") in ("No mapped intersection","Mapped intersection found") or r.get("bulk_perimeters") in ("No mapped intersection","Mapped intersection found")]
    def group_value(group):
        vals=[v for r in group if (v:=number(r.get("value"))) and v>0]
        return sum(vals) if vals else None
    groups={}
    for r in rows:
        # Unknown state stays separate; do not infer state from arbitrary text.
        state=r.get("state") or "Unknown"
        g=groups.setdefault(state,{"count":0,"higher":0,"priced":0,"value":None})
        g["count"]+=1
        g["higher"]+=r.get("rating") in HIGH_RATINGS
        if (v:=number(r.get("value"))) and v>0:
            g["priced"]+=1
            g["value"]=(g["value"] or 0)+v
    top=sorted(priced,key=lambda r:float(r["value"]),reverse=True)[:5]
    return {"priced":len(priced),"total":value,"high_value":group_value(high),
            "local_value":group_value(local),"local_count":len(local),"local_checked":len(local_checked),
            "top":top,"top_value":group_value(top),"groups":groups,
            "open":sum(r.get("stage")!="Reviewed" for r in rows),
            "checks_complete":sum(r.get("checks")==4 for r in rows)}


def history_detail(distances, years, last_year):
    """Extra counts from the same fetched/mapped records, not additional fire sources."""
    if distances is None or years is None:return {}
    pairs=[]
    for distance,year in zip(distances,years):
        d,y=number(distance,5.01),number(year,last_year)
        if d is not None:pairs.append((d,y))
    recent=[y for d,y in pairs if y is not None]
    return {"within_1":sum(d<=1 for d,y in pairs),"within_3":sum(d<=3 for d,y in pairs),
            "nearest":min((d for d,y in pairs),default=None),
            "latest_decade":sum(y>=last_year-9 for y in recent),"dated_count":len(recent),
            "last_year":last_year}
