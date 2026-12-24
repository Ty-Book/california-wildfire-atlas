"""US wildfire context, county index and archived response stations."""
import os
import base64, calendar, io, lzma, sqlite3, math, html
from pathlib import Path
from datetime import datetime,timezone
import pandas as pd
import numpy as np
import pydeck as pdk
import shapely as sh
import requests
import streamlit as st
from ember_data import distance
from ember_metrics import compact_dollars
from us_registry import STATES,ROOT,index

BASE=Path(__file__).resolve().parent/"data"
FIRES="https://apps.fs.usda.gov/ArcX/rest/services/EDW/EDW_FireOccurrenceCurrentEdition_01/MapServer/0"
FEMA="https://services.arcgis.com/XG15cJAlne2vxtgt/arcgis/rest/services/National_Risk_Index_Counties/FeatureServer/0"
RATINGS=["Very High","Relatively High","Relatively Moderate","Relatively Low","Very Low"]
COLORS=dict(zip(RATINGS,["#ea5d48","#ef9851","#f4ca79","#49aa9e","#276c7b"]))

def read(name):
    raw=b"".join(p.read_bytes() for p in sorted(BASE.glob(f"us_{name}_*.txt")))
    return pd.read_csv(io.BytesIO(lzma.decompress(base64.b64decode(raw))),dtype={"GEOID":str})

@st.cache_resource
def geography():
    geo=read("map")
    shapes=sh.make_valid(sh.from_wkt(geo.outline.to_numpy()))
    return geo.GEOID.to_numpy(),sh.STRtree(shapes),shapes

@st.cache_data
def risk():
    from ember_updates import UPDATE, RISK_FIELDS, risk_overlay
    table=read("risk").set_index("GEOID")
    update=risk_overlay(UPDATE,table.index)
    if update:
        official=pd.DataFrame.from_dict(update["rows"],orient="index").reindex(table.index)
        for field in RISK_FIELDS:table[field]=official[field]
        table.attrs.update(nri_version=update["version"],nri_checked=update["checked"])
    return table

def risk_metadata(table=None):
    table=risk() if table is None else table
    v=table.attrs.get("nri_version")
    checked=table.attrs.get("nri_checked")
    return {"nri_version":v or "", "nri_checked":checked or "",
            "nri_vintage":f"FEMA release {v}; validated {checked}" if v and checked else "Original bundled snapshot; exact release not recorded"}

def county_metrics(fips):
    table=risk()
    county=table.loc[fips]
    return {"rating":county.WFIR_RISKR,"score":None if pd.isna(county.WFIR_RISKS) else float(county.WFIR_RISKS),**risk_metadata(table)}

@st.cache_data(ttl=3600,show_spinner=False)
def archive_for(y,x):
    from ember_updates import nearby_archive
    return nearby_archive(y,x)

@st.cache_data
def report_region(fips):
    from ember_report_stats import region_stats
    table=risk()
    return {**region_stats(table,fips),**risk_metadata(table)}

@st.cache_data
def stations():
    return read("stations")

def locate(y,x):
    ids,tree,_=geography()
    hit=tree.query(sh.Point(x,y),predicate="intersects")
    if not len(hit):raise ValueError("No US county matched. Verify the pin, especially near a coast or state border.")
    fips=ids[hit[0]]
    county=risk().loc[fips]
    return dict(fips=fips,state=county.STUSPS,county=county.NAME,place=county.NAMELSAD+", "+county.STUSPS,**county_metrics(fips))

def fire_points(y,x):
    features=[]
    for page in range(12):
        response=requests.get(FIRES+"/query",params=dict(geometry=f"{x},{y}",geometryType="esriGeometryPoint",inSR=4326,distance=8046.72,units="esriSRUnit_Meter",where="fire_year BETWEEN 1992 AND 2024",returnGeometry="false",outFields="fire_year,latitude,longitude,fire_name,fire_size,discovery_date",orderByFields="objectid",resultRecordCount=2000,resultOffset=2000*page,f="json"),timeout=(6,35))
        response.raise_for_status()
        result=response.json()
        features.extend(a["attributes"] for a in result["features"])
        if not result.get("exceededTransferLimit"):break
    else:raise ValueError("Too many records")
    out=[]
    for a in features:
        if distance(y,x,a["latitude"],a["longitude"])>5.001:continue
        stamp=a["discovery_date"]
        month=datetime.fromtimestamp(stamp/1000,timezone.utc).month if stamp else None
        out.append([a["latitude"],a["longitude"],a["fire_name"] or "Unnamed",a["fire_year"],month])
    return out

def local_summary(events,lat=None,lon=None):
    if events is None:return {"years":"—","local":"Unavailable","fires":"Unknown","latest":"Unknown","curve":[],"peak":"Unavailable"}
    years={e[3] for e in events}
    curve=[100*len({e[3] for e in events if e[4]==m})/33 for m in range(1,13)]
    from ember_report_stats import history_detail
    detail=history_detail([distance(lat,lon,e[0],e[1]) for e in events],[e[3] for e in events],2024) if lat is not None and lon is not None else {}
    return dict(years=len(years),local=f"{len(years)/33:.1%}",fires=len(events),latest=max(years) if years else "None",curve=curve,peak=calendar.month_abbr[int(np.argmax(curve))+1] if max(curve)>0 else "None",history_detail=detail)

def attach(site):
    try:
        events=fire_points(site["lat"],site["lon"])
    except (requests.RequestException,KeyError,ValueError,TypeError):
        events=None
    st.session_state["events_"+site["id"]]=events
    return {**site,"nearby":local_summary(events,site["lat"],site["lon"])}

def analyze(site,month):
    summary=site["nearby"]
    d=stations()
    miles=distance(site["lat"],site["lon"],d.lat,d.lon)
    i=miles.idxmin()
    curve=summary["curve"]
    return dict(**site,**summary,zone=site["rating"],station=d.loc[i,"name"],station_lat=float(d.lat[i]),station_lon=float(d.lon[i]),miles=float(miles.min()),index=month-1,month=calendar.month_name[month],risk=f"{curve[month-1]:.1f}%" if curve else "Unavailable",loss=site["value"]*site["damage"]/100,actions=[
    "Confirm the mapped location and adopted local wildfire hazard zone. The FEMA rating summarizes an entire county.",
    "Review roof edges, vents, vegetation and material storage with a local fire professional.",
    "Verify fire apparatus access, water supply and emergency communications with the responding agency."])

@st.cache_data
def counts():
    return pd.read_csv(BASE/"national_registry.csv",dtype={"FIPS":str})

@st.cache_data
def outlines():
    ids,_,shapes=geography()
    table=risk()
    out=[]
    for code,geom in zip(ids,shapes):
        row=table.loc[code]
        state=row.STUSPS
        polys=sh.get_parts(geom.simplify(.045))
        for poly in polys:
            if poly.geom_type!="Polygon" or poly.area<.001:continue
            pts=sh.get_coordinates(poly)
            lon,lat=pts.T
            if state=="AK":
                x=94+(np.where(lon>0,lon-360,lon)+151)*3.0
                y=495-(lat-62)*5.2
            elif state=="HI":
                x=252+(lon+157)*9
                y=522-(lat-20)*10
            else:
                theta=np.radians(lon+96)*.603
                rho=np.sqrt(1.349-.0-1.206*np.sin(np.radians(lat)))/.603
                x=486+1030*rho*np.sin(theta)
                y=1030*rho*np.cos(theta)-1048
            path="M"+" ".join(f"{a:.1f},{b:.1f}" for a,b in zip(x,y))+"Z"
            out.append((state,path,code))
    return out

def usa_map(selected):
    table=risk()
    parts=[]
    for state,path,code in outlines():
        r=table.loc[code]
        color=COLORS.get(r.WFIR_RISKR,"#65727d")
        if selected and state!=selected:color="#273a44"
        parts.append(f'<path d="{path}" fill="{color}" stroke="#0e222e" stroke-width=".36"><title>{html.escape(r.NAMELSAD)}, {state} · {r.WFIR_RISKR}</title></path>')
    st.markdown('<svg viewBox="-15 -70 1050 660" width="100%" style="max-height:490px;background:#10202a;border-radius:14px">'+"".join(parts)+'</svg>',unsafe_allow_html=True)
    st.markdown("　".join(f'<span style="color:{v}">●</span> {k}' for k,v in COLORS.items())+"　● Unrated",unsafe_allow_html=True)
    st.caption("Hover for county ratings. Alaska and Hawaii shown as insets. Small areas are easier to find in the table.")

def dashboard(banner,cards,button):
    table=risk()
    records=counts()
    banner("Commercial wildfire screening","Prioritize property acquisitions, review county exposure and manage your portfolio across the United States.","EmberAtlas   /   50 states + Washington, DC")
    names=table.groupby("STUSPS").STATE_NAME.first().to_dict()
    a,b,c,d=st.columns([2,1.3,1,1],vertical_alignment="bottom")
    state=a.selectbox("Geography",[""]+sorted(names,key=names.get),format_func=lambda s:names.get(s,"United States"),key="usa_selection")
    if state:
        table=table[table.STUSPS==state]
        records=records[records.State==state]
    with b:button("Screen portfolio","Acquisition screening",primary=True)
    with c:button("Analyze property","Property analysis")
    with d:
        def ca_history():
            st.session_state.page="Risk explorer"
            st.session_state.risk_scope="California history"
        st.button("California history",width="stretch",on_click=ca_history)
    total=table.WFIR_EALT.sum(min_count=1)
    buildings=table.WFIR_EALB.sum(min_count=1)
    cards(("Registry records",f"{records.records.sum():,}","EPA facility IDs"),("County areas",f"{len(table):,}","Including equivalents"),("Higher risk",f"{table.WFIR_RISKR.isin(RATINGS[:2]).sum():,}","Top two FEMA classes"),("Annual wildfire loss",compact_dollars(total),"FEMA modeled total · Buildings "+compact_dollars(buildings)))
    usa_map(state)
    st.caption(risk_metadata()["nri_vintage"])
    st.caption("FEMA National Risk Index · Wildfire risk scores are relative scores, not property burn probabilities. Expected annual loss is the sum of the FEMA modeled county amounts for the selected geography (building and other consequence categories); it is not a current-year observed loss or the loss of the listed businesses.")
    if not st.session_state.uid or st.session_state.get("is_admin"):
        if st.button("Browse facility records",type="primary"):
            st.session_state.facility_state=state or "CA"
            st.session_state.page="Business prospects"
            st.session_state.which_db="National registry"
            st.rerun()
    st.subheader("County risk table")
    table=table.copy()
    valid=records[records.FIPS.str[:2].isin(table.index.str[:2])]
    table["Registrations"]=valid.groupby("FIPS").records.sum().reindex(table.index)
    out=table[["STATE_NAME","NAMELSAD","Registrations","WFIR_RISKR","WFIR_RISKS","WFIR_EALB","WFIR_EALT"]].rename(columns=dict(STATE_NAME="State",NAMELSAD="County area",WFIR_RISKR="Wildfire rating",WFIR_RISKS="Score / 100",WFIR_EALB="Annual building loss ($)",WFIR_EALT="Annual total loss ($)")).sort_values("Score / 100",ascending=False)
    st.dataframe(out,hide_index=True,width="stretch")
    st.download_button("Export county data",out.to_csv(index=False),"county-exposure.csv","text/csv")
    st.caption("County totals exclude unmatched registry codes. Source snapshots and coverage vary. FEMA scores and the California history model measure different things.")
    st.markdown(f"[FEMA National Risk Index]({FEMA}) · [EPA facility registry](https://www.epa.gov/frs/epa-frs-facilities-state-single-file-csv-download) · [USFS fire history]({FIRES})")

def directory(banner,cards,select_site,goto):
    banner("National facility search","Filter registered locations by state, county, name or industry. Open a record to analyze the site.","EPA Facility Registry   /   United States")
    st.caption("EPA records can include public, regulated and former facilities. Multiple sites may belong to one company. Verify the location and operating status before contacting a business.")
    codes=risk()
    names=codes.groupby("STUSPS").STATE_NAME.first().to_dict()
    records=counts()
    a,b=st.columns([1,2])
    full=os.getenv("EMBER_US_DATABASE","")
    unified=bool(full and Path(full).is_file())
    options=sorted(names,key=names.get)
    if unified:
        names["US"]="All states"
        options.insert(0,"US")
    state=a.selectbox("State",options,format_func=names.get,key="facility_state")
    sub=codes if state=="US" else codes[codes.STUSPS==state]
    county=b.selectbox("County or equivalent",[""]+sorted(sub.index,key=sub.NAMELSAD.get),format_func=lambda k:sub.loc[k,"NAMELSAD"]+", "+sub.loc[k,"STUSPS"] if k else "All counties",key="county"+state)
    a,b,c=st.columns([2,1,2])
    term=a.text_input("Facility, city or EPA ID",max_chars=100).strip()
    sector=b.text_input("NAICS prefix",max_chars=6,placeholder="e.g. 31").strip()
    levels=c.multiselect("County wildfire rating",RATINGS,placeholder="All ratings")
    available=records.records.sum() if state=="US" else records[records.State==state].records.sum()
    st.caption(f"{names[state]} · {available:,} registry records in the index. "+("Offline database connected." if unified else "The first search builds a local state database from EPA. Large states can take a minute."))
    if not (unified or county or term or sector or levels or st.session_state.get("loaded_"+state) or (ROOT/(state+".sqlite")).exists()):
        if not st.button("Load "+names[state],type="primary"):return
    try:
        with st.spinner("Opening the EPA state database…"):
            path=Path(full) if unified else index(state)
            st.session_state["loaded_"+state]=True
    except Exception:
        st.warning("EPA state file could not be loaded. Retry later or use the offline database. The national county index is still available.")
        return
    filters=["1=1"]
    params=[]
    if unified and state!="US":
        filters.append("State=?")
        params.append(state)
    if county:
        filters.append("FIPS=?")
        params.append(county)
    if term:
        filters.append("(instr(upper(Facility),upper(?))>0 OR instr(upper(City),upper(?))>0 OR ID=?)")
        params.extend([term]*3)
    if sector:
        if not sector.isdigit():
            st.warning("Use a numeric NAICS prefix.")
            return
        filters.append("(','||replace(replace(NAICS,' ',''),';',',')||',') LIKE ?")
        params.append("%,"+sector+"%")
    if levels:
        keys=sub[sub.WFIR_RISKR.isin(levels)].index.tolist()
        if not keys:
            st.info("No matching counties.")
            return
        filters.append("FIPS IN ("+",".join("?" for _ in keys)+")")
        params+=keys
    where=" AND ".join(filters)
    with sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True) as db:
        count,located=db.execute("SELECT count(*),count(lat) FROM facilities WHERE "+where,params).fetchone()
        if not count:
            st.info("No matches. Clear a filter or try another state.")
            return
        cards(("Matching sites",f"{count:,}","All records"),("With coordinates",f"{located:,}","Eligible for mapping"),("Without coordinates",f"{count-located:,}","Directory only"))
        batch=2500
        page=st.number_input("Results page",1,math.ceil(count/batch),1,key=f"page{state}{hash(tuple(params))}",help="Up to 2,500 records per page.")
        frame=pd.read_sql_query("SELECT * FROM facilities WHERE "+where+" ORDER BY rowid LIMIT ? OFFSET ?",db,params=params+[batch,(page-1)*batch])
    frame["Rating"]=frame.FIPS.map(sub.WFIR_RISKR).fillna("Unmatched")
    frame["Score"]=frame.FIPS.map(sub.WFIR_RISKS)
    frame["County area"]=frame.FIPS.map(sub.NAMELSAD).fillna("Unmatched")
    pins=frame.dropna(subset=["lat","lon"]).copy()
    if not pins.empty:
        pins["label"]=pins.apply(lambda r:f"{r.Facility}\n{r.City}, {r.State} · {r['County area']}\nWildfire · {r.Rating}"+(f" · {r.Score:.1f}/100" if pd.notna(r.Score) else ""),axis=1)
        pins["color"]=pins.Rating.map(lambda r:list(bytes.fromhex(COLORS.get(r,"#8e9eb0")[1:])))
        pins["x"]=pins.lon
        pins["y"]=pins.lat
        order=pins.groupby(["lat","lon"]).cumcount()
        pins.x+=np.sqrt(order)*.00018*np.cos(2.4*order)
        pins.y+=np.sqrt(order)*.00018*np.sin(2.4*order)
        span=max(pins.x.max()-pins.x.min(),1.6*(pins.y.max()-pins.y.min()),.02)
        view=pdk.ViewState(latitude=(pins.y.max()+pins.y.min())/2,longitude=(pins.x.max()+pins.x.min())/2,zoom=float(np.clip(np.log2(355/span),1,13)))
        layer=pdk.Layer("ScatterplotLayer",pins[["x","y","label","color"]],get_position=["x","y"],get_fill_color="color",get_radius=35,radius_min_pixels=4,radius_max_pixels=10,pickable=True,auto_highlight=True)
        st.pydeck_chart(pdk.Deck(layers=[layer],initial_view_state=view,map_style=pdk.map_styles.DARK,tooltip={"text":"{label}"}),height=430)
        st.caption("Hover to inspect this page. Warm colors indicate higher FEMA county risk, cool colors lower risk and gray missing ratings. Shared pins are offset. Scores are not burn probabilities.")
    st.caption(f"Showing {len(frame):,} of {count:,} records. Choose a row with coordinates to open a property.")
    cols=["Facility","City","State","County area","Rating","Score","NAICS","ID","lat","lon"]
    result=st.dataframe(frame[cols],hide_index=True,width="stretch",on_select="rerun",selection_mode="single-row",key=f"epa_{state}_{page}_{hash(tuple(params))}")
    if result.selection.rows:
        chosen=frame.iloc[result.selection.rows[0]]
        if pd.isna(chosen.lat):st.info("No map coordinates. Search the verified address in Property analysis.")
        elif st.button("Analyze selected site",type="primary"):
            select_site(chosen.Facility,chosen.lat,chosen.lon)
            if st.session_state.get("active"):
                goto("Property analysis")
                st.rerun()
            else:st.warning("Outside mapped boundaries. Check the address.")
    safe=frame[cols].copy()
    for key in safe.select_dtypes(exclude="number").columns:
        safe[key]=safe[key].map(lambda x:"'"+x if isinstance(x,str) and x.lstrip().startswith(("=","+","-","@")) else x)
    st.download_button("Export current page",safe.to_csv(index=False).encode("utf-8-sig"),f"{state}-facilities-{page}.csv","text/csv")

