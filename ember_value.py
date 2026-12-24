"""Screening estimates. Never use land-inclusive sale prices as construction costs."""
import math
import hashlib
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date
import requests
from shapely.geometry import Point, shape
from shapely.affinity import scale
import streamlit as st
import ember_nsi as nsi
from ember_cost import valid_height, suggested_floors
from ember_data import retrieve

FOOTPRINTS="https://services2.arcgis.com/FiaPA4ga0iQKduv3/arcgis/rest/services/USA_Structures_View/FeatureServer/0"
SALES="https://assessor.gis.lacounty.gov/assessor/rest/services/PAIS/pais_sales_parcels/MapServer/0"
REFERENCE="https://www.bozemanmt.gov/home/showpublisheddocument/15215/639173980337800000"
# ICC February 2025 permit valuation schedule. Representative classes only.
RATES={"Office (B, IIB)":265.76,"Retail (M, IIB)":175.31,"Home (R-3, VB)":169.09,
       "Apartments (R-2, VA)":160.82,"Warehouse (S-1, IIB)":128.89,
       "Industrial (F-1, IIB)":140.89,"Hotel (R-1, IIB)":249.16,
       "Restaurant (A-2, IIB)":242.65,"School (E, IIB)":252.74}
CUSTOM="Other / local quote"
def use_for(text):
    text=text.lower()
    for pattern,i in [('lodging|hotel|motel',6),('restaurant|dining',7),('multi.family|apartment|duplex|multi family',3),('single.family|residential|dwelling',2),('warehouse|storage',4),('manufactur|industr|factory',5),('retail|mercantile|store',1),('education|school',8),('office|professional|financial|business service',0)]:
        if re.search(pattern,text):
            return list(RATES)[i]
    return CUSTOM

def building(y,x):
    p=Point(x,y)
    result=retrieve(FOOTPRINTS+"/query",dict(geometry=f"{x},{y}",geometryType="esriGeometryPoint",inSR=4326,distance=50,units="esriSRUnit_Meter",outFields="BUILD_ID,OCC_CLS,PRIM_OCC,SQFEET,PROP_ADDR,HEIGHT,IMAGE_DATE,SOURCE",outSR=4326,f="geojson"))
    matches=[]
    for f in result["features"]:
        a=f["properties"]
        raw_area=nsi.positive(a.get("SQFEET"))
        if not raw_area or not f.get("geometry"):continue
        area=round(raw_area)
        geom=shape(f["geometry"])
        dist=scale(geom,xfact=111320*math.cos(math.radians(y)),yfact=111320,origin=p).distance(p)
        if dist>50:continue
        kind=a.get("PRIM_OCC") or a.get("OCC_CLS") or "Unknown"
        matches.append(dict(area=area,kind=kind,building=str(a.get("BUILD_ID")),address=a.get("PROP_ADDR") or "",distance=round(dist,1),inside=geom.covers(p),center=[geom.representative_point().y,geom.representative_point().x],height=valid_height(a.get("HEIGHT")),imagery_date=a.get("IMAGE_DATE"),source=a.get("SOURCE") or "FEMA USA Structures"))
    return sorted(matches,key=lambda b:(not b["inside"],b["distance"]))

def sale(y,x):
    features=requests.get(SALES+"/query",params=dict(geometry=f"{x},{y}",geometryType="esriGeometryPoint",inSR=4326,returnGeometry="false",outFields="SAADDR,FORMATTED_SALEDATE,SALEPRICE",f="json"),timeout=(4,12)).json()["features"]
    if len(features)==1:
        a=features[0]["attributes"]
        if (a.get("SALEPRICE") or 0)>0:
            return dict(price=int(a["SALEPRICE"]),date=str(a.get("FORMATTED_SALEDATE") or "Date unavailable"),address=a.get("SAADDR") or "",source="LA County Assessor")

def property_record(address,y,x,state):
    data=requests.get("https://api.rentcast.io/v1/properties",params={"address":address,"limit":2},headers={"X-Api-Key":os.environ["RENTCAST_API_KEY"]},timeout=(4,12))
    data.raise_for_status()
    items=data.json()
    if len(items)!=1:return
    a=items[0]
    if a.get("state")!=state or math.hypot((a["latitude"]-y)*111320,(a["longitude"]-x)*111320*math.cos(math.radians(y)))>100:return
    return dict(area=int(a.get("squareFootage") or 0),kind=a.get("propertyType") or "",address=a.get("formattedAddress") or address,price=int(a.get("lastSalePrice") or 0),date=str(a.get("lastSaleDate") or "Undated")[:10],source="RentCast")

def market(address,y,x,state):
    r=requests.get("https://api.rentcast.io/v1/avm/value",params={"address":address},headers={"X-Api-Key":os.environ["RENTCAST_API_KEY"]},timeout=(4,12))
    r.raise_for_status()
    d=r.json()
    subject=d["subjectProperty"]
    if subject.get("state")!=state or math.hypot((subject["latitude"]-y)*111320,(subject["longitude"]-x)*111320*math.cos(math.radians(y)))>100:
        return None
    return {key:int(d[key]) for key in ("price","priceRangeLow","priceRangeHigh")}

def lookup(site):
    y,x=site["lat"],site["lon"]
    data={"checked":date.today().isoformat(),"matches":[],"nsi":[],"failures":[]}
    with ThreadPoolExecutor(4) as pool:
        jobs={"matches":pool.submit(building,y,x),"nsi":pool.submit(nsi.lookup,y,x,retrieve)}
        if site.get("state","CA")=="CA" and site["county"]=="Los Angeles":jobs["sale"]=pool.submit(sale,y,x)
        if site.get("matched") and os.getenv("RENTCAST_API_KEY") and os.getenv("RENTCAST_ENABLE_PAID_LOOKUPS")=="yes":
            jobs["record"]=pool.submit(property_record,site["name"],y,x,site.get("state","CA"))
            if os.getenv("RENTCAST_AVM")=="yes":
                jobs["market"]=pool.submit(market,site["name"],y,x,site.get("state","CA"))
        for key,f in jobs.items():
            try:data[key]=f.result()
            except Exception:data["failures"].append(key)
    return data

def calculate(area,floors,rate):
    return int(round(area*floors*rate)) if min(area,floors,rate)>0 else 0

def editor(site):
    v=site.get("valuation") or {}
    key="price_"+site["id"]
    if site.get("rounded"):st.warning("This registration pin is rounded. Use a verified street address for automatic pricing.")
    if not site.get("rounded") and st.button("Refresh building and valuation sources",key=key+"refresh"):
        with st.spinner("Looking up public structure and replacement cost data…"):
            site["pricing"]=lookup(site)
        st.session_state.active=site
        for k in list(st.session_state):
            if k.startswith(key+"_"):del st.session_state[k]
    data=site.get("pricing",{})
    rec=data.get("record") or {}
    sale_info=rec if rec.get("price") else data.get("sale") or {}
    if data.get("failures"):
        st.caption("Unavailable sources · "+", ".join({"matches":"FEMA footprints","sale":"county sales","record":"property records","market":"market estimate","nsi":"USACE modeled structure inventory"}.get(i,i) for i in data["failures"]))
    avm=data.get("market") or {}
    if avm:
        st.metric("Residential market estimate",f"${avm['price']:,}")
        st.caption(f"RentCast · ${avm['priceRangeLow']:,} to ${avm['priceRangeHigh']:,} · {data['checked']}. Includes the property as a whole and is excluded from fire loss.")
    if sale_info:
        st.metric("Last recorded property sale",f"${sale_info['price']:,}")
        st.text(f"{sale_info['source']} · {sale_info['date']} · {sale_info['address']}")
        st.caption("This historical transaction may include land. It is excluded from building damage calculations. Verify the address.")
    # A nearby modeled point is a candidate, never automatically a match.
    candidates=data.get("nsi") or []
    prior=v.get("nsi_candidate")
    if prior and not any(c["id"]==prior.get("id") for c in candidates):
        candidates=[*candidates,prior]
        st.caption("A previously reviewed NSI record is retained from the saved property; it was not returned in the latest lookup.")
    selected=None
    use_nsi_area=False
    if not site.get("rounded") and candidates:
        st.markdown("**National structure inventory · modeled building attributes**")
        st.caption("USACE public inventory · candidates within 50 m of the pin. Model records may be misplaced or inaccurate. Verify the intended building before applying any estimate.")
        options=[None]+candidates
        def nsi_fmt(c):
            if c is None:return "Choose a modeled building"
            full=f" · full replacement ${c['full']:,.0f}" if c.get("full") else " · full replacement not supplied"
            area=f" · {c['area']:,.0f} ft²" if c.get("area") else ""
            return f"{c['distance']:.1f} m · {c['occupancy']} · ID {c['id']}{area}{full}"
        idx=next((i for i,c in enumerate(options) if c and c["id"]==v.get("nsi_id")),0)
        selected=st.selectbox("Modeled structure candidate",options,index=idx,format_func=nsi_fmt,key=key+"_nsi_candidate")
        if selected:
            ident=selected["id"]
            fingerprint=hashlib.sha256(json.dumps(selected,sort_keys=True).encode()).hexdigest()[:16]
            prior_confirmed=bool(v.get("nsi_confirmed") and prior==selected)
            st.caption(f"Model point: {selected['lat']:.5f}, {selected['lon']:.5f} · [Inspect satellite map](https://www.google.com/maps/@{selected['lat']:.6f},{selected['lon']:.6f},20z/data=!3m1!1e3)")
            a,b,c=st.columns(3)
            a.metric("Modeled floor area",f"{selected['area']:,.0f} ft²" if selected.get("area") else "Unavailable")
            b.metric("Modeled stories",f"{selected['stories']:g}" if selected.get("stories") else "Unavailable")
            c.metric("Full replacement cost",f"${selected['full']:,.0f}" if selected.get("full") else "Unavailable")
            if selected.get("depreciated"):
                st.caption(f"Depreciated structural estimate: ${selected['depreciated']:,.0f} (not used as full replacement cost).")
            confirmed=st.checkbox("I have checked that this is the intended modeled structure",value=prior_confirmed,key=key+"_nsi_confirm_"+ident+fingerprint)
            methods=["Do not apply modeled estimates"]
            if selected.get("full"):methods.append("Apply modeled full replacement cost")
            if selected.get("area"):methods.append("Use modeled floor area with construction rate")
            previous={"nsi_fullrep":"Apply modeled full replacement cost","nsi_area":"Use modeled floor area with construction rate"}.get(v.get("method"))
            method=st.radio("Use this structure for pricing",methods,index=methods.index(previous) if confirmed and prior_confirmed and previous in methods else 0,key=key+"_nsi_method_"+ident+fingerprint,disabled=not confirmed)
            if confirmed and method=="Apply modeled full replacement cost":
                amount=nsi.confirmed_value(selected,confirmed)
                if amount:
                    st.metric("Building value for damage scenarios",f"${amount:,}")
                    st.caption(f"[USACE NSI methodology]({nsi.DOC}) · Modeled full structural replacement cost; excludes land and contents. The 2026 schema describes August 2025 prices; individual records and release should be independently verified. Not a market value or appraisal.")
                    site["valuation"]=dict(method="nsi_fullrep",manual=True,basis="USACE NSI modeled full replacement",
                        nsi_id=ident,nsi_candidate=selected,nsi_area=selected.get("area"),nsi_distance=selected["distance"],
                        nsi_confirmed=True,nsi_fullrep=amount,checked=data.get("checked") or v.get("checked"),
                        sale=sale_info.get("price"),sale_date=sale_info.get("date"),market=avm.get("price"))
                    return amount
            use_nsi_area=confirmed and method=="Use modeled floor area with construction rate"
        st.caption(f"[USACE methodology]({nsi.DOC}) · [Public data API]({nsi.API_DOC}). Not verified property records, sale prices, or insurance limits. No match does not mean no building.")
    elif not site.get("rounded") and data.get("checked") and "nsi" in data and "nsi" not in data.get("failures",[]):
        st.caption("No USACE modeled structure candidate within 50 m. Existing building estimates remain available.")
    elif not site.get("rounded") and "nsi" not in data:
        st.caption("Refresh building and valuation sources to request national structure inventory data.")
    matches=data.get("matches",[])
    if rec.get("area"):
        matches=[dict(area=rec["area"],kind=rec["kind"],building="Record",address=rec["address"],inside=True,distance=0)]+matches
    if not sale_info:st.caption("No verified sale price available for this point.")
    if use_nsi_area:
        kinds={"RES":"","COM":"","IND":"industrial","AGR":"agriculture","GOV":"government","EDU":"school","REL":"religious"}
        chosen=dict(area=round(selected["area"]),kind=kinds.get(selected["category"],""),building="NSI "+selected["id"],address="",inside=True,distance=selected["distance"])
    elif matches:
        def fmt(b):
            where="Recorded floor area" if b["building"]=="Record" else ("At pin" if b["inside"] else f"{b['distance']:.0f} m away")
            height=f" · {b['height']:.1f} m high" if b.get("height") else ""
            return f"{where} · {b['kind']} · {b['area']:,} ft²{height} · {b['address'] or b['building']}"
        idx=next((i for i,m in enumerate(matches) if m["building"]==v.get("building")),0)
        chosen=st.selectbox("Building match",matches,index=idx,format_func=fmt,key=key+"_building")
    else:
        chosen=dict(area=0,kind="",building="Manual",inside=True)
        st.info("No mapped structure available. Enter the planned or measured area and select a use to calculate a value.")
    ident=chosen["building"]
    prefix=key+"_"+ident
    same=ident==v.get("building") and all(k in v for k in ("area","floors","rate"))
    total_area=ident=="Record" or use_nsi_area
    default=v.get("use") if same else use_for(chosen["kind"])
    choices=list(RATES)+[CUSTOM]
    if default not in choices:default=CUSTOM
    if "center" in chosen:
        y,x=chosen["center"]
        st.caption(f"Footprint reference point · {y:.5f}, {x:.5f} · [Inspect satellite map](https://www.google.com/maps/@{y:.6f},{x:.6f},20z/data=!3m1!1e3)")
    if not chosen["inside"]:
        st.warning("The pin falls outside the selected footprint. Confirm this nearby building before using the estimate.")
    use=st.selectbox("Building use and assumed construction class",choices,index=choices.index(default),key=prefix+"use")
    if use==CUSTOM:st.caption("Choose a building type above to load a reference rate, or enter a local construction quote.")
    height=chosen.get("height") if not total_area else None
    suggestion=suggested_floors(height,use)
    if height:
        st.caption(f"FEMA mapped height: {height:.1f} m · Footprint record {ident}. Height is not verified story count.")
        if suggestion is not None:st.caption(f"Screening floor-count suggestion: {suggestion} · Based on an assumed floor-to-floor height for the selected building use. Adjust and confirm actual stories.")
        else:st.caption("No story-count suggestion for this occupancy; tall single-story buildings are common. Enter the actual number of stories.")
    a,b,c=st.columns([2,1,2])
    area=a.number_input("Area per floor (ft²)" if not total_area else "Total floor area (ft²)",min_value=0,value=int(v["area"] if same else chosen["area"]),step=100,key=prefix+"area")
    floors=b.number_input("Floors",1,200,1 if total_area else int(v["floors"] if same else suggestion or 1),disabled=total_area,key=prefix+"floors")
    rate=c.number_input("Construction cost ($/ft²)",min_value=0.,value=float(v["rate"] if same and v.get("use")==use else RATES.get(use,0)),step=5.,key=prefix+use+"rate")
    auto=calculate(area,floors,rate)
    manual=st.checkbox("Use my own building value",value=False if use_nsi_area or v.get("method")=="nsi_fullrep" else v.get("manual",bool(site["value"] and not v)),key=(prefix+"_manual" if use_nsi_area else key+"_manual"))
    value=auto
    if manual:
        value=st.number_input("Building value (USD)",min_value=0,value=int(site["value"] or auto),step=10000,key=key+"_override")
    if not use_nsi_area and not manual and auto and (not chosen["inside"] or sum(t["inside"] for t in matches if t["building"]!="Record")>1 or (data.get("bulk_review_required") and ident!="Manual")):
        if not st.checkbox("I confirm this is the intended footprint",value=same and bool(v.get("confirmed")),key=prefix+"ok"):
            st.info(f"Preliminary estimate · ${auto:,}. Confirm the match to apply it.")
            value=0
    if not manual and auto and not total_area and height and not st.checkbox("I confirm the floor count for this screening estimate",value=bool(same and v.get("floor_confirmed")),key=prefix+"_floor_confirm"):
        st.info(f"Preliminary construction estimate · ${auto:,}. Review the floor count before applying.")
        value=0
    basis="User-provided" if manual else ("ICC Feb 2025" if rate==RATES.get(use) else "Custom rate")
    if not manual and not total_area and ident!="Manual":basis="FEMA footprint × "+basis
    if site.get("demo") and manual:basis="Illustrative demo assumption"
    if use_nsi_area and not manual:basis=("USACE NSI modeled floor area × " if area==round(selected["area"]) else "User-adjusted NSI floor area × ")+basis
    if auto and not manual:st.caption(f"{area*floors:,} ft² × ${rate:,.2f}/ft² = ${auto:,} · Screening calculation")
    st.metric("Building value for damage scenarios",f"${value:,}" if value else "Awaiting inputs")
    st.caption(f"[FEMA USA Structures]({FOOTPRINTS}) · [ICC February 2025 valuation schedule]({REFERENCE}) · Footprint area multiplied by selected story count; mapped height may inform a screening suggestion. Permit benchmarks exclude land and do not represent local quotes, market appraisals or insurance limits. Verify area, stories and cost before use.")
    site["valuation"]=dict(use=use,rate=rate,area=area,floors=floors,building=ident,manual=manual,basis=basis,confirmed=bool(value and not manual),sale=sale_info.get("price"),sale_date=sale_info.get("date"),market=avm.get("price"),checked=data.get("checked"),height_m=height,floor_confirmed=bool(value and not manual and height),footprint_source=chosen.get("source"),footprint_image_date=chosen.get("imagery_date"))
    if use_nsi_area and not manual:
        site["valuation"].update(method="nsi_area",nsi_id=selected["id"],nsi_candidate=selected,nsi_confirmed=True,nsi_area=selected["area"],nsi_distance=selected["distance"])
    return value

