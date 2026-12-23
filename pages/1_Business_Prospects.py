"""Streamlit multipage extension for California Wildfire Atlas."""
import json
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import pandas as pd
import streamlit as st

st.set_page_config(page_title="Business prospects | Wildfire Atlas", layout="wide")
st.title("Business prospects")
st.caption("30,003 LA-area business registrations · 4 separately researched records · December 2026")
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

import base64
import io
import lzma
from pathlib import Path

@st.cache_data(show_spinner=False)
def registrations():
    root = Path(__file__).resolve().parent
    if root.name == "pages":
        root = root.parent
    raw = (root / "data/la_businesses.csv.xz.b64").read_bytes()
    records = pd.read_csv(io.BytesIO(lzma.decompress(base64.b64decode(raw))), keep_default_na=False)
    records["Stage"] = "Registered business"
    records["Record"] = "https://data.lacity.org/d/6rrh-rzua"
    records["Evidence"] = ZONE
    records["Notes"] = "Registration point only. Verify operating location."
    return records

extra = st.session_state.get("found", [])
registry = registrations()
df = pd.concat([pd.DataFrame(rows + extra, columns=columns), registry], ignore_index=True).fillna("")
with st.expander("Coverage and screening method"):
    st.write("December 2026 · City of Los Angeles Office of Finance active registrations in the LA area. Active means no closure reported. Registration can represent a home office, mailing address or agent. A match does not establish occupancy or ownership.")
    st.write("Organization names with corporate designators were matched at source coordinates against recommended 2025 High and Very High Local Responsibility Area polygons. Points shared by over ten matching registrations were excluded. One record per account prefix and normalized name was retained, favoring the higher hazard. Published registry pins are rounded to 0.01° and may fall across zone boundaries.")
    st.markdown("[LA active business register](https://data.lacity.org/d/6rrh-rzua) · [2025 hazard layer]("+ZONE+") · Use the Account column for source lookup. Development proposals and winery records are separately researched.")
if extra:
    st.info(f"{len(extra)} nearby records screened. Include unknown categories to see unresolved matches.")
a,b,c = st.columns(3)
term = a.text_input("Company or site")
stage = b.selectbox("Stage", ["All"] + list(df.Stage.unique()))
levels = c.multiselect("Hazard", ["Very High","High","Moderate","Unresolved","Check failed"], default=["Very High","High"])
a,b = st.columns(2)
cities = a.multiselect("Registration city",sorted(registry.Site.unique()))
industries = b.multiselect("Registered industry",sorted(registry.Industry.unique()))
df = df[df.Hazard.isin(levels) & (df.Company+" "+df.Site).str.contains(term.strip(),case=False,regex=False)]
if stage != "All":
    df = df[df.Stage == stage]
if cities:
    df = df[df.Site.isin(cities)]
if industries:
    df = df[df.Industry.isin(industries)]
a,b,c = st.columns(3)
a.metric("Matching records", f"{len(df):,}")
b.metric("Very High", f"{(df.Hazard=='Very High').sum():,}")
c.metric("High", f"{(df.Hazard=='High').sum():,}")
if df.empty:
    st.info("Clear filters to see more results. City and industry only apply to registrations.")
    st.stop()
st.caption("Red · Very High    /    Orange · High    /    Gray · Other or unknown. Approximate pins can overlap.")
pins = df[["lat","lon","Hazard"]].drop_duplicates()
st.map(pins.assign(color=pins.Hazard.map({"Very High":"#d63232","High":"#ed9426"}).fillna("#637482")),color="color",size=110)
df = df[["Company","Site","Industry","Hazard","Stage","Account","Record","Evidence","Notes","lat","lon"]].copy()
st.dataframe(df.drop(columns=["lat","lon"]),hide_index=True,use_container_width=True,column_config={
    k:st.column_config.LinkColumn(k,display_text="Open") for k in ["Record","Evidence"]})
df["Source"] = df.Stage.map(lambda s: "© OpenStreetMap contributors · ODbL https://www.openstreetmap.org/copyright" if s=="Mapped business" else "LA Office of Finance · 2026-12 · 2025 LRA" if s=="Registered business" else "Public project documentation")
for field in ["Company","Site","Industry"]:
    df[field] = df[field].map(lambda v: "'"+v if v.lstrip().startswith(("=","+","-","@")) else v)
st.download_button("Export filtered CSV",df.to_csv(index=False).encode("utf-8-sig"),"atlas-prospects.csv","text/csv")
