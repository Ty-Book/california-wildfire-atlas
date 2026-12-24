"""Point checks and local NOAA history. No account or address is transmitted."""
import csv, gzip, io, json, re
from datetime import datetime, timezone
from urllib.request import urlopen, Request
from urllib.parse import urlencode
import streamlit as st
import pydeck as pdk
import pandas as pd
import ember_updates as u
from hazards import HAZARDS

NFHL="https://hazards.fema.gov/arcgis/rest/services/public/NFHL/MapServer/28/query"
QUAKE="https://earthquake.usgs.gov/fdsnws/event/1/query"
SHAKE="https://earthquake.usgs.gov/ws/designmaps/asce7-22.json"
NWS="https://api.weather.gov/alerts/active"
STORMS="https://www.ncei.noaa.gov/pub/data/swdi/stormevents/csvfiles/"
TRACK="https://www.ncei.noaa.gov/data/international-best-track-archive-for-climate-stewardship-ibtracs/v04r01/access/csv/ibtracs.{}.list.v04r01.csv"

def read(url,limit=16000000):
    with urlopen(Request(url,headers={"User-Agent":"HazardScope github.com/Ty-Book/california-wildfire-atlas"}),timeout=50) as r:
        data=r.read(limit+1)
    if len(data)>limit:raise ValueError("Oversize response")
    return data

def point(source,y,x):
    args={NFHL:dict(geometry=f"{x},{y}",geometryType="esriGeometryPoint",inSR=4326,outFields="FLD_ZONE,ZONE_SUBTY,SFHA_TF",returnGeometry="false",f="json"),
          QUAKE:dict(format="geojson",latitude=y,longitude=x,maxradiuskm=50,minmagnitude=3,starttime="2020-01-01",eventtype="earthquake"),
          SHAKE:dict(latitude=y,longitude=x,riskCategory="II",siteClass="D",title="Screen"),
          NWS:dict(point=f"{y},{x}")}
    url=source+"?"+urlencode(args[source],safe="," if source==NWS else "")
    d=json.loads(read(url))
    if d.get("error") or d.get("exceededTransferLimit") or d.get("pagination",{}).get("next"):
        raise ValueError("Partial response")
    if source==SHAKE:
        v=d["response"]["data"]["pgam"]
        if u.num(v) is None:raise ValueError()
        return [{"Modeled PGAM (g)":v}]
    results=[]
    for feature in d["features"]:
        if source==NFHL:
            a=feature["attributes"]
            results.append({"Zone":a["FLD_ZONE"],"Subtype":a.get("ZONE_SUBTY"),"Special flood hazard flag":a.get("SFHA_TF")})
            continue
        a=feature["properties"]
        if source==NWS:
            results.append({k:a.get(k) for k in ("event","severity","headline","effective","expires","instruction")})
        else:
            lon,lat,depth=feature["geometry"]["coordinates"]
            results.append(dict(lat=lat,lon=lon,date=u.stamp_ms(a["time"]),magnitude=a["mag"],depth_km=depth,miles=u.miles(y,x,lat,lon),kind="Earthquake"))
    return results

def coords(a,b):
    return u.num(a,-90,90),u.num(b,-180,180)

def storm_rows(blob):
    with gzip.open(io.BytesIO(blob),"rt",encoding="cp1252",errors="replace") as stream:
        for r in csv.DictReader(stream):
            kind=r["EVENT_TYPE"]
            if kind not in ("Hail","Tornado","Thunderstorm Wind","High Wind","Flash Flood","Flood"):continue
            lat,lon=coords(r["BEGIN_LAT"],r["BEGIN_LON"])
            if None in (lat,lon):continue
            yield dict(kind=kind,date=r["BEGIN_DATE_TIME"],lat=lat,lon=lon,event=r["EVENT_ID"],
                       hail_inches=u.num(r["MAGNITUDE"]) if kind=="Hail" else None,
                       tornado_rating=r["TOR_F_SCALE"],length_mi=u.num(r["TOR_LENGTH"]),
                       wind_kt=u.num(r["MAGNITUDE"]) if "Wind" in kind else None,
                       end_lat=u.num(r["END_LAT"],-90,90),end_lon=u.num(r["END_LON"],-180,180))

def track_rows(blob):
    for r in csv.DictReader(io.TextIOWrapper(io.BytesIO(blob),encoding="utf-8-sig")):
        if not r["SEASON"].isdigit() or int(r["SEASON"])<2000 or r["TRACK_TYPE"].strip()!="main":continue
        lat,lon=coords(r["LAT"],r["LON"])
        if None in (lat,lon):continue
        yield dict(kind="Cyclone",date=r["ISO_TIME"],lat=lat,lon=lon,storm=r["SID"],name=r["NAME"],
                   peak_kt=u.num(r["USA_WIND"]),radii=[u.num(r["USA_R64_"+q]) for q in ("NE","SE","SW","NW")])

@st.cache_data(ttl=86400,max_entries=3,show_spinner=False)
def history(key):
    if isinstance(key,int):
        files=re.findall(r"StormEvents_details-ftp_v1\.0_d"+str(key)+r"_c\d{8}\.csv\.gz",read(STORMS).decode())
        url=STORMS+max(files)
        records=list(storm_rows(read(url,50000000)))
    else:
        url=TRACK.format(key)
        records=list(track_rows(read(url,180000000)))
    if not records:raise ValueError()
    return records,url,u.utc_now()

def nearby(records,y,x,radius):
    for r in records:
        if abs(y-r["lat"])>radius/68:continue
        distance=u.miles(y,x,r["lat"],r["lon"])
        if distance>radius:continue
        item=dict(r,miles=distance)
        if "radii" in item:
            east=(x-r["lon"])%360<180
            quadrant=(0 if east else 3) if y>=r["lat"] else (1 if east else 2)
            nm=item.pop("radii")[quadrant]
            item["R64_nm"]=nm
            item["inside_64kt_sector"]=None if nm is None else distance<=nm*1.150779
        yield item

def plot(rows,y,x):
    lines=[]
    last={}
    for r in rows:
        pos=[r["lon"],r["lat"]]
        if "storm" in r:
            prior=last.get(r["storm"])
            if prior and 0<(datetime.fromisoformat(r["date"])-datetime.fromisoformat(prior["date"])).total_seconds()<=21600:
                lines.append(dict(a=[prior["lon"],prior["lat"]],b=pos,kind=r["name"]))
            last[r["storm"]]=r
        elif r["kind"]=="Tornado" and None not in (r["end_lon"],r["end_lat"]):
            lines.append(dict(a=pos,b=[r["end_lon"],r["end_lat"]],kind="Tornado"))
    layers=[pdk.Layer("LineLayer",lines,get_source_position="a",get_target_position="b",get_color=[255,135,50],get_width=2,pickable=True)]
    for points,color in [(rows,[0,130,167]),([dict(lat=y,lon=x,kind="Site")],[220,45,60])]:
        layers.append(pdk.Layer("ScatterplotLayer",points,get_position="[lon,lat]",get_fill_color=color,get_radius=200,radius_min_pixels=5,pickable=True))
    st.pydeck_chart(pdk.Deck(layers=layers,initial_view_state=pdk.ViewState(latitude=y,longitude=x,zoom=7),tooltip={"text":"{kind}"}))
    st.caption("Red site · blue reported positions · orange straight track segments. Distances use reported points, not track edges.")

@st.fragment(run_every=600)
def alerts(y,x):
    st.write("NWS active alerts · refresh every 10 minutes while connected")
    try:
        rows=point(NWS,y,x)
        st.caption("Checked "+u.utc_now()+" · Supplemental only. Follow official alerts and local instructions.")
        if rows:st.dataframe(rows,hide_index=True)
        else:st.write("No active NWS matches returned. Other hazards may exist.")
    except Exception:st.warning("NWS unavailable. Check weather.gov directly.")

ACTIONS=[
"Review avalanche terrain and access routes with a local specialist.",
"Check surge evacuation zones and elevation of critical systems.",
"Review freeze protection and backup heating.",
"Review water supply continuity and restrictions.",
"Request seismic review of equipment anchorage and structural vulnerabilities.",
"Review roof impact resistance and outdoor equipment protection.",
"Review cooling redundancy and worker heat plans.",
"Review wind-rated openings, roof connections and surge plans.",
"Review backup power and tree exposure along service lines.",
"Request a slope stability and drainage assessment.",
"Review lightning protection and surge suppression.",
"Check drainage capacity, flood elevations and backflow protection.",
"Review roof uplift resistance and secure outdoor equipment.",
"Confirm designated shelter capacity and warning procedures.",
"Confirm local inundation zones and evacuation routes.",
"Review ash filtration and equipment shutdown plans.",
"Review vegetation clearance and ember-resistant vents.",
"Review roof snow loads and winter access plans."]

def render(sites):
    st.subheader("Site evidence and storm tracks")
    st.caption("Planning prompts for professional review · see ready.gov for official guidance.")
    st.dataframe([{"Hazard":name,"Review":action} for name,action in zip(HAZARDS.values(),ACTIONS,strict=True)],hide_index=True)
    if not sites:
        st.info("Save a property to check local hazards.")
        return
    i=st.selectbox("Site",range(len(sites)),format_func=lambda i:sites[i]["name"],key="evidence_site")
    y,x=round(float(sites[i]["lat"]),4),round(float(sites[i]["lon"]),4)
    st.caption(f"Pin {y}, {x}. Verify approximate locations before use.")
    if st.checkbox("Share this rounded pin with FEMA, USGS and NWS for checks, and display map tiles",key=f"consent_{y}_{x}"):
        alerts(y,x)
        if st.button("Check flood zones and earthquakes"):
            for source,label in [(NFHL,"FEMA flood zone at pin · T = special flood hazard area · verify official map"),
                                 (SHAKE,"USGS ASCE 7-22 modeled shaking · assumed site class D and category II, screening only"),
                                 (QUAKE,"USGS earthquakes M3+ within 50 km since January 2020")]:
                st.markdown(f"[{label}]({source})")
                try:
                    rows=point(source,y,x)
                    st.caption("Checked "+u.utc_now())
                    if rows:
                        st.dataframe(rows,hide_index=True)
                        if source==QUAKE:plot(rows,y,x)
                    else:st.info("No matches returned. Coverage may be incomplete.")
                except Exception:st.warning("Source unavailable or incomplete.")
        key=st.selectbox("NOAA archive",list(range(datetime.now(timezone.utc).year,1995,-1))+["NA","EP","WP"],
                         format_func=lambda k:f"Storm Events · {k}" if isinstance(k,int) else "IBTrACS since 2000 · "+{"NA":"North Atlantic","EP":"Eastern Pacific","WP":"Western Pacific"}[k])
        radius=st.slider("Search radius (miles)",5,200,50)
        if st.button("Load NOAA history"):
            try:
                records,url,stamp=history(key)
                rows=list(nearby(records,y,x,radius))
                st.caption(f"{len(rows)} matching positions · retrieved {stamp} · {url}")
                st.caption("Storm Events uses geocoded starts only, with local times. Recent years may be incomplete. Cyclone tracks use UTC positions. Peak winds are storm-wide. R64 compares the pin with reported quadrant radii in nautical miles, not measured site winds. Blank means unknown.")
                if rows:
                    kinds=sorted({r["kind"] for r in rows})
                    st.write({k:sum(r["kind"]==k for r in rows) for k in kinds})
                    plot(rows,y,x)
                    st.dataframe(pd.DataFrame(rows).sort_values("miles"),hide_index=True)
            except Exception:st.warning("Archive unavailable or incomplete. Try another year or basin.")
