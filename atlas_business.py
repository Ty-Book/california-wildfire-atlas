from __future__ import annotations

import calendar
import json
import sqlite3
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import pydeck as pdk
import streamlit as st


APP_DIR = Path(__file__).resolve().parent
DB_PATH = APP_DIR / "data" / "california_wildfires_1976_2025.sqlite"
COUNTY_GEOJSON_PATH = APP_DIR / "data" / "california_counties.geojson"

@st.cache_data(show_spinner="Opening the bundled California fire database…")
def load_data(db_path: str, db_mtime: float) -> tuple[pd.DataFrame, dict[str, str]]:
    del db_mtime  # cache invalidates when the file changes
    with sqlite3.connect(db_path) as conn:
        frame = pd.read_sql_query("SELECT * FROM fires ORDER BY year, fire_name", conn)
        metadata = dict(conn.execute("SELECT key, value FROM metadata").fetchall())
    frame["alarm_date"] = pd.to_datetime(frame["alarm_date"], errors="coerce")
    frame["containment_date"] = pd.to_datetime(frame["containment_date"], errors="coerce")
    frame["acres"] = pd.to_numeric(frame["acres"], errors="coerce")
    frame["year"] = pd.to_numeric(frame["year"], errors="coerce").astype("Int64")
    frame["month"] = frame["alarm_date"].dt.month
    frame["season"] = frame["month"].map({
        12: "Winter", 1: "Winter", 2: "Winter",
        3: "Spring", 4: "Spring", 5: "Spring",
        6: "Summer", 7: "Summer", 8: "Summer",
        9: "Fall", 10: "Fall", 11: "Fall",
    }).fillna("Date unavailable")
    frame["fire_name"] = frame["fire_name"].fillna("Unnamed fire")
    frame["cause"] = frame["cause"].fillna("Unknown / Unidentified")
    frame["agency"] = frame["agency"].fillna("Unknown agency")
    return frame, metadata


@st.cache_data(show_spinner="Building the county-by-month risk history…")
def make_monthly_risk(fire_records: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, float]]:
    """Smoothed, recency-weighted historical recurrence by county and calendar month."""
    usable = fire_records.dropna(subset=["county", "year", "month"]).copy()
    usable["year"] = usable["year"].astype(int)
    usable["month"] = usable["month"].astype(int)
    observed_first_year, last_year = int(fire_records["year"].min()), int(fire_records["year"].max())
    first_year = max(observed_first_year, last_year - 49)
    usable = usable[usable["year"].between(first_year, last_year)]
    years = list(range(first_year, last_year + 1))
    counties = sorted(fire_records["county"].dropna().unique().tolist())
    event_rows = usable[["county", "year", "month"]].drop_duplicates()
    event_sets = {
        (str(county), int(month)): set(group["year"].astype(int))
        for (county, month), group in event_rows.groupby(["county", "month"])
    }
    event_lookup = {(str(r.county), int(r.year), int(r.month)) for r in event_rows.itertuples(index=False)}
    recent_start = max(first_year, last_year - 9)
    recent_years = list(range(recent_start, last_year + 1))
    old_years = list(range(first_year, recent_start))
    records = []
    state_rate_by_month = {}
    for month in range(1, 13):
        state_rate_by_month[month] = sum(
            1 for county in counties for year in years if (county, year, month) in event_lookup
        ) / max(1, len(counties) * len(years))
    prior_strength = 2.0
    for county in counties:
        for month in range(1, 13):
            observed_years = event_sets.get((county, month), set())
            long_hits = len(observed_years)
            recent_hits = sum(year in observed_years for year in recent_years)
            old_hits = sum(year in observed_years for year in old_years)
            global_prior = state_rate_by_month[month]
            long_rate = (long_hits + prior_strength * global_prior) / (len(years) + prior_strength)
            recent_rate = (recent_hits + prior_strength * global_prior) / (len(recent_years) + prior_strength)
            older_rate = (old_hits + prior_strength * global_prior) / (max(1, len(old_years)) + prior_strength)
            projected = 0.65 * long_rate + 0.35 * recent_rate
            records.append({
                "county": county,
                "month": month,
                "risk_pct": 100 * projected,
                "long_term_pct": 100 * long_rate,
                "recent_pct": 100 * recent_rate,
                "trend_pp": 100 * (recent_rate - older_rate),
                "years_with_record": long_hits,
                "recent_years_with_record": recent_hits,
                "records_in_month": int(((usable["county"] == county) & (usable["month"] == month)).sum()),
            })
    risk = pd.DataFrame(records)
    backtest = backtest_monthly_risk(event_lookup, counties, first_year, last_year)
    return risk, backtest


def backtest_monthly_risk(event_lookup, counties, first_year: int, last_year: int) -> dict[str, float]:
    test_years = list(range(max(first_year + 10, last_year - 4), last_year + 1))
    model_errors, baseline_errors = [], []
    for test_year in test_years:
        train_years = list(range(first_year, test_year))
        recency_years = list(range(max(first_year, test_year - 10), test_year))
        for month in range(1, 13):
            events = {
                county: {year for year in train_years if (county, year, month) in event_lookup}
                for county in counties
            }
            statewide = sum(len(year_set) for year_set in events.values()) / max(1, len(counties) * len(train_years))
            for county in counties:
                old_window = [year for year in train_years if year not in recency_years]
                long_hits = len(events[county])
                recent_hits = sum(year in events[county] for year in recency_years)
                old_hits = sum(year in events[county] for year in old_window)
                p_long = (long_hits + 2 * statewide) / (len(train_years) + 2)
                p_recent = (recent_hits + 2 * statewide) / (len(recency_years) + 2)
                p_model = 0.65 * p_long + 0.35 * p_recent
                actual = int((county, test_year, month) in event_lookup)
                model_errors.append((p_model - actual) ** 2)
                baseline_errors.append((statewide - actual) ** 2)
    model_brier = float(np.mean(model_errors)) if model_errors else float("nan")
    baseline_brier = float(np.mean(baseline_errors)) if baseline_errors else float("nan")
    improvement = 100 * (baseline_brier - model_brier) / baseline_brier if baseline_brier > 0 else float("nan")
    return {
        "model_brier": model_brier,
        "baseline_brier": baseline_brier,
        "improvement_pct": improvement,
        "test_years": len(test_years),
    }


import io, base64, lzma
SNAP="https://services1.arcgis.com/RLQu0rK7h4kbsBq5/arcgis/rest/services/snap_retailer_location_data/FeatureServer/0"
SRA="https://services8.arcgis.com/A76GjgcBUTTcwFGS/ArcGIS/rest/services/FHSZSRA_FeatureLayer/FeatureServer/0"
ZONE="https://services2.arcgis.com/jeEP9c9zZoQQwtck/ArcGIS/rest/services/FHSZ_LRA_2025/FeatureServer/0"

@st.cache_data(show_spinner=False)
def load_sites():
    def read(name):
        raw=(APP_DIR/"data"/name).read_bytes()
        return pd.read_csv(io.BytesIO(lzma.decompress(base64.b64decode(raw))),index_col="Account")
    la=read("la_businesses.csv.xz.b64")
    la["Stage"]="Registered business"
    la["Record"]="https://data.lacity.org/d/6rrh-rzua"
    la["Evidence"]=ZONE
    la["Notes"]="Registration only. Verify occupancy."
    ca=read("ca_sites.xz.b64")
    snap=ca.index.str.startswith("SNAP-")
    abc=ca.index.str.startswith("ABC-")
    ca.loc[snap,"Stage"]="Retailer"
    ca.loc[snap,"Record"]=SNAP
    ca.loc[abc,"Stage"]="Licensed store"
    ca.loc[abc,"Record"]="https://www.abc.ca.gov/licensing/licensing-reports/"
    ca.loc[abc,"Notes"]="Approximate location at the Markleeville General Store historical marker."
    ca["Evidence"]=ca.Layer.map({"sra":SRA,"zone":ZONE})
    ca.loc[~(abc|snap),"Hazard"]=np.nan
    return la.combine_first(ca)

@st.cache_data(show_spinner=False)
def county_at(x,y):
    def inside(ring):
        return sum((a[1]>y)!=(b[1]>y) and x<(b[0]-a[0])*(y-a[1])/(b[1]-a[1])+a[0] for a,b in zip(ring,ring[1:]))%2
    for feature in json.loads(COUNTY_GEOJSON_PATH.read_text())["features"]:
        geom=feature["geometry"]
        polys=geom["coordinates"]
        if geom["type"]=="Polygon":
            polys=[polys]
        if any(inside(p[0]) and not any(inside(r) for r in p[1:]) for p in polys):
            return feature["properties"]["NAME"].removesuffix(" County")
    return ""

def draw_map(df,month):
    pins=df[["Company","County","lat","lon","Hazard"]].copy()
    group=pins.groupby(["lat","lon"]).cumcount()
    radius=np.sqrt(group)*0.00022
    pins["lat"]+=radius*np.sin(group*2.4)
    pins["lon"]+=radius*np.cos(group*2.4)*1.24
    pins["risk"]=df["County risk %"].map(lambda x:f"{x:.1f}%" if pd.notna(x) else "Unavailable")
    pins["near"]=df.FireYears.map(lambda x:f"{x*2:.0f}% ({x:.0f}/50 years)" if pd.notna(x) else "Unavailable")
    pins["color"]=pins.Hazard.map(lambda h:{"Very High":[243,71,69],"High":[255,149,44],"Moderate":[246,206,87]}.get(h,[143,167,185]))
    pins=pins.sort_values("Hazard")
    span=max(pins.lon.max()-pins.lon.min(),1.6*(pins.lat.max()-pins.lat.min()),.012)
    view=pdk.ViewState(latitude=(pins.lat.min()+pins.lat.max())/2,longitude=(pins.lon.min()+pins.lon.max())/2,zoom=float(np.clip(np.log2(445/span),3,14)))
    layer=pdk.Layer("ScatterplotLayer",pins,get_position=["lon","lat"],get_fill_color="color",get_radius=16,radius_min_pixels=3,radius_max_pixels=8,pickable=True,auto_highlight=True,opacity=0.84)
    tooltip={"text":"{Company}\n{County} County · {Hazard}\n"+calendar.month_name[month]+" county risk: {risk}\nNearby fire history: {near}","style":{"backgroundColor":"#101d29","color":"white","fontSize":"14px"}}
    st.pydeck_chart(pdk.Deck(layers=[layer],initial_view_state=view,map_style=pdk.map_styles.DARK,tooltip=tooltip),height=570)


def render():
    st.title("Business prospects")
    st.caption("California · 58 counties · December 2026 snapshot")
    st.write("Explore existing sites and development proposals. Confirm the operator, current permit status and parcel boundaries before outreach. Hazard describes the landscape, not the probability of a loss.")

    CEQA = "https://ceqanet.lci.ca.gov/"
    columns = ["Company", "Site", "Stage", "Hazard", "lat", "lon", "Record", "Evidence", "Notes"]
    rows = [
        ["Bremer Family Winery", "Napa · winery", "Existing", "Very High", 38.550675, -122.470008, CEQA+"2026040089", "https://files.ceqanet.lci.ca.gov/332044-1/attachment/2Whs3Bqw6GVZFb8ACW_0XDqIZCBB1_XC0VHj49n93-izZMkM_TbDuC-h3aboDGrbhtm2gcibIQJzqgvJ0#page=19", "Existing winery with a permit modification request."],
        ["Diamond Creek Vineyards", "Napa · winery", "Existing", "High", 38.565654, -122.581951, CEQA+"2025120440", "https://files.ceqanet.lci.ca.gov/326694-1/attachment/rrclXOXe5PNHRA-bxdnujcGJQo9B03f14B3P5ar2noFkTdfBB-_rltuI6m5BmsVifpK-NFvJltpAMHzH0#page=25", "Winery rated High in county review. Part of parcel rated Very High."],
        ["V22 Investments, LLC", "Riverside · Elsinore Heights", "Development", "Very High", 33.685447, -117.326358, CEQA+"2026020574", "https://files.ceqanet.lci.ca.gov/329983-1/attachment/tMCtqSPPkBuVGn5x6y-GPuaT7EJXA2g3zZcJXncHjC-40d20b83J0gZuLeWGtvhSSos75m8o2rFXddyL0#page=2", "Applicant for warehouse project with data center alternative. Tenant unknown."],
        ["Lotusland Investment", "Lake · Guenoc Valley", "Development", "Very High", 38.733278, -122.523778, "https://lotuslandinvestment.com/the-guenoc-valley-project-moves-into-development/", "https://oag.ca.gov/news/press-releases/attorney-general-becerra-files-motion-intervene-lawsuit-challenging-development", "Developer reports entitlements. Historical designation covers much of project area. CEQA 2019049134."],
    ]
    ZONE = "https://services2.arcgis.com/jeEP9c9zZoQQwtck/ArcGIS/rest/services/FHSZ_LRA_2025/FeatureServer/0"

    def fetch(url, params):
        request = Request(url+"?"+urlencode(params), headers={"User-Agent":"CaliforniaWildfireAtlas/1.0"})
        with urlopen(request, timeout=12) as response:
            return json.load(response)

    @st.cache_data(ttl=86400, max_entries=5000)
    def hazard(lat, lon):
        response = fetch(ZONE+"/query", dict(geometry=f"{lon},{lat}", geometryType="esriGeometryPoint",
            inSR=4326, spatialRel="esriSpatialRelIntersects", outFields="FHSZ_Description",
            returnGeometry="false", f="json"))
        values = [str(f["attributes"]["FHSZ_Description"]).lower() for f in response["features"]]
        for level in ("Very High", "High", "Moderate"):
            if any(level.lower() in value for value in values):
                return level
        return "Unresolved"

    @st.cache_data(ttl=86400, max_entries=100)
    def nearby(lat, lon):
        query = f"""[out:json][timeout:10];nwr(around:1500,{lat},{lon})["name"]["office"~"company|industrial"]->.offices;
        (.offices; nwr(around:1500,{lat},{lon})["name"]["shop"];
        nwr(around:1500,{lat},{lon})["name"]["tourism"="hotel"];
        nwr(around:1500,{lat},{lon})["name"]["craft"="winery"];);out center 20;"""
        try:
            return fetch("https://overpass-api.de/api/interpreter", {"data":query})["elements"]
        except (OSError, ValueError, KeyError):
            return fetch("https://overpass.kumi.systems/api/interpreter", {"data":query})["elements"]

    with st.expander("Find additional business locations"):
        st.write("Search a 1.5 km radius around a California point for up to 20 named shops, hotels, wineries and offices. Results use mapped names and approximate centers. Operating status is unverified.")
        st.caption("Search coordinates go to Overpass and site coordinates to ArcGIS. Only the 2025 local responsibility layer is checked. Unresolved includes state lands and missing coverage. Check local adopted maps.")
        st.markdown("[© OpenStreetMap contributors · ODbL](https://www.openstreetmap.org/copyright) · [Zone layer]("+ZONE+")")
        with st.form("area"):
            a,b = st.columns(2)
            lat = a.number_input("Latitude",32.5,42.0,34.036,format="%.5f")
            lon = b.number_input("Longitude",-124.5,-114.1,-118.685,format="%.5f")
            run = st.form_submit_button("Screen nearby businesses")
        if run:
            st.session_state["found"] = []
            try:
                sites = nearby(lat,lon)
                progress = st.progress(0)
                for i,item in enumerate(sites):
                    progress.progress((i+1)/len(sites))
                    point = item.get("center",item)
                    y,x = point["lat"],point["lon"]
                    link = f"https://www.openstreetmap.org/{item['type']}/{item['id']}"
                    try:
                        level = hazard(y,x)
                    except (OSError, ValueError, KeyError, TypeError):
                        level = "Check failed"
                    st.session_state.found.append([item["tags"]["name"],f"{y:.5f}, {x:.5f}","Mapped business",level,y,x,link,ZONE,"Verify business identity and local designation."])
                if not sites:
                    st.info("No matching records returned.")
            except (OSError, ValueError, KeyError, TypeError):
                st.warning("Search incomplete. The public map service could not supply all records.")
        if st.button("Clear nearby results"):
            st.session_state["found"] = []

    extra = st.session_state.get("found", [])
    records = load_sites()
    projects = pd.DataFrame(rows,columns=columns)
    projects["Account"] = "Project-"+projects.index.astype(str)
    df = records.combine_first(projects.set_index("Account")).reset_index()
    if extra:
        live = pd.DataFrame(extra,columns=columns)
        live["County"] = [county_at(x,y) for x,y in zip(live.lon,live.lat)]
        df = pd.concat([df,live],ignore_index=True)
    for field in ["Industry","Account","Notes","County"]:
        df[field] = df[field].fillna("")
    with st.expander("What the percentages mean and where the data comes from"):
        st.write("County risk estimates the chance of at least one recorded wildfire perimeter center in the county in the selected calendar month. The Atlas blends 1976–2025 (65%) and 2016–2025 (35%), smoothing toward the statewide monthly average. Change compares the recent decade with the earlier 40 years in percentage points.")
        st.write("Nearby fire history counts years with a mapped fire perimeter center within five miles of the original location, divided by 50. A center can lie outside a burned area. Neither percentage predicts property damage. A zero does not establish safety.")
        st.write("December 2026 snapshot. Coverage varies by county. Locations can include multiple branches, overlapping sources, registrations at homes or agents, and proposed projects. Verify occupancy and permit status. Unclassified means no match to the three mapped hazard classes.")
        st.markdown("[LA registrations](https://data.lacity.org/d/6rrh-rzua) · [USDA retailer locations]("+SNAP+") · [California ABC](https://www.abc.ca.gov/licensing/licensing-reports/) · [2025 recommended local zones]("+ZONE+") · [State zones]("+SRA+")")
        st.caption("LA registrations use one matching record per account prefix and normalized company name, excluding points with over ten matching registrations. Registry pins are rounded to 0.01°. Nearby search results have no precomputed five-mile history.")
    risk,_ = make_monthly_risk(load_data(str(DB_PATH), DB_PATH.stat().st_mtime)[0])
    risk = risk.copy()
    risk["county"] = risk.county.str.removesuffix(" County")
    a,b,c = st.columns(3)
    month = a.selectbox("Risk month",range(1,13),index=datetime.now().month-1,format_func=lambda m:calendar.month_name[m])
    counties = b.multiselect("County",sorted(set(df.County)-{""}),placeholder="All California counties")
    stage = c.selectbox("Source or stage",["All"]+sorted(df.Stage.unique()))
    if counties:
        df=df[df.County.isin(counties)]
    if stage!="All":
        df=df[df.Stage==stage]
    a,b,c = st.columns(3)
    term = a.text_input("Company or city").strip()
    cities = b.multiselect("City or site", sorted(df.Site.unique()))
    industries = c.multiselect("Industry", sorted(set(df.Industry)-{""}))
    a,b = st.columns(2)
    levels = a.multiselect("Mapped hazard",["Very High","High","Moderate","Unclassified","Unresolved","Check failed"],placeholder="All classes and unmatched sites")
    threshold = b.slider("Minimum county monthly risk (%)",0,100,0)
    if term:
        df=df[(df.Company+" "+df.Site).str.contains(term,case=False,regex=False)]
    for field,selected in [("Hazard",levels),("Site",cities),("Industry",industries)]:
        if selected:
            df=df[df[field].isin(selected)]
    rates=risk[risk.month==month].set_index("county")
    df=df.copy()
    df["County risk %"]=df.County.map(rates.risk_pct).round(1)
    df["Nearby years %"]=df.FireYears*2
    df["Change (pp)"]=df.County.map(rates.trend_pp).round(1)
    df["Month"]=calendar.month_name[month]
    if threshold:
        df=df[df["County risk %"]>=threshold]
    if df.empty:
        st.info("No matches. Try clearing a filter.")
        return
    a,b,c,d=st.columns(4)
    a.metric("Location records",f"{len(df):,}")
    b.metric("Counties",df.County.replace("",np.nan).nunique())
    c.metric("High or Very High",f"{df.Hazard.isin(['High','Very High']).sum():,}")
    d.metric("Median nearby years",f"{df['Nearby years %'].median():.0f}%" if df.FireYears.notna().any() else "—")
    st.caption("Hover over a dot for the company and monthly county risk. Nearby years shows how often a fire center fell within five miles during 1976–2025. Neither figure measures the chance of this building burning.")
    st.caption("Red · Very High   /   Orange · High   /   Gold · Moderate   /   Gray · Unclassified or unknown. Zoom in to separate overlapping records. Shared pins are offset for visibility.")
    draw_map(df, month)
    summary=risk[risk.county.isin(df.County)].copy()
    if not summary.empty:
        pivot=summary.pivot(index="month",columns="county",values="risk_pct")
        st.subheader("Seasonal wildfire patterns")
        st.caption("Monthly county estimates across the filtered counties. Each county counts once.")
        chart=pd.DataFrame({"County average":pivot.mean(axis=1),"Highest county":pivot.max(axis=1)}).round(1)
        chart.index=[str(m).zfill(2)+" "+calendar.month_abbr[m] for m in chart.index]
        st.line_chart(chart,y_label="County risk (%)",height=240)
        table=df.groupby("County").size().rename("Records").to_frame().join(rates[["risk_pct","trend_pp","years_with_record"]])
        table["Peak month"]=pivot.idxmax().map(lambda m:calendar.month_name[m])
        table["Peak %"]=pivot.max()
        table=table.rename(columns={"risk_pct":"County risk %","trend_pp":"Change (pp)","years_with_record":"Years with fire this month"}).round(1)
        st.dataframe(table.sort_values("County risk %",ascending=False),height=245)
    st.subheader("Business directory")
    fields=["Company","County","Site","Hazard","County risk %","Nearby years %","Fires","Latest","Change (pp)","Industry","Stage","Account","Record","Evidence","Notes","Month","lat","lon"]
    df=df[fields].copy()
    df["Latest"]=df.Latest.replace(0,np.nan)
    st.caption("Fires and Latest refer to mapped fire centers within five miles. Blank means unavailable. Coordinates are approximate.")
    st.dataframe(df.drop(columns=["lat","lon"]),hide_index=True,column_config={k:st.column_config.LinkColumn(k,display_text="Open") for k in ["Record","Evidence"]})
    df["Source"]=df.Stage.replace({"Mapped business":"© OpenStreetMap contributors · ODbL https://www.openstreetmap.org/copyright","Registered business":"LA Office of Finance","Retailer":"USDA SNAP"})
    for field in ["Company","Site","Industry"]:
        df[field]=df[field].map(lambda v:"'"+v if v.lstrip().startswith(("=","+","-","@")) else v)
    st.download_button("Export filtered CSV",df.to_csv(index=False).encode("utf-8-sig"),"atlas-prospects.csv","text/csv")
