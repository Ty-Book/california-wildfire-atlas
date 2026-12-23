"""Screening estimates. Never use land-inclusive sale prices as construction costs."""
import math
import os
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date
import requests
from shapely.geometry import Point, shape
from shapely.affinity import scale
import streamlit as st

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
    result=requests.get(FOOTPRINTS+"/query",params=dict(geometry=f"{x},{y}",geometryType="esriGeometryPoint",inSR=4326,distance=50,units="esriSRUnit_Meter",outFields="BUILD_ID,OCC_CLS,PRIM_OCC,SQFEET,PROP_ADDR",outSR=4326,f="geojson"),timeout=(4,14)).json()
    matches=[]
    for f in result["features"]:
        a=f["properties"]
        area=round(a.get("SQFEET") or 0)
        if not area or not f.get("geometry"):continue
        geom=shape(f["geometry"])
        dist=scale(geom,xfact=111320*math.cos(math.radians(y)),yfact=111320,origin=p).distance(p)
        if dist>50:continue
        kind=a.get("PRIM_OCC") or a.get("OCC_CLS") or "Unknown"
        matches.append(dict(area=area,kind=kind,building=str(a.get("BUILD_ID")),address=a.get("PROP_ADDR") or "",distance=round(dist,1),inside=geom.covers(p),center=[geom.representative_point().y,geom.representative_point().x]))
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
    data={"checked":date.today().isoformat(),"matches":[],"failures":[]}
    with ThreadPoolExecutor(3) as pool:
        jobs={"matches":pool.submit(building,y,x)}
        if site["county"]=="Los Angeles":jobs["sale"]=pool.submit(sale,y,x)
        if site.get("matched") and os.getenv("RENTCAST_API_KEY"):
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
    v=site.get("valuation",{})
    key="price_"+site["id"]
    if site.get("rounded"):st.warning("This registration pin is rounded. Use a verified street address for automatic pricing.")
    if not site.get("rounded") and st.button("Refresh building and sale records",key=key+"refresh"):
        with st.spinner("Looking up building and sales data…"):
            site["pricing"]=lookup(site)
        st.session_state.active=site
        for k in list(st.session_state):
            if k.startswith(key+"_"):del st.session_state[k]
        v={"manual":v.get("manual",bool(site["value"] and not v))}
    data=site.get("pricing",{})
    rec=data.get("record") or {}
    sale_info=rec if rec.get("price") else data.get("sale") or {}
    if data.get("failures"):
        st.caption("Unavailable sources · "+", ".join({"matches":"FEMA footprints","sale":"county sales","record":"property records","market":"market estimate"}[i] for i in data["failures"]))
    avm=data.get("market") or {}
    if avm:
        st.metric("Residential market estimate",f"${avm['price']:,}")
        st.caption(f"RentCast · ${avm['priceRangeLow']:,} to ${avm['priceRangeHigh']:,} · {data['checked']}. Includes the property as a whole and is excluded from fire loss.")
    if sale_info:
        st.metric("Last recorded property sale",f"${sale_info['price']:,}")
        st.text(f"{sale_info['source']} · {sale_info['date']} · {sale_info['address']}")
        st.caption("This historical transaction may include land. It is excluded from building damage calculations. Verify the address.")
    matches=data.get("matches",[])
    if rec.get("area"):
        matches=[dict(area=rec["area"],kind=rec["kind"],building="Record",address=rec["address"],inside=True,distance=0)]+matches
    if not sale_info:st.caption("No verified sale price available for this point.")
    if matches:
        def fmt(b):
            where="Recorded floor area" if b["building"]=="Record" else ("At pin" if b["inside"] else f"{b['distance']:.0f} m away")
            return f"{where} · {b['kind']} · {b['area']:,} ft² · {b['address'] or b['building']}"
        idx=next((i for i,m in enumerate(matches) if m["building"]==v.get("building")),0)
        chosen=st.selectbox("Building match",matches,index=idx,format_func=fmt,key=key+"_building")
    else:
        chosen=dict(area=0,kind="",building="Manual",inside=True)
        st.info("No mapped structure available. Enter the planned or measured area and select a use to calculate a value.")
    ident=chosen["building"]
    prefix=key+"_"+ident
    same=ident==v.get("building")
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
    a,b,c=st.columns([2,1,2])
    area=a.number_input("Area per floor (ft²)" if ident!="Record" else "Total floor area (ft²)",min_value=0,value=int(v["area"] if same else chosen["area"]),step=100,key=prefix+"area")
    floors=b.number_input("Floors",1,200,int(v["floors"] if same else 1),disabled=ident=="Record",key=prefix+"floors")
    rate=c.number_input("Construction cost ($/ft²)",min_value=0.,value=float(v["rate"] if same and v.get("use")==use else RATES.get(use,0)),step=5.,key=prefix+use+"rate")
    auto=calculate(area,floors,rate)
    manual=st.checkbox("Use my own building value",value=v.get("manual",bool(site["value"] and not v)),key=key+"_manual")
    value=auto
    if manual:
        value=st.number_input("Building value (USD)",min_value=0,value=int(site["value"] or auto),step=10000,key=key+"_override")
    if not manual and auto and (not chosen["inside"] or sum(t["inside"] for t in matches if t["building"]!="Record")>1):
        if not st.checkbox("I confirm this is the intended footprint",value=same and bool(v.get("confirmed")),key=prefix+"ok"):
            st.info(f"Preliminary estimate · ${auto:,}. Confirm the match to apply it.")
            value=0
    basis="User-provided" if manual else ("ICC Feb 2025" if rate==RATES.get(use) else "Custom rate")
    if auto and not manual:st.caption(f"{area*floors:,} ft² × ${rate:,.2f}/ft² = ${auto:,} · Screening calculation")
    st.metric("Building value for damage scenarios",f"${value:,}" if value else "Awaiting inputs")
    st.caption(f"[FEMA USA Structures]({FOOTPRINTS}) · [ICC February 2025 valuation schedule]({REFERENCE}) · One floor assumed for footprints. Permit benchmarks exclude land and do not represent local quotes, market appraisals or insurance limits. Verify area, stories and cost before use.")
    site["valuation"]=dict(use=use,rate=rate,area=area,floors=floors,building=ident,manual=manual,basis=basis,confirmed=bool(value and not manual),sale=sale_info.get("price"),sale_date=sale_info.get("date"),market=avm.get("price"),checked=data.get("checked"))
    return value
