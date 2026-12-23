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

st.set_page_config(
    page_title="California Wildfire Atlas",
    page_icon="🔥",
    layout="wide",
    initial_sidebar_state="expanded",
)

def set_prospect_view(active):
    st.session_state["show_prospects"] = active


if st.session_state.get("show_prospects", False):
    st.button("← Back to Atlas", on_click=set_prospect_view, args=(False,))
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
    st.stop()


st.markdown(
    """
    <style>
    :root { color-scheme: dark; --text-color: #f2f6f8; }
    .stApp { background: #0b1117; color: #f2f6f8 !important; }
    [data-testid="stSidebar"] { background: #111a22; border-right: 1px solid #263541; }
    [data-testid="stMetric"] { background: #121c25; padding: 16px 18px; border: 1px solid #344552; border-radius: 12px; }
    [data-testid="stMetricLabel"], [data-testid="stMetricLabel"] * { color: #c3d0d8 !important; }
    [data-testid="stMetricValue"], [data-testid="stMetricValue"] *, [data-testid="stMetricValue"] div { color: #f5f8fa !important; opacity: 1 !important; }
    [data-testid="stMetricDelta"] { color: #9be0ad !important; }
    [data-testid="stWidgetLabel"] *, [data-testid="stCaptionContainer"] * { color: #c3d0d8 !important; }
    [data-testid="stAlert"] { background: #30271d !important; border: 1px solid #9a6736 !important; }
    [data-testid="stAlert"] *, [data-testid="stAlert"] p, [data-testid="stAlert"] div { color: #ffe2bd !important; opacity: 1 !important; }
    [data-testid="stAlert"] svg { color: #ffb76d !important; }
    h1, h2, h3 { letter-spacing: -0.02em; color: #f5f8fa; }
    .stMarkdown, .stMarkdown p, label { color: #edf2f7; }
    .hero { padding: 1.4rem 1.6rem; border: 1px solid #344552; border-radius: 16px;
            background: linear-gradient(115deg, #182833 0%, #16212a 55%, #37211a 100%); }
    .hero-kicker { color: #ff9c61; font-size: .83rem; font-weight: 700; letter-spacing: .12em; text-transform: uppercase; }
    .hero-sub { color: #b8c6ce; font-size: 1rem; margin: .35rem 0 0 0; }
    .small-note { color: #9fb0bc; font-size: .88rem; }
    </style>
    """,
    unsafe_allow_html=True,
)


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


@st.cache_data(show_spinner=False)
def load_county_boundaries(path: str, mtime: float) -> dict:
    del mtime
    with open(path, encoding="utf-8") as source:
        return json.load(source)


def county_risk_color(value: float) -> list[int]:
    if value < 1:
        return [47, 103, 132, 190]
    if value < 3:
        return [55, 145, 145, 200]
    if value < 6:
        return [223, 190, 91, 210]
    if value < 10:
        return [242, 143, 80, 220]
    return [218, 83, 68, 230]


def fit_damped_trend(values: pd.Series, horizon: int, train_end: int | None = None):
    """Interpretable historical trend with conservative slope damping and residual bands."""
    clean = pd.to_numeric(values, errors="coerce").dropna().astype(float)
    if train_end is not None:
        clean = clean.iloc[:train_end]
    if len(clean) < 8:
        return None
    # Fit the most recent 30 years: older fire-recording standards are less comparable.
    train = clean.iloc[-30:]
    x = np.arange(len(train), dtype=float)
    raw_slope, intercept = np.polyfit(x, train.to_numpy(), 1)
    fitted = intercept + raw_slope * x
    residual_sd = float(np.std(train.to_numpy() - fitted, ddof=1)) if len(train) > 1 else 0.0
    future_x = np.arange(1, horizon + 1, dtype=float)
    # Anchor at the latest observed value; damping avoids extreme long-horizon extrapolation.
    predictions = float(train.iloc[-1]) + (raw_slope * 0.45) * future_x
    spread = 1.96 * residual_sd * np.sqrt(1 + future_x / len(train))
    lower = np.maximum(0, predictions - spread)
    upper = np.maximum(lower, predictions + spread)
    return predictions, lower, upper


def forecast_table(yearly: pd.DataFrame, horizon: int) -> tuple[pd.DataFrame, dict[str, float]]:
    last_year = int(yearly["year"].max())
    out = pd.DataFrame({"year": np.arange(last_year + 1, last_year + horizon + 1)})
    metrics: dict[str, float] = {}
    for value_col, label in [("fire_count", "Fires"), ("acres", "Acres")]:
        source = yearly[value_col].astype(float).reset_index(drop=True)
        fit = fit_damped_trend(source, horizon)
        if fit is None:
            out[f"{label.lower()}_forecast"] = np.nan
            out[f"{label.lower()}_low"] = np.nan
            out[f"{label.lower()}_high"] = np.nan
            continue
        pred, low, high = fit
        if value_col == "acres":
            # Model acreage on a log scale so exceptional years do not dominate the trend.
            log_fit = fit_damped_trend(np.log1p(source), horizon)
            pred, low, high = [np.expm1(np.maximum(0, x)) for x in log_fit]
        out[f"{label.lower()}_forecast"] = np.maximum(0, pred)
        out[f"{label.lower()}_low"] = np.maximum(0, low)
        out[f"{label.lower()}_high"] = np.maximum(0, high)

    # One-year-ahead rolling backtest over the last five available years.
    errors = {"fire_count": [], "acres": []}
    n = len(yearly)
    for i in range(max(8, n - 5), n):
        for col in errors:
            train = yearly[col].iloc[:i].reset_index(drop=True)
            model = fit_damped_trend(train, 1)
            if model:
                estimate = float(model[0][0])
                if col == "acres":
                    log_model = fit_damped_trend(np.log1p(train), 1)
                    estimate = float(np.expm1(max(0, log_model[0][0])))
                errors[col].append(abs(estimate - float(yearly[col].iloc[i])))
    for key, values in errors.items():
        metrics[key + "_mae"] = float(np.mean(values)) if values else np.nan
    return out, metrics


if not DB_PATH.exists():
    st.error(f"The bundled database is missing: `{DB_PATH}`. Re-extract the full download so the `data` folder sits beside this app file.")
    st.stop()

fires, metadata = load_data(str(DB_PATH), DB_PATH.stat().st_mtime)
if fires.empty:
    st.error("The bundled database opened, but contains no fire records.")
    st.stop()

# Sidebar filters
st.sidebar.markdown("## Explore the records")
year_min = int(fires["year"].min())
year_max = int(fires["year"].max())
selected_years = st.sidebar.slider(
    "Fire years", min_value=year_min, max_value=year_max,
    value=(year_min, year_max), step=1,
)
causes = sorted(fires["cause"].dropna().unique().tolist())
selected_causes = st.sidebar.multiselect("Reported cause", causes, default=causes)
agencies = sorted(fires["agency"].dropna().unique().tolist())
selected_agencies = st.sidebar.multiselect("Reporting agency", agencies, default=agencies)
min_acres = st.sidebar.number_input("Minimum mapped acres", min_value=0.0, value=0.0, step=100.0)
forecast_horizon = st.sidebar.slider("Forecast horizon (years)", 1, 10, 5)

filtered = fires[
    fires["year"].between(selected_years[0], selected_years[1])
    & fires["cause"].isin(selected_causes)
    & fires["agency"].isin(selected_agencies)
    & (fires["acres"].fillna(0) >= min_acres)
].copy()

st.markdown(
    f"""
    <div class="hero">
      <div class="hero-kicker">California · Fire history · {year_min}–{year_max}</div>
      <h1 style="margin:.25rem 0 0 0">Wildfire Atlas & Trend Outlook</h1>
      <p class="hero-sub">Explore five decades of documented fire perimeters and inspect a transparent, data-based outlook for the years ahead.</p>
    </div>
    """,
    unsafe_allow_html=True,
)
with st.container(border=True):
    st.subheader("Business Prospects")
    st.write("Explore 30,003 LA-area business registrations and four researched sites. Filter by city, industry and wildfire hazard, then export a prospect list.")
    st.button("Open Business Prospects", type="primary", on_click=set_prospect_view, args=(True,))

if filtered.empty:
    st.warning("No records match these filters. Expand the year range or select more causes and agencies.")
    st.stop()

last_recorded_year = int(fires["year"].max())
st.caption(f"Bundled database: {len(fires):,} records · updated from CAL FIRE/FRAP source on {metadata.get('downloaded_utc', 'date unavailable')[:10]} · {len(filtered):,} records currently selected")

m1, m2, m3, m4 = st.columns(4)
m1.metric("Documented perimeters", f"{len(filtered):,}")
m2.metric("Mapped acres", f"{filtered['acres'].sum():,.0f}")
m3.metric("Years represented", f"{filtered['year'].nunique():,}")
m4.metric("Largest recorded perimeter", f"{filtered['acres'].max():,.0f} ac")

overview_tab, map_tab, risk_tab, forecast_tab, data_tab = st.tabs(["Overview", "Fire map", "County risk by month", "Future outlook", "Records & methods"])

with overview_tab:
    yearly = (
        fires.dropna(subset=["year"])
        .groupby("year", as_index=False)
        .agg(fire_count=("objectid", "count"), acres=("acres", "sum"), median_acres=("acres", "median"))
        .set_index("year")
        .reindex(range(year_min, year_max + 1), fill_value=0)
        .rename_axis("year")
        .reset_index()
    )
    left, right = st.columns(2)
    with left:
        st.subheader("Documented perimeters by year")
        fig = px.bar(yearly, x="year", y="fire_count", color="fire_count",
                     color_continuous_scale=[[0, "#633626"], [1, "#ff8a4c"]],
                     labels={"year": "Year", "fire_count": "Perimeter records"})
        fig.update_layout(template="plotly_dark", height=380, coloraxis_showscale=False,
                          margin=dict(l=10, r=10, t=20, b=10), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
        st.plotly_chart(fig, use_container_width=True)
    with right:
        st.subheader("Mapped acreage by year")
        fig = px.area(yearly, x="year", y="acres", labels={"year": "Year", "acres": "Mapped acres"})
        fig.update_traces(line_color="#ff8a4c", fillcolor="rgba(255,138,76,0.22)")
        fig.update_layout(template="plotly_dark", height=380, margin=dict(l=10, r=10, t=20, b=10),
                          paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
        st.plotly_chart(fig, use_container_width=True)

    left, right = st.columns([1, 1])
    with left:
        st.subheader("Reported causes")
        cause_counts = filtered.groupby("cause", as_index=False).size().sort_values("size", ascending=False).head(12)
        fig = px.bar(cause_counts.sort_values("size"), x="size", y="cause", orientation="h",
                     labels={"size": "Perimeter records", "cause": "Reported cause"}, color_discrete_sequence=["#ff8a4c"])
        fig.update_layout(template="plotly_dark", height=390, margin=dict(l=10, r=10, t=15, b=10),
                          paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
        st.plotly_chart(fig, use_container_width=True)
    with right:
        st.subheader("Season of alarm date")
        season_counts = filtered["season"].value_counts().reindex(["Winter", "Spring", "Summer", "Fall", "Date unavailable"], fill_value=0).rename_axis("season").reset_index(name="records")
        fig = px.pie(season_counts, values="records", names="season", hole=0.55,
                     color_discrete_sequence=["#ff8a4c", "#f7bf6a", "#64a89b", "#7b8fb4", "#48535e"])
        fig.update_layout(template="plotly_dark", height=390, margin=dict(l=10, r=10, t=15, b=10),
                          paper_bgcolor="rgba(0,0,0,0)", legend_title_text="")
        st.plotly_chart(fig, use_container_width=True)

with map_tab:
    st.subheader("Fire perimeter locations")
    st.markdown("The map plots **perimeter centroids** from CAL FIRE/FRAP. They mark the center of each mapped perimeter, not the ignition point or the full burn boundary.")
    map_points = filtered.dropna(subset=["latitude", "longitude"]).copy()
    if len(map_points) > 12000:
        map_points = map_points.sample(12000, random_state=42)
        st.caption("For map speed, 12,000 points are sampled from the filtered records; metrics and charts above use all filtered records.")
    map_points["radius_m"] = np.clip(np.log1p(map_points["acres"].fillna(1)) * 170, 300, 2800)
    map_points["year_label"] = map_points["year"].astype(str)
    map_points["acres_label"] = map_points["acres"].map(lambda x: f"{x:,.0f}" if pd.notna(x) else "Unavailable")
    map_points["cause_label"] = map_points["cause"].fillna("Unknown")
    lat = float(map_points["latitude"].median())
    lon = float(map_points["longitude"].median())
    layer = pdk.Layer(
        "ScatterplotLayer", data=map_points, get_position="[longitude, latitude]",
        get_radius="radius_m", radius_min_pixels=2, radius_max_pixels=14,
        get_fill_color=[255, 123, 66, 150], get_line_color=[255, 217, 180, 180],
        line_width_min_pixels=1, pickable=True, auto_highlight=True,
    )
    deck = pdk.Deck(
        layers=[layer],
        initial_view_state=pdk.ViewState(latitude=lat, longitude=lon, zoom=4.4, pitch=0),
        map_style="https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json",
        tooltip={"html": "<b>{fire_name}</b><br/>Year: {year_label}<br/>Mapped acres: {acres_label}<br/>Cause: {cause_label}<br/>Agency: {agency}"},
    )
    st.pydeck_chart(deck, use_container_width=True, height=640)
    st.subheader("Largest fires in the current selection")
    display = filtered.sort_values("acres", ascending=False).head(25)[
        ["fire_name", "year", "acres", "cause", "agency", "unit_id", "alarm_date", "latitude", "longitude"]
    ].copy()
    display.columns = ["Fire", "Year", "Mapped acres", "Reported cause", "Agency", "Unit", "Alarm date", "Latitude", "Longitude"]
    st.dataframe(display, hide_index=True, use_container_width=True)

with risk_tab:
    st.subheader("Monthly county risk outlook")
    next_month = (datetime.now().month % 12) + 1
    future_months = []
    current_year = datetime.now().year
    for offset in range(12):
        month_num = ((next_month - 1 + offset) % 12) + 1
        year_num = current_year + ((next_month - 1 + offset) // 12)
        future_months.append((f"{calendar.month_name[month_num]} {year_num}", month_num, year_num))
    chosen_label = st.selectbox("Upcoming month", [item[0] for item in future_months], index=0)
    chosen_month, target_year = next((m, y) for label, m, y in future_months if label == chosen_label)
    risk_by_county, validation = make_monthly_risk(fires)
    month_risk = risk_by_county[risk_by_county["month"] == chosen_month].copy()
    month_risk = month_risk.sort_values("risk_pct", ascending=False)
    high_county = str(month_risk.iloc[0]["county"])
    high_pct = float(month_risk.iloc[0]["risk_pct"])
    increasing_count = int((month_risk["trend_pp"] >= 2).sum())
    area_count = int(month_risk["county"].nunique())
    rc1, rc2, rc3 = st.columns(3)
    rc1.metric("Highest county estimate", f"{high_pct:.1f}%", high_county)
    rc2.metric("Counties with rising recent rate", f"{increasing_count} / {area_count}")
    rc3.metric("Backtest years", f"{int(validation['test_years'])} years")
    risk_start_year = max(year_min, last_recorded_year - 49)
    st.markdown(
        f"For **{chosen_label}**, each county’s percentage estimates how often it had at least one recorded perimeter-centroid event in that calendar month during {risk_start_year}–{last_recorded_year}. The estimate weights the full 50-year rate (65%) and the latest 10-year rate (35%), with light smoothing toward the statewide monthly average."
    )
    st.warning("These are historical recurrence estimates for mapped-perimeter records, not weather-informed odds of any ignition. They do not account for the target month’s forecast, drought, wind, fuels, or small unrecorded fires. Use the percentages for class analysis only, not emergency planning.")
    st.markdown("#### County risk legend")
    legend_specs = [
        ("#2f6784", "Very low", "<1%"),
        ("#379191", "Low", "1–3%"),
        ("#dfbe5b", "Moderate", "3–6%"),
        ("#f28f50", "Elevated", "6–10%"),
        ("#da5344", "Highest", "≥10%"),
    ]
    legend_cols = st.columns(len(legend_specs))
    for col, (color, label, band) in zip(legend_cols, legend_specs):
        col.markdown(
            f"<div style='display:flex;align-items:center;gap:.55rem;padding:.55rem .65rem;background:#121c25;border:1px solid #344552;border-radius:8px'>"
            f"<span style='display:inline-block;width:18px;height:18px;border-radius:4px;background:{color};flex:0 0 18px'></span>"
            f"<span style='color:#f2f6f8;font-size:.9rem'><b>{label}</b><br>{band}</span></div>",
            unsafe_allow_html=True,
        )
    st.caption("Click a county to select it and show its detailed statistics below the map. Hover over a county for a quick summary.")
    try:
        geojson = load_county_boundaries(str(COUNTY_GEOJSON_PATH), COUNTY_GEOJSON_PATH.stat().st_mtime)
        by_name = month_risk.set_index("county").to_dict(orient="index")
        for feature in geojson["features"]:
            name = feature["properties"].get("NAME", "")
            stats = by_name.get(name, {})
            pct = float(stats.get("risk_pct", 0.0))
            feature["properties"].update({
                "risk_pct": round(pct, 1),
                "long_term_pct": round(float(stats.get("long_term_pct", 0.0)), 1),
                "recent_pct": round(float(stats.get("recent_pct", 0.0)), 1),
                "trend_pp": round(float(stats.get("trend_pp", 0.0)), 1),
                "years_with_record": int(stats.get("years_with_record", 0)),
                "red": county_risk_color(pct)[0],
                "green": county_risk_color(pct)[1],
                "blue": county_risk_color(pct)[2],
                "alpha": county_risk_color(pct)[3],
            })
        geo_layer = pdk.Layer(
            "GeoJsonLayer", data=geojson, id="county-risk-layer",
            get_fill_color="[properties.red, properties.green, properties.blue, properties.alpha]",
            get_line_color=[220, 230, 235, 180], line_width_min_pixels=1,
            pickable=True, auto_highlight=True, stroked=True, filled=True,
        )
        geo_deck = pdk.Deck(
            layers=[geo_layer],
            initial_view_state=pdk.ViewState(latitude=37.2, longitude=-119.5, zoom=5.1, pitch=0),
            map_style="https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json",
            tooltip={"html": "<b>{properties.NAME}</b><br/>Monthly estimate: {properties.risk_pct}%<br/>50-year rate: {properties.long_term_pct}%<br/>Latest 10-year rate: {properties.recent_pct}%<br/>Years with a record: {properties.years_with_record}/50<br/>Recent change: {properties.trend_pp} percentage points"},
        )
        map_event = st.pydeck_chart(
            geo_deck, use_container_width=True, height=660,
            on_select="rerun", selection_mode="single-object",
            key="county_risk_map", alt="California county map colored by monthly historical fire-perimeter recurrence estimate",
        )
        selection = getattr(map_event, "selection", {})
        selected_objects = selection.get("objects", {}).get("county-risk-layer", [])
        if selected_objects:
            selected_feature = selected_objects[0]
            properties = selected_feature.get("properties", selected_feature)
            selected_name = properties.get("NAME") or properties.get("name")
            if selected_name:
                st.session_state["selected_risk_county"] = selected_name
    except FileNotFoundError:
        st.error("The bundled county boundary file is missing. Re-extract the complete ZIP so the data/california_counties.geojson file is included.")
    selected_name = st.session_state.get("selected_risk_county")
    if selected_name:
        selected_rows = month_risk[month_risk["county"] == selected_name]
        if not selected_rows.empty:
            selected = selected_rows.iloc[0]
            with st.container(border=True):
                st.subheader(f"{selected_name} — {chosen_label} statistics")
                d1, d2, d3, d4 = st.columns(4)
                d1.metric("Estimated monthly recurrence", f"{selected['risk_pct']:.1f}%")
                d2.metric("50-year rate", f"{selected['long_term_pct']:.1f}%")
                d3.metric("Latest 10-year rate", f"{selected['recent_pct']:.1f}%")
                d4.metric("Years with a recorded event", f"{int(selected['years_with_record'])} / 50")
                direction = "increased" if selected["trend_pp"] > 0 else "decreased" if selected["trend_pp"] < 0 else "was unchanged"
                st.write(f"The latest 10-year rate {direction} by **{abs(selected['trend_pp']):.1f} percentage points** compared with the earlier record. This estimate counts years with at least one mapped perimeter centroid in the county during {calendar.month_name[chosen_month]}; it does not count every ignition.")
    else:
        st.info("Click a county on the map above to view its monthly statistics here.")

    risk_table = month_risk[["county", "risk_pct", "long_term_pct", "recent_pct", "trend_pp", "years_with_record", "recent_years_with_record"]].copy()
    risk_table.columns = ["County", "Estimated monthly recurrence %", "Long-term rate %", "Latest 10-year rate %", "Recent change (percentage points)", "Years with a recorded event (50)", "Recent years with event (10)"]
    st.subheader("County estimates, ranked")
    st.dataframe(risk_table.round(1), hide_index=True, use_container_width=True)
    b1, b2, b3 = st.columns(3)
    b1.metric("Model Brier score", f"{validation['model_brier']:.4f}")
    b2.metric("Statewide-season baseline", f"{validation['baseline_brier']:.4f}")
    b3.metric("Brier improvement vs baseline", f"{validation['improvement_pct']:+.1f}%")
    county_match_pct = 100 * fires["county"].notna().mean()
    st.caption(f"The Brier score is a lower-is-better error measure from an expanding-window backtest over the last five available years. Monthly estimates exclude {int(fires['month'].isna().sum()):,} records without alarm dates; {county_match_pct:.1f}% of records were assigned to a county. Smoothing avoids treating sparse history as certainty.")

with forecast_tab:
    st.subheader("Annual trend projection")
    st.markdown(
        f"The model uses the complete annual CAL FIRE/FRAP record through **{last_recorded_year}** to estimate documented perimeter counts and mapped acres for the next **{forecast_horizon} years**. It fits a damped linear trend to the most recent 30 years and evaluates one-year forecasts against a rolling holdout of up to five historical years."
    )
    st.warning("This is a historical trend projection, not a fire-weather forecast or an operational risk alert. It does not include future weather, fuel moisture, land-use change, suppression activity, or all small fires.")
    yearly_all = (
        fires.groupby("year", as_index=False)
        .agg(fire_count=("objectid", "count"), acres=("acres", "sum"))
        .set_index("year")
        .reindex(range(year_min, year_max + 1), fill_value=0)
        .rename_axis("year")
        .reset_index()
    )
    future, metrics = forecast_table(yearly_all, forecast_horizon)
    count_model = fit_damped_trend(yearly_all["fire_count"], forecast_horizon)
    acres_log_model = fit_damped_trend(np.log1p(yearly_all["acres"]), forecast_horizon)
    if count_model is None or acres_log_model is None:
        st.info("At least eight annual records are needed to generate the trend projection.")
    else:
        cp, cl, ch = count_model
        ap, al, ah = [np.expm1(np.maximum(0, arr)) for arr in acres_log_model]
        future["fire_count_forecast"] = np.maximum(0, cp)
        future["fire_count_low"] = np.maximum(0, cl)
        future["fire_count_high"] = np.maximum(0, ch)
        future["acres_forecast"] = np.maximum(0, ap)
        future["acres_low"] = np.maximum(0, al)
        future["acres_high"] = np.maximum(0, ah)
        c1, c2 = st.columns(2)
        with c1:
            st.markdown("#### Documented perimeter count")
            fig = go.Figure()
            fig.add_trace(go.Scatter(x=yearly_all["year"], y=yearly_all["fire_count"], name="Recorded", line=dict(color="#d8e1e8", width=2)))
            fig.add_trace(go.Scatter(x=future["year"], y=future["fire_count_forecast"], name="Projection", line=dict(color="#ff8a4c", width=3, dash="dash")))
            fig.add_trace(go.Scatter(x=list(future["year"])+list(future["year"])[::-1], y=list(future["fire_count_high"])+list(future["fire_count_low"])[::-1], fill="toself", fillcolor="rgba(255,138,76,.18)", line=dict(color="rgba(0,0,0,0)"), name="Approx. 95% band"))
            fig.update_layout(template="plotly_dark", height=380, xaxis_title="Year", yaxis_title="Perimeter records", margin=dict(l=10,r=10,t=15,b=10), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
            st.plotly_chart(fig, use_container_width=True)
        with c2:
            st.markdown("#### Mapped acreage")
            fig = go.Figure()
            fig.add_trace(go.Scatter(x=yearly_all["year"], y=yearly_all["acres"], name="Recorded", line=dict(color="#d8e1e8", width=2)))
            fig.add_trace(go.Scatter(x=future["year"], y=future["acres_forecast"], name="Projection", line=dict(color="#ff8a4c", width=3, dash="dash")))
            fig.add_trace(go.Scatter(x=list(future["year"])+list(future["year"])[::-1], y=list(future["acres_high"])+list(future["acres_low"])[::-1], fill="toself", fillcolor="rgba(255,138,76,.18)", line=dict(color="rgba(0,0,0,0)"), name="Approx. 95% band"))
            fig.update_layout(template="plotly_dark", height=380, xaxis_title="Year", yaxis_title="Mapped acres", yaxis_type="log", margin=dict(l=10,r=10,t=15,b=10), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
            st.plotly_chart(fig, use_container_width=True)
        b1, b2, b3 = st.columns(3)
        b1.metric("Next-year count estimate", f"{future.iloc[0]['fire_count_forecast']:,.0f}")
        b2.metric("Next-year acreage estimate", f"{future.iloc[0]['acres_forecast']:,.0f} ac")
        b3.metric("Rolling holdout count MAE", f"{metrics.get('fire_count_mae', np.nan):,.0f} records")
        st.dataframe(future.round(0), hide_index=True, use_container_width=True)
        st.caption("The shaded ranges are approximate residual-based prediction bands. They are not calibrated probabilities and widen with horizon. Backtest error describes historical one-year performance only.")

with data_tab:
    st.subheader("Searchable record table")
    search = st.text_input("Search fire name, cause, agency, or unit", placeholder="For example: Camp Fire, lightning, US Forest Service")
    table = filtered.copy()
    if search.strip():
        q = search.strip().casefold()
        mask = pd.Series(False, index=table.index)
        for col in ["fire_name", "cause", "agency", "unit_id", "complex_name", "county"]:
            mask |= table[col].fillna("").astype(str).str.casefold().str.contains(q, regex=False)
        table = table[mask]
    show = table[["fire_name", "year", "county", "acres", "cause", "agency", "unit_id", "alarm_date", "containment_date", "latitude", "longitude", "irwin_id"]].copy()
    show.columns = ["Fire", "Year", "County", "Mapped acres", "Reported cause", "Reporting agency", "Unit", "Alarm date", "Containment date", "Centroid latitude", "Centroid longitude", "IRWIN ID"]
    st.caption(f"Showing {len(table):,} matching records from the bundled database.")
    st.dataframe(show, hide_index=True, use_container_width=True, height=560)
    with st.expander("Data source, collection rules, and limitations"):
        st.markdown(
            f"""
            **Source:** [CAL FIRE Fire and Resource Assessment Program (FRAP), Historical Fire Perimeters](https://www.fire.ca.gov/what-we-do/fire-resource-assessment-program/fire-perimeters). The bundled records were queried from the [California Fire Perimeters Feature Service](https://services.arcgis.com/V6ZHFr6zdgNZuVG0/ArcGIS/rest/services/California_Fire_Perimeters/FeatureServer/0) and include California records from {year_min} through {year_max}.

            **What a row means:** one mapped fire perimeter record. CAL FIRE/FRAP’s collection thresholds vary by agency and over time. Small fires may be omitted; records may have missing or duplicate entries, and perimeter geometry may be generalized. Acres are the reported GIS perimeter area, not an independent measure of actual burned area.

            **Coordinates and county assignment:** map points use server-provided perimeter centroids, not ignition locations. Centroids were assigned to county polygons from the [U.S. Census Bureau TIGERweb State/County layer](https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/State_County/MapServer/1). Cause labels are the agency’s coded cause values; unknown is retained when no cause is reported.

            **Forecast scope:** the annual outlook extrapolates historical perimeter counts and acres. County-by-month percentages are smoothed recurrence estimates of recorded perimeter events, validated with a rolling holdout. Neither model includes future weather, fuel moisture, land-use change, suppression activity, or all small fires. Use for classroom analysis, never for emergency decisions.
            """
        )
        st.write("Bundled source record count:", f"{len(fires):,}")
        st.write("Database downloaded:", metadata.get("downloaded_utc", "Unknown"))
        st.write("Source layer last updated:", "CAL FIRE reports the 2025 perimeter release in April 2026.")
