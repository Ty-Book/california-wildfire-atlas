from __future__ import annotations
import os, calendar, math, uuid, json, html, base64
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import streamlit as st
import plotly.graph_objects as go
import pydeck as pdk
import pandas as pd
import numpy as np
import atlas_business as atlas
import ember_data as feed
import ember_accounts as accounts
import ember_value
import national as us
import ember_screen as screening
import ember_acquisition as acquisition
import ember_bulk as bulk
import ember_sales as sales
import ember_conditions as conditions
import ember_updates as updates
import ember_monitor
from ember_report import report
from ember_report_stats import history_detail

S=st.session_state
ROOT=Path(__file__).parent
MONTHS=list(calendar.month_abbr)[1:]
PAGES=["Dashboard","Pilot demo","Acquisition screening","Property analysis","My properties","Due diligence","Site comparison","Risk explorer","Live incidents","Reports","Alerts","Account","Data freshness","All hazards"]
DEMO=[("Santa Rosa • North",38.485,-122.718,3800000),("Placerville • West",38.723,-120.819,2100000),("San Diego • Inland",32.921,-117.097,5100000)]
def esc(v):
    return html.escape(str(v))

def ui(s):
    st.markdown(s,unsafe_allow_html=True)

def skin():
    ui("""<style>
    :root{--ink:#f2f4f7;--muted:#a3b3bc;--line:#293b45;--accent:#ff965d}
    .stApp{background:#0b131a;color:var(--ink)}
    header[data-testid="stHeader"]{background:transparent;height:2.6rem}
    [data-testid="stSidebar"]{background:#101d26;border-right:1px solid var(--line)}
    [data-testid="stSidebar"] .stButton button{justify-content:flex-start;text-align:left;border-radius:9px;font-size:14px;padding:.65rem .9rem;color:#b9c9d2}
    [data-testid="stSidebar"] .stButton button[kind="primary"]{background:#33302c;border:1px solid #634635;color:#ffb188}
    [data-testid="stSidebar"] .stButton button:hover{color:#ffbd91;background:#26333b}
    [data-testid="stSidebarUserContent"]{padding-top:1.7rem}
    .block-container{max-width:1540px;padding:3rem 3rem 5rem}
    div[data-testid="stVerticalBlock"]{gap:.8rem}
    div[data-testid="stSidebar"] div[data-testid="stVerticalBlock"],section[data-testid="stSidebar"] div[data-testid="stVerticalBlock"]{gap:.28rem}
    .brand{display:flex;gap:11px;align-items:center;font-size:24px;font-weight:730;letter-spacing:-1px;margin-bottom:22px}
    .brand b{color:#ff985c}
    .eyebrow{font:600 11px/1.5 monospace;letter-spacing:1.6px;color:#82dcc6;text-transform:uppercase;margin:10px 0 6px}
    .minor{color:#9cb1bf;font-size:13px;line-height:1.55}
    .headline{font-size:clamp(25px,3vw,38px);font-weight:650;letter-spacing:-1.25px;line-height:1.15;margin-bottom:10px}
    .banner{margin-bottom:12px;position:relative;overflow:hidden;padding:24px 29px;border-radius:18px;border:1px solid #345058;background:linear-gradient(105deg,#152a35,#143b42)}
    .banner .minor{max-width:72%;color:#d0e0e4;font-size:15px}
    .banner .art{position:absolute;right:-5%;width:54%;top:0;height:100%;opacity:.62;pointer-events:none}
    .banner .content{position:relative}
    .tile{margin-bottom:12px;background:#13212b;border:1px solid var(--line);border-radius:13px;padding:17px 19px;min-height:122px}
    .tile .num{font-weight:650;font-size:clamp(23px,2.2vw,33px);letter-spacing:-1.15px;line-height:1.45}
    .tile small{font-size:13px;color:#b7cad3}
    [data-testid="stVerticalBlockBorderWrapper"],[data-testid="stLayoutWrapper"]{border-color:#293e4b}
    [data-testid="stButton"] button,[data-testid="stDownloadButton"] button{border-radius:9px;min-height:42px}
    h2,h3{letter-spacing:-.5px}
    .section{font-weight:630;font-size:19px;letter-spacing:-.45px;margin:5px 0 0}
    .item{padding:12px 0;border-bottom:1px solid #283844;display:flex;gap:12px;align-items:center}
    .item .tag{font-size:11px;font-weight:650;color:#9bb0c1;min-width:22px}
    .item .name{flex:1;font-size:14px;line-height:1.45}
    .item .val{font-size:17px;color:#ffab70;font-weight:620}
    .track{height:5px;background:#2e414b;border-radius:9px;margin-top:7px}
    .track div{height:100%;border-radius:9px;background:#ee9159}
    @media(max-width:850px){.block-container{padding:3rem 1rem}.banner .minor{max-width:97%}.tile{min-height:0}.banner{padding:20px}.art{opacity:.2!important}}
    </style>""")

def banner(title,copy,tag="United States   /   Property intelligence"):
    paths="".join(f'<ellipse cx="360" cy="88" rx="{i*9}" ry="{i*4.7}" transform="rotate(-30 360 88)" stroke="#72b4a9" stroke-width=".85" fill="none"/>' for i in range(3,40))
    ui(f'<div class="banner"><svg class="art" viewBox="0 0 500 180" preserveAspectRatio="xMidYMid slice">{paths}</svg><div class="content"><div class="eyebrow">{esc(tag)}</div><div class="headline">{esc(title)}</div><div class="minor">{esc(copy)}</div></div></div>')

def title(s):
    ui(f'<div class="section">{esc(s)}</div>')

def cards(*items):
    for col,(key,value,note) in zip(st.columns(len(items)),items):
        with col:
            ui(f'<div class="tile"><small>{esc(key)}</small><div class="num">{esc(value)}</div><div class="minor">{esc(note)}</div></div>')

def goto(page,site=None):
    S.page=page
    if site is not None:S.active=site

def button(name,page,site=None,key=None,primary=False):
    st.button(name,on_click=goto,args=(page,site),key=key,type="primary" if primary else "secondary",width="stretch")

def commit(state):
    if S.uid:
        try:S.rev=accounts.save(S.uid,state,S.rev)
        except Exception:
            st.error("Could not save. Reload your workspace to check for concurrent changes.")
            st.stop()
    S.workspace=state

@st.cache_data(ttl=300,show_spinner=False)
def billing_status(customer):
    return accounts.plan(customer)

def startup():
    configured=bool(os.getenv("DATABASE_URL"))
    user=None
    if os.getenv("EMBER_MODE")=="private" and not configured:
        st.error("Private workspace configuration is incomplete.")
        st.stop()
    if configured:
        if not st.user.is_logged_in:
            banner("HazardScope","Sign in to access your saved US properties.")
            if st.button("Sign in",type="primary"):st.login()
            st.stop()
        try:
            user=accounts.identity(st.user)
        except Exception:
            st.error("Sign in with a verified, unexpired account.")
            if st.button("Sign out"):st.logout()
            st.stop()
    if S.get("owner")!=str(user):
        S.clear()
        if user:
            try:
                state,rev,customer=accounts.read(user,st.user.email)
                S.rev=rev
                S.customer=customer
                S.tier=accounts.plan(customer)
            except Exception:
                st.error("Workspace or billing service unavailable. Try again later.")
                st.stop()
        else:
            state={}
            S.tier="Preview"
        S.workspace={"sites":[],"radius":20,"alerts":False,**state}
        S.uid=user
        S.page="Dashboard"
        S.month=datetime.now(ZoneInfo("America/Los_Angeles")).month
        S.owner=str(user)
    if user and S.get("customer") and os.getenv("STRIPE_SECRET_KEY"):
        try:S.tier=billing_status(S.customer)
        except Exception:
            st.error("Unable to verify the current plan.")
            st.stop()
    if user and "receipt" in st.query_params:
        try:
            _,_,customer=accounts.read(user,st.user.email)
            token=st.query_params["receipt"]
            bought=accounts.receipt(customer,token)
            S.customer=customer
            billing_status.clear()
            S.tier=accounts.plan(customer)
            if bought:
                commit({**S.workspace,"paid":list(set(S.workspace.get("paid",[])+[bought]))})
                goto("Reports")
            else:goto("Account")
            del st.query_params["receipt"]
        except Exception:
            st.warning("Payment confirmation pending. Keep this link and retry.")
    return not user or st.user.email.lower() in [x.strip().lower() for x in os.getenv("ADMIN_EMAILS","").split(",")]

def nav(is_admin):
    with st.sidebar:
        ui('<div class="brand"><svg width="36" height="40" viewBox="0 0 40 44"><path fill="#ff945b" d="M20 2 L40 13 20 24 0 13Z M0 20 L20 31 40 20 40 25 20 36 0 25Z"/><path fill="#101d26" d="M20 8 L29 13 20 18 11 13Z"/></svg><span>Hazard<b>Scope</b></span></div>')
        labels=PAGES+ (["Business prospects"] if is_admin else [])
        for i,(s,icon) in enumerate(zip(labels,["dashboard","play_circle","upload_file","location_on","domain","checklist","compare_arrows","map","local_fire_department","description","notifications","person","history","layers","work"])):
            if i in (0,7,9,14):
                ui('<div class="eyebrow">'+{0:"Workspace",7:"Intelligence",9:"Manage",14:"Prospecting"}[i]+'</div>')
            st.button("Bulk property analysis" if s=="Acquisition screening" else s,icon=f":material/{icon}:",type="primary" if S.page==s else "tertiary",width="stretch",on_click=goto,args=(s,),key="nav_"+s)
        st.divider()
        st.caption("Private workspace" if S.uid else "Demo workspace · Session only. Use public addresses. Reloading clears saved sites.")
        if S.uid and st.button("Sign out"):st.logout()

@st.cache_data
def history():
    fires=atlas.load_data(str(atlas.DB_PATH),atlas.DB_PATH.stat().st_mtime)[0]
    risk=atlas.make_monthly_risk(fires)[0]
    risk.county=risk.county.str.removesuffix(" County")
    return fires,risk,pd.read_csv(ROOT/"data/stations.csv")

@st.cache_data
def overview_shapes():
    import shapely
    data=json.loads(atlas.COUNTY_GEOJSON_PATH.read_text())
    out={}
    def coords(seq):
        return ' '.join(f'{(x+124.7)*51:.1f},{(42.22-y)*62:.1f}' for x,y in seq)
    for ft in data["features"]:
        geom=shapely.geometry.shape(ft["geometry"]).buffer(0).simplify(.021)
        polys=geom.geoms if geom.geom_type=="MultiPolygon" else [geom]
        out[ft["properties"]["NAME"].removesuffix(" County")]=" ".join("M"+coords(p.exterior.coords)+"Z" for p in polys if p.area>.002)
    return out

def overview(rates):
    palette=["#24606a","#318985","#ebbc70","#ef8754","#d84f40"]
    paths=""
    for k,d in overview_shapes().items():
        v=rates[k]
        paths+=f'<path d="{d}" fill="{palette[sum(v>=x for x in [5,15,30,50])]}" stroke="#10212e" stroke-width="1.3"><title>{esc(k)} County · {v:.1f}%</title></path>'
    for name,x,y,dx in [("Sacramento",162,227,10),("San Francisco",116,278,-104),("Fresno",251,335,11),("Los Angeles",330,504,-112),("San Diego",385,589,-92)]:
        paths+=f'<circle cx="{x}" cy="{y}" r="4.8" fill="white" stroke="#10212e" stroke-width="2"/><text x="{x+dx}" y="{y+5}" stroke="#10212e" stroke-width="3.5" paint-order="stroke" fill="#f7fbff" font-size="14" font-weight="600">{name}</text>'
    legend="".join(f'<span style="white-space:nowrap"><span style="color:{co}">●</span> {v}</span>' for co,v in zip(palette,["&lt;5%","5–15%","15–30%","30–50%","50%+"]))
    ui(f'<svg viewBox="-6 0 565 625" width="100%" height="376" style="background:radial-gradient(ellipse,#19313d,#101e28);border-radius:12px">{paths}</svg><div class="minor" style="display:flex;gap:16px;flex-wrap:wrap;margin-top:10px">{legend}</div>')

def month_selector():
    S.month=st.selectbox("Risk month",list(range(1,13)),index=S.month-1,format_func=lambda x:calendar.month_name[x],key="month"+S.page)

def season(series):
    fig=go.Figure()
    for name,values in series.items():
        fig.add_scatter(x=MONTHS,y=values,mode="lines+markers",name=name,line=dict(width=3),hovertemplate="%{x} · %{y:.1f}%<extra>%{fullData.name}</extra>")
    fig.update_layout(template="plotly_dark",font=dict(color="#c2d0da"),xaxis=dict(showgrid=False),height=232,margin=dict(l=5,r=8,b=5,t=10),showlegend=len(series)>1,colorway=["#ff995e","#70dcc4","#92bfff","#e9c876","#e690b6"],paper_bgcolor="rgba(0,0,0,0)",plot_bgcolor="rgba(0,0,0,0)",yaxis=dict(ticksuffix="%",rangemode="tozero",gridcolor="#29404c"),legend=dict(orientation="h"))
    st.plotly_chart(fig,theme=None,config={"displayModeBar":False})

def california_dashboard():
    f,r,stations=history()
    banner("California wildfire outlook","Explore fire history, compare locations and prepare a property brief.","HazardScope    /    California    +    58 counties")
    a,b,c=st.columns([2,1,1],vertical_alignment="bottom")
    with a:month_selector()
    with b:button("Open risk explorer","Risk explorer")
    with c:button("Analyze property","Property analysis",primary=True)
    rates=r[r.month==S.month].set_index("county").risk_pct.sort_values(ascending=False)
    saved=S.workspace["sites"]
    cards(("County average",f"{rates.mean():.1f}%",calendar.month_name[S.month]+" recurrence"),("Highest estimate",f"{rates.iloc[0]:.1f}%",rates.index[0]+" County"),("Mapped fires",f"{len(f):,}","1976 – 2025"),("Saved properties",len(saved),f"${sum(p['value'] for p in saved):,.0f} building value"))
    a,b=st.columns([1.25,1])
    with a:
        with st.container(border=True):
            title("County wildfire recurrence")
            st.caption("Estimated chance of a mapped fire center anywhere in the county this month of the year.")
            overview(rates)
    with b:
        with st.container(border=True):
            title(calendar.month_name[S.month]+"  ·  Highest estimates")
            for i,(k,v) in enumerate(rates.head(5).items()):
                ui(f'<div class="item"><div class="tag">0{i+1}</div><div class="name">{k} County<div class="track"><div style="width:{v:.1f}%"></div></div></div><div class="val">{v:.1f}%</div></div>')
            st.caption("Based on historical occurrence. These percentages do not predict individual building loss.")
            button("Compare locations","Site comparison")
    with st.container(border=True):
        title("Average monthly recurrence across counties")
        season({"County average":r.groupby("month").risk_pct.mean()})
    if saved:
        if any(not p["value"] for p in saved):st.caption("Building total excludes unpriced properties.")
        portfolio_table(saved)
    st.caption("Source · CAL FIRE / FRAP perimeter records. The 50-year rate receives 65% weight and the last decade 35%, with smoothing. See Risk explorer for validation.")

def new_site(name,y,x,value,damage):
    location=us.locate(y,x)
    location["rating"]=screening.normalize_rating(location.get("rating"))
    location["score"]=screening.normalize_score(location.get("score"))
    if location["state"]!="CA":
        s=dict(id=uuid.uuid4().hex,name=name.strip() or location["place"],lat=float(y),lon=float(x),value=int(value),damage=int(damage),context={},**location)
        with st.spinner("Checking 1992–2024 US wildfire records within five miles…"):
            return us.attach(s)
    county=atlas.county_at(x,y) or location["county"]
    if not county:
        raise ValueError("Coordinates fall outside the bundled county boundaries. Try a more precise location.")
    return dict(id=uuid.uuid4().hex,name=name.strip() or f"{county} site",lat=float(y),lon=float(x),value=int(value),damage=int(damage),context={},**{**location,"county":county})

def analyze(site):
    if site.get("nearby"):
        return us.analyze({**site,**county_context(site)},S.month)
    f,r,s=history()
    y,x=site["lat"],site["lon"]
    fire_distances=feed.distance(y,x,f.latitude,f.longitude)
    nearby=f[fire_distances<=5]
    detail=history_detail(fire_distances[fire_distances<=5],nearby.year,2025)
    distances=feed.distance(y,x,s.lat,s.lon)
    idx=distances.idxmin()
    rate=r[r.county==site["county"]].sort_values("month")
    curve=rate.risk_pct.tolist() if len(rate)==12 else []
    years=nearby.year.nunique()
    info=site["context"]
    actions=["Confirm the parcel boundary and adopted fire zone with the local fire authority before relying on this screening.",
             "Inspect vents and roof edges for ember entry. Review vegetation and combustible storage near structures with a qualified professional.",
             "Check apparatus access, water supplies and evacuation arrangements with the responding fire department."]
    if info.get("Zone") in ("High","Very High"):
        actions[0]="Prioritize a professional site assessment for this mapped hazard class. Verify the adopted zone and local building requirements."
    if distances.min()>5:
        actions[2]="A mapped station is over five miles away. Confirm actual travel routes, coverage, water supply and response arrangements."
    return dict(**site,history_detail=detail,zone=info.get("Zone","Not checked"),station=s.loc[idx,"name"],miles=float(distances.min()),station_lat=float(s.loc[idx,"lat"]),station_lon=float(s.loc[idx,"lon"]),years=years,local=f"{years*2}%",fires=len(nearby),latest=int(nearby.year.max()) if len(nearby) else "None",risk=f"{curve[S.month-1]:.1f}%" if curve else "Unavailable",index=S.month-1,month=calendar.month_name[S.month],curve=curve,peak=calendar.month_name[int(np.argmax(curve))+1] if curve else "Unavailable",loss=site["value"]*site["damage"]/100,actions=actions)

def map_view(points,lat,lon,zoom=10,ring=False):
    layer=pdk.Layer("ScatterplotLayer",points,get_position=["lon","lat"],get_fill_color="color",get_radius=50,radius_min_pixels=5,radius_max_pixels=12,pickable=True,auto_highlight=True)
    layers=[layer]
    if ring:
        layers.insert(0,pdk.Layer("ScatterplotLayer",[{"lon":lon,"lat":lat}],get_position=["lon","lat"],get_radius=8046.72,stroked=True,get_line_color=[255,166,88,210],line_width_min_pixels=2,get_fill_color=[255,149,85,20]))
    st.pydeck_chart(pdk.Deck(layers=layers,initial_view_state=pdk.ViewState(latitude=lat,longitude=lon,zoom=zoom),map_style=pdk.map_styles.DARK,tooltip={"text":"{label}"}),height=400)

def asset_map(p):
    if p.get("nearby"):
        points=[dict(lat=y,lon=x,label=f"{name} · {year}",color=[255,120,66]) for y,x,name,year,m in S.get("events_"+p["id"]) or []]
        points.extend([dict(lat=p["station_lat"],lon=p["station_lon"],color=[84,220,185],label=p["station"]),dict(lat=p["lat"],lon=p["lon"],color=[255,255,255],label=p["name"])])
        map_view(points,p["lat"],p["lon"],10.3,True)
        st.caption("White · site / Mint · station / Orange · reported fire origins from this session. Refresh history to reload saved locations.")
        return
    f=history()[0]
    near=f[feed.distance(p["lat"],p["lon"],f.latitude,f.longitude)<=5]
    points=[dict(lat=r.latitude,lon=r.longitude,color=[255,120,66],label=f"{r.fire_name} · {r.year}") for r in near.itertuples()]
    points.extend([dict(lat=p["station_lat"],lon=p["station_lon"],color=[84,220,185],label=p["station"]),dict(lat=p["lat"],lon=p["lon"],color=[255,255,255],label=p["name"])])
    map_view(points,p["lat"],p["lon"],10.3,True)
    st.caption("White · site     /     Mint · mapped station     /     Orange · historical fire centers in the five-mile circle. Station may be outside view.")

def store_site(site):
    current=S.workspace["sites"]
    isnew=not any(a["id"]==site["id"] for a in current)
    limits=acquisition.LIMITS
    if isnew and len(current)>=limits[S.tier]:
        st.warning("Workspace limit reached. Review your saved properties or plan.")
        return
    commit({**S.workspace,"sites":[a for a in current if a["id"]!=site["id"]]+[site]})
    st.success("Saved to your workspace." if S.uid else "Saved for this browser session.")

def location_label(p):
    return p.get("place",p["county"]+" County, CA")

def fetch_site_conditions(site):
    with st.spinner("Checking independent national and local data sources…"):
        fresh=conditions.refresh_context(site,feed.enrich,us.locate)
    cache=S.setdefault("condition_cache",{})
    key=conditions.context_key(fresh)
    cache[key]={"context":fresh["context"],"state":fresh.get("state","")}
    if len(cache)>100:
        cache.pop(next(iter(cache)))
    active=S.get("active")
    if active and conditions.context_key(active)==key:
        S.active={**active,"context":fresh["context"],**({"state":fresh["state"]} if fresh.get("state") else {})}
    return fresh

def condition_disclosure():
    st.caption("Optional checks send site coordinates to the National Weather Service, US Drought Monitor (ArcGIS), AWS terrain tiles, the configured USGS/MRLC land-cover service, USFS hazard imagery and NIFC historical perimeter service. CAL FIRE mapped local hazard zones are queried only in California. Source coverage and availability vary.")

def property_hazards(site):
    import hazard_view as view
    import hazards as h

    title("FEMA · 18 natural hazards")
    if not h.PATH.exists():
        st.info("County data is unavailable here. Open All hazards to request FEMA data.")
        button("Open All hazards","All hazards",key="open_fema_screen")
        return
    try:
        data=view.snapshot(h.PATH.stat().st_mtime_ns)
        status=h.PATH.with_suffix(".status.json")
        if status.exists() and h.u.read_json(status)["status"]=="Failed":
            st.warning("Latest FEMA refresh failed. Showing the previous snapshot.")
        code=site.get("fips") or us.locate(site["lat"],site["lon"])["fips"]
        table=us.risk()
        row=table.loc[code]
        values=data["rows"][code]
        if (data["source"]!=h.u.NRI or data["fields"]!=h.FIELDS or
                set(values)!=set(h.HAZARDS) or len(values)!=18):
            raise ValueError("Incomplete FEMA snapshot")
        frame=pd.DataFrame([[name,*values[k]] for k,name in h.HAZARDS.items()],
                           columns=["Hazard",*view.COLUMNS])
        meta=f'FEMA National Risk Index | {data["version"]} | Checked {data["checked"]} | {h.u.fresh_label(data["checked"],36)}'
    except Exception:
        st.warning("Could not verify FEMA coverage for this location. Check the county in All hazards.")
        return
    label=f"{row.NAMELSAD}, {row.STUSPS} ({code})"
    high=frame.Rating.isin(h.HIGH)
    st.write(f"{label} · {frame.Rating.isin(h.RATED).sum()} of 18 rated")
    if high.any():
        st.write("Relatively high or very high · "+", ".join(frame.loc[high,"Hazard"]))
    st.caption(view.NOTE+" Confirm the county for approximate locations.")
    with st.expander("View all 18 ratings and download county PDF or CSV"):
        st.caption(meta)
        view.export(frame.sort_values("Score",ascending=False),label,meta,
                    [view.NOTE,view.UNITS,"Unrated hazards do not imply zero risk."],"county-"+str(code))

def property_page():
    banner("Property analysis","Start with an address, enter map coordinates or explore an example site.","01    /    Site screening")
    st.caption("Analyzing an address or point sends coordinates to the US Forest Service, FEMA footprint service, USACE National Structure Inventory and, in Los Angeles County, the assessor. "+("Matched street addresses also go to RentCast." if os.getenv("RENTCAST_API_KEY") and os.getenv("RENTCAST_ENABLE_PAID_LOOKUPS")=="yes" else ""))
    mode=st.radio("Find a location",["Street address","Coordinates","Example sites"],horizontal=True,label_visibility="collapsed")
    if mode=="Street address":
        with st.form("lookup"):
            address=st.text_input("US street address",placeholder="100 Capitol Mall, Sacramento, CA 95814",max_chars=220)
            st.caption("Search sends this address to the US Census geocoder. Matches are approximate. Confirm the mapped point.")
            if st.form_submit_button("Find address",type="primary"):
                S.matches=[]
                try:S.matches=feed.lookup(address.strip()) if address.strip() else []
                except Exception:st.warning("Address lookup is unavailable. Use coordinates.")
                if not S.matches:st.info("No match returned. Include city and ZIP, or use coordinates.")
        if S.get("matches"):
            choice=st.selectbox("Confirm address",S.matches,format_func=lambda t:t[0])
            if st.button("Analyze matched site"):select_site(*choice,matched=True)
    elif mode=="Coordinates":
        with st.form("coord"):
            label=st.text_input("Property name",max_chars=100)
            a,b=st.columns(2)
            y=a.number_input("Latitude",18.0,72.0,38.58,format="%.6f")
            x=b.number_input("Longitude",-180.,180.,-121.507,format="%.6f")
            if st.form_submit_button("Analyze point",type="primary"):select_site(label,y,x)
    else:
        st.caption("Illustrative locations and values for exploring the dashboard.")
        for col,(name,y,x,v) in zip(st.columns(3),DEMO):
            if col.button(name,width="stretch"):select_site(name,y,x,v,demo=True)
    if not S.get("active"):
        st.info("Choose a location above to see fire history, station proximity and financial scenarios.")
        return
    site=conditions.with_cached_context(S.active,S.get("condition_cache",{}))
    if site.get("demo"):st.warning("Example site and illustrative value. Not a real property valuation.")
    with st.container(border=True):
        title(site["name"])
        st.caption(f"{location_label(site)} · {site['lat']:.5f}, {site['lon']:.5f}")
        rating = county_context(site)
        st.caption(f"FEMA county wildfire rating: {rating['rating']} · Relative score: {rating['score'] if rating['score'] is not None else 'Unavailable'}/100")
        st.caption(rating.get("nri_vintage","Source release unknown")+" · County context only, not parcel risk.")
        if site.get("acquisition"):
            st.caption("Location basis: "+site["acquisition"]["coordinate_basis"]+" · Screened UTC: "+site["acquisition"]["screened_utc"])
        a,b=st.columns([1,1],vertical_alignment="bottom")
        with a:month_selector()
        with b:
            if st.button("Check site conditions",type="primary",width="stretch"):
                S.active=site=fetch_site_conditions(site)
        condition_disclosure()
        st.caption("Map tiles are requested from CARTO.")
    if site.get("nearby"):
        if st.button("Refresh US fire history"):
            S.active=site=us.attach(site)
        p=analyze(site)
        cards(("FEMA county risk",p["rating"].replace("Relatively ",""),"County-level class"),("Nearby history",p["local"],f"{p['years']} of 33 years"),(p["month"]+" nearby",p["risk"],"Historical frequency"),("Nearest station",f"{p['miles']:.1f} mi","Straight-line distance"))
        st.caption("USFS · 1992–2024. Percentages count years with at least one reported wildfire origin within five miles, annually and in the selected month. Neither predicts property loss. Location precision and reporting vary.")
        if not p["curve"]:st.warning("Fire history unavailable. Refresh to retry. Missing data does not indicate zero fires.")
    else:
        p=analyze(site)
        cards(("Mapped hazard",p["zone"],"Check adopted local maps"),("Nearby history",p["local"],f"{p['years']} of 50 years"),(p["month"]+" county",p["risk"],"Estimated recurrence"),("Nearest station",f"{p['miles']:.1f} mi","Straight-line distance"))
        st.caption("Nearby history is the share of years with a fire center within five miles. County recurrence covers the entire county. Neither value estimates building damage probability.")
    property_hazards(site)
    a,b=st.columns([1.2,1])
    with a:
        asset_map(p)
        st.write("Nearest mapped fire / EMS station",p["station"])
    with b:
        title("Fire history   /   1992–2024" if p.get("nearby") else "Fire history   /   1976–2025")
        st.write(f"{p['fires']} nearby records · Latest year {p['latest']}")
        if p["curve"]:season({p["county"]:p["curve"]})
        if p.get("nearby"):st.caption(f"Peak nearby month · {p['peak']}. Source · US Forest Service FPA FOD, 7th edition.")
        else:st.caption(f"Peak county month · {p['peak']}. Some wildfire perimeters extend beyond the circle. Centers can fall outside burned areas.")
    title("Site conditions")
    readings=conditions.context_values(p)
    cards(("Local USFS hazard potential",readings["WHP class"],"270 m · 2023 model, not probability"),("Historical fire perimeter",readings["Mapped perimeters"],"Mapped polygon at selected pin"))
    st.caption("[USFS wildfire hazard methodology](https://doi.org/10.2737/RDS-2015-0047-4) · [NIFC historical perimeter source](https://services3.arcgis.com/T4QMspbfLg3qTGWY/arcgis/rest/services/InterAgencyFirePerimeterHistory_All_Years_View/FeatureServer/0). Historical mapping is incomplete; a mapped intersection is not evidence of structural damage.")
    st.caption("Checked: "+readings["Checked"] if readings["Checked"] else "Live site conditions have not been requested.")
    if p.get("context",{}).get("Scope"):st.caption(p["context"]["Scope"])
    st.dataframe(pd.DataFrame([(label,readings[key]) for key,label in conditions.FIELDS],columns=["Indicator","Reading"]),hide_index=True,width="stretch")
    st.caption(conditions.SOURCES+" Land cover is sampled across a roughly 600 m square, not fuel load. Missing or unmatched values do not establish safety.")
    title("Financial exposure")
    site=dict(site)
    value=ember_value.editor(site)
    damage=st.slider("Assumed damage (%)",0.0,100.0,float(site["damage"]),step=0.1,key="damage"+site["id"])
    site={**site,"value":value,"damage":damage}
    S.active=site
    if value:cards(*[(k,f"${value*rate/100:,.0f}",f"{rate}% damage") for k,rate in [("Lower scenario",10),("Your scenario",damage),("Severe scenario",75)]])
    st.caption("Illustrative gross loss. Excludes insurance, downtime and indirect costs. No expected loss is implied.")
    if not value:st.warning("Damage amounts are unavailable until a positive building value is confirmed.")
    title("Site review checklist")
    if readings["WHP class"] in ("High","Very high") or readings["Mapped perimeters"]=="Mapped intersection found":
        st.warning("Local mapped evidence warrants additional review: confirm parcel boundaries, adopted local hazard zones and building exposure with a qualified professional.")
    for item in p["actions"]:st.write("• "+item)
    st.markdown("[CAL FIRE preparedness](https://readyforwildfire.org/) · [USGS National Map](https://www.usgs.gov/programs/national-geospatial-program/national-map) · [Terrain Tiles](https://registry.opendata.aws/terrain-tiles/)")
    a,b,c=st.columns(3)
    if a.button("Save property",type="primary",width="stretch"):store_site(site)
    with b:button("Create report","Reports",site)
    with c:button("Compare sites","Site comparison")

def select_site(name,y,x,value=0,matched=False,rounded=False,demo=False):
    try:
        site=new_site(name,y,x,value,30)
        site["matched"]=matched
        site["rounded"]=rounded
        if demo:
            site["demo"]=True
            site["valuation"]={"basis":"Illustrative demo assumption","manual":True}
        if not value and not rounded:
            with st.spinner("Finding public building footprints and modeled replacement costs…"):
                site["pricing"]=ember_value.lookup(site)
        S.active=site
    except ValueError as e:
        S.active=None
        st.warning(str(e))

def county_context(site):
    try:loc=us.county_metrics(site["fips"]) if site.get("fips") else us.locate(site["lat"],site["lon"])
    except Exception:loc=site
    return {"rating":screening.normalize_rating(loc.get("rating")),"score":screening.normalize_score(loc.get("score")),
            "nri_vintage":loc.get("nri_vintage") or "Original bundled snapshot; exact release not recorded"}

def portfolio_table(sites,key="portfolio_export"):
    results=[analyze(p) for p in sites]
    t=pd.DataFrame([{"Property":p["name"],"Location":location_label(p),"Scope":"USFS · 5 mi" if p.get("nearby") else "CA · County","Zone":p["zone"],"Nearby years with records":p["years"],"Nearby historical frequency":p["local"],"Selected month":p["month"],"Historical frequency":p["risk"],"Peak":p["peak"],"Nearest station (mi)":round(p["miles"],1),"Building ($)":p["value"] or None,"Value basis":p.get("valuation",{}).get("basis","User or demo") if p["value"] else "Pending","Last sale ($)":p.get("valuation",{}).get("sale"),"Residential estimate ($)":p.get("valuation",{}).get("market"),"Scenario ($)":p["loss"] if p["value"] else None} for p in results])
    ratings=[county_context(p) for p in sites]
    t["FEMA county wildfire rating"]=[r["rating"] for r in ratings]
    t["FEMA relative score / 100"]=[r["score"] for r in ratings]
    t["County rating source"]=screening.SOURCE
    t["County source URL"]=screening.SOURCE_URL
    t["County data vintage"]=[r.get("nri_vintage") for r in ratings]
    t["Location basis"]=[p.get("acquisition",{}).get("coordinate_basis","Existing site; verify coordinates") for p in sites]
    t["History basis"] = ["USFS reported origins within 5 mi, 1992–2024" if p.get("nearby") else "CAL FIRE county perimeter centers, 1976–2025" for p in results]
    contexts=[conditions.context_values(p) for p in sites]
    t["USFS WHP class (270 m)"]=[c["WHP class"] for c in contexts]
    t["NIFC historical perimeter"]=[c["Mapped perimeters"] for c in contexts]
    t["Latest perimeter year"]=[c["Latest perimeter year"] for c in contexts]
    t["Site evidence checked UTC"]=[c["Checked"] for c in contexts]
    t["Unconfirmed bulk construction scenario ($)"]=[p.get("bulk_analysis",{}).get("footprint",{}).get("proposal") for p in sites]
    t["Scenario basis"] = "Assumed damage fraction × building value; not expected loss"
    st.caption("FEMA ratings are relative county context, not parcel-level risk. Historical frequencies are not property damage probabilities; history methods are not directly comparable.")
    st.dataframe(t,hide_index=True,width="stretch")
    st.download_button("Export portfolio screening CSV", screening.csv_bytes(t.astype(object).where(pd.notna(t),None).to_dict("records")), "emberatlas_portfolio.csv", "text/csv", key=key)
    return results

def portfolio(compare=False):
    sites=S.workspace["sites"]
    banner("Site comparison" if compare else "My properties","Compare up to five properties at a time." if compare else "Review building values, nearby history and individual damage scenarios.")
    if S.get("acquisition_saved"):
        st.success(f"{S.pop('acquisition_saved')} reviewed candidate sites saved.")
    if len(sites)<(2 if compare else 1):
        st.info("Save sites from Property analysis or Acquisition screening, or explore three illustrative California locations.")
        button("Screen candidate CSV","Acquisition screening")
        if st.button("Explore examples"):
            if compare:S.examples=True
            else:
                demo=[{**new_site(*row,30),"demo":True,"valuation":{"basis":"Illustrative demo assumption","manual":True}} for row in DEMO]
                commit({**S.workspace,"sites":demo})
            st.rerun()
        button("Analyze a property","Property analysis")
        if not compare or not S.get("examples"):return
        sites=[{**new_site(*row,30),"demo":True,"valuation":{"basis":"Illustrative demo assumption","manual":True}} for row in DEMO]
        st.caption("Example comparison · Values and locations are illustrative.")
    if compare:
        chosen=st.multiselect("Locations",range(len(sites)),default=list(range(min(3,len(sites)))),format_func=lambda i:f"{i+1} · {sites[i]['name']}",max_selections=5)
        sites=[sites[i] for i in chosen]
        if len(sites)<2:return
    month_selector()
    if any(not p["value"] for p in sites):st.warning("Totals exclude unpriced properties. Open each property to complete its value.")
    cards(("Properties",len(sites),"Selected locations"),("Building value",f"${sum(p['value'] for p in sites):,.0f}","Combined"),("Scenario impact",f"${sum(p['value']*p['damage']/100 for p in sites):,.0f}","All selected scenarios together"))
    m=screening.summary([{**p,**county_context(p)} for p in sites])
    cards(("Higher-rated county sites",m["high_count"],"Top two FEMA classes"),
          ("Supplied / confirmed value",f"${m['high_value']:,.0f}" if m["priced"] else "Unavailable","In higher-rated counties, not expected loss"),
          ("Unrated sites",m["unrated_count"],"Requires additional review"))
    if not compare:
        a,b=st.columns(2)
        with a:button("Open due diligence & executive reports","Due diligence",primary=True)
        with b:button("Run bulk property analysis","Acquisition screening")
        # Export saved coordinates and supplied values to rescreen the portfolio.
        st.download_button("Download saved properties for bulk screening",screening.csv_bytes([{"name":p["name"],"address":"","latitude":p["lat"],"longitude":p["lon"],"building_value":p["value"] if p["value"] else "","damage_pct":p["damage"]} for p in sites if not p.get("rounded")]),"emberatlas-saved-properties.csv","text/csv")
    results=portfolio_table(sites)
    if compare:
        for national,title_text in [(True,"USFS · Nearby fire origins, 1992–2024"),(False,"California · County recurrence, 1976–2025")]:
            lines={p["name"]+" · "+str(i+1):p["curve"] for i,p in enumerate(results) if bool(p.get("nearby"))==national and p["curve"]}
            if lines:
                title(title_text)
                season(lines)
        st.caption("USFS counts nearby reported origins. The California model uses county perimeter centers. Different periods and methods prevent direct comparison.")
        return
    site=st.selectbox("Manage property",sites,format_func=lambda p:p["name"]+" · "+p["id"][:4])
    a,b,c=st.columns(3)
    with a:button("Open property","Property analysis",site)
    with b:button("Report","Reports",site)
    with c:
        with st.popover("Remove"):
            if st.button("Confirm removal"):
                commit({**S.workspace,"sites":[p for p in sites if p!=site]})
                if S.get("active",{} ) and S.active["id"]==site["id"]:S.active=None
                st.rerun()

@st.cache_data(ttl=600,show_spinner=False)
def latest():
    return feed.incidents()

def incident_page(alert=False):
    banner("Alert preferences" if alert else "Live incidents","NIFC wildfire point records · The feed may be delayed or incomplete. Follow official emergency instructions.")
    st.markdown("[US wildfire preparedness](https://www.ready.gov/wildfires) · [CAL FIRE incidents](https://www.fire.ca.gov/incidents) · [NIFC data](https://data-nifc.opendata.arcgis.com/) · [California emergency alerts](https://www.calalerts.org/signup.html)")
    sites=S.workspace["sites"]
    if alert:
        ready=bool(S.uid and ember_monitor.enabled())
        worker={}
        if ready:
            try:worker=accounts.monitor_status()
            except Exception:pass
        if not ready:st.info("In-app checks only. Email requires a verified account, configured private delivery and a scheduled worker.")
        elif not worker:st.warning("Email settings configured, but no successful worker heartbeat has been recorded.")
        else:
            st.caption("Private monitor: "+worker.get("status","Unknown")+" · Last attempt "+worker.get("checked","Unknown")+" · "+updates.fresh_label(worker.get("checked"),.5))
        if S.workspace.get("alerts") and not S.workspace.get("alerts_since"):
            st.info("Please confirm the alert preference again to establish your opt-in date.")
        with st.form("prefs"):
            radius=st.slider("Notification radius (miles)",1,100,S.workspace["radius"])
            enabled=st.checkbox("Email me once per newly discovered incident and saved property after opt-in",value=S.workspace["alerts"],disabled=not ready)
            if st.form_submit_button("Save preferences"):
                opting=enabled and ready
                since=(S.workspace.get("alerts_since") if S.workspace.get("alerts") else None) or updates.utc_now()
                commit({**S.workspace,"radius":radius,"alerts":opting,"alerts_since":since if opting else ""})
                st.success("Preferences saved.")
        if not sites:
            st.info("Save a property to check for nearby incidents.")
            button("Analyze property","Property analysis")
            return
    st.caption("Auto-refresh every 10 minutes while this page is open. This is not a background emergency service.")
    incident_panel(alert)
    if alert and sites:
        st.subheader("Hourly weather and drought")
        st.caption("Optional: sends the selected property coordinates to NWS and U.S. Drought Monitor. Readings are cached up to one hour and are not saved to your workspace; reports use explicitly prepared snapshots.")
        site=st.selectbox("Weather observation property",sites,format_func=lambda s:s["name"]+" · "+s["id"][:4],key="weather_site")
        if st.checkbox("Allow automatic hourly weather and drought checks while this page is open",key="auto_weather_"+site["id"]):
            live_weather(site)

@st.fragment(run_every="10m")
def incident_panel(alert=False):
    sites=S.workspace["sites"]
    if st.button("Refresh incident feed"):latest.clear()
    try:
        with st.spinner("Checking the federal incident feed…"):events,when=latest()
        S.last_incident_stamp=when
        S.last_incidents=events
        S.incident_failed=False
    except Exception:
        S.incident_failed=True
        st.warning("The current incident feed is unavailable. Check official links above. No current incident count can be inferred.")
        if not S.get("last_incident_stamp"):return
        events,when=S.get("last_incidents",[]),S.last_incident_stamp
        st.warning("Showing the last successful retrieval only; these records may no longer be current.")
    st.caption(f"Retrieved {when} · Cached up to 10 minutes. Records may remain listed after containment. Distances use reported points, not fire edges.")
    if not events:
        st.info("The last successful retrieval returned no matching records. This does not establish absence of fire. Check official sources.")
        return
    frame=pd.DataFrame(events)
    if sites:
        distances=np.array([feed.distance(p["lat"],p["lon"],frame.lat,frame.lon) for p in sites])
        frame["Nearest saved property"]=[sites[i]["name"] for i in distances.argmin(axis=0)]
        frame["Miles"]=distances.min(axis=0).round(1)
        if alert:frame=frame.loc[distances.min(axis=0)<=S.workspace["radius"]]
        frame=frame.sort_values("Miles")
    if frame.empty:
        st.info("No returned incident points within your radius.")
        return
    if not alert:
        region=st.selectbox("Incident state",["All"]+sorted(frame.state.unique()))
        if region!="All":frame=frame[frame.state==region]
    title(f"{len(frame)} reported wildfire locations")
    points=[dict(lat=e.lat,lon=e.lon,label=f"{e.name} · {e.county} · {e.state}",color=[255,120,60]) for e in frame.itertuples()]
    points.extend(dict(lat=s["lat"],lon=s["lon"],label=s["name"],color=[92,221,204]) for s in sites)
    if not alert and region=="All":
        map_view(points,38.8,-97.5,3)
        st.caption("Choose Alaska or Hawaii in the state filter to center those locations.")
    else:
        map_view(points,float(frame.lat.median()),float(frame.lon.median()),5)
    st.caption("Orange · wildfire records    /    Mint · saved properties")
    st.dataframe(frame.drop(columns=["id","lat","lon"]),hide_index=True,width="stretch")

@st.cache_data(ttl=3600,show_spinner=False)
def monitoring_weather(y,x):
    from datetime import timezone
    readings={}
    for group,fn in [("Weather",feed.weather),("Drought",feed.drought)]:
        try:readings[group]=fn(y,x)
        except Exception:readings[group]={"Status":"Unavailable"}
    return datetime.now(timezone.utc).isoformat(timespec="seconds"),readings

@st.fragment(run_every="1h")
def live_weather(site):
    if st.button("Refresh weather now"):monitoring_weather.clear()
    checked,readings=monitoring_weather(site["lat"],site["lon"])
    st.caption("Checked "+checked+" · Hourly while connected. Forecast period and drought publication date are shown when returned.")
    st.dataframe(pd.DataFrame([{"Source":g,"Indicator":k,"Reading":v} for g,result in readings.items() for k,v in result.items()]),hide_index=True,width="stretch")

def freshness_page():
    banner("Data freshness","Track when data was retrieved, what period it covers, and whether it is updated automatically.")
    meta=us.risk_metadata()
    status=updates.archive_status()
    stamp=S.get("last_incident_stamp")
    rows=[
        ["Federal live incidents","NIFC WFIGS current",stamp or "Not retrieved in this session","10 min while Live incidents / Alerts is open","Stale (last retrieval failed)" if S.get("incident_failed") else updates.fresh_label(stamp,0.25)],
        ["FEMA county ratings and loss","NRI: "+(meta["nri_version"] or "Release unknown"),meta["nri_checked"] or "Not recorded","Daily release check; exact county match required",updates.fresh_label(meta["nri_checked"],36)],
        ["California historical model","CAL FIRE / FRAP 1976–2025","Original bundled snapshot","Fixed baseline; no automatic rewrite","Historical baseline"],
        ["US nearby historical model","USFS FPA FOD 1992–2024","On property history request","Fixed record period","Historical baseline"],
        ["USFS hazard potential","2023 / 270 m","Per-site check timestamp","On request; versioned layer","Fixed release"],
        ["Land cover","NLCD 2021, contiguous US","Per-site check timestamp","On request; versioned layer","Fixed release"],
        ["Weather","NWS hourly forecast","Per-site check timestamp","Hourly while opted-in Alerts page open","Live source when requested"],
        ["Drought","U.S. Drought Monitor","Dated reading per site","Checked hourly with consent; publication cadence varies","Live source when requested"],
        ["Perimeter polygons / terrain","NIFC historical / AWS Terrain Tiles","Per-site check timestamp","On request; source coverage varies","Check on demand"],
        ["Fire stations / building valuation","Bundled station snapshot / mapped & reviewed value","Station vintage unrecorded; value check per site","Valuation on request; stations remain bundled","Mixed"]]
    for a in status:
        rows.insert(1,["Recent incident archive",f"NIFC WFIGS YTD {a['year']} ({a['count']:,} retained unique IDs)",a["checked"],"Daily public-source sync; separate from model",updates.fresh_label(a["checked"],36)])
    if not status:rows.insert(1,["Recent incident archive","NIFC WFIGS year-to-date","No successful archive retrieved","Daily public-source sync configured in repository","Pending first successful run"])
    for source,label in [("archive","Recent incident archive"),("nri","FEMA release check")]:
        try:
            attempt=updates.read_json(updates.UPDATE/f"status_{source}.json")
            if attempt.get("status")=="Failed":st.warning(label+" last attempt "+attempt.get("attempted","Unknown")+" failed. Last validated data retained: "+attempt.get("reason","Source unavailable"))
        except (OSError,ValueError,TypeError):pass
    st.dataframe(pd.DataFrame(rows,columns=["Dataset","Source / period","Last successful check (UTC)","Refresh policy","Status"]),hide_index=True,width="stretch")
    st.caption("A successful retrieval does not establish complete coverage or current conditions. Fixed models are intentionally not mixed with newer reported incident points. Scheduled jobs can be delayed; stale checks are labeled.")
    button("Open live incidents","Live incidents")

def checkout(product,site=""):
    if S.uid and os.getenv("STRIPE_SECRET_KEY") and os.getenv("APP_URL") and (product in accounts.prices() or (product=="Manage" and S.get("customer"))):
        if st.button("Manage billing" if product=="Manage" else "Review "+product+" on Stripe",key="buy"+product):
            try:
                url=accounts.pay(S.uid,st.user.email,product,site)
                st.link_button("Continue to secure billing",url)
            except Exception:st.error("Billing could not be opened. No purchase was confirmed.")
    else:st.caption("Checkout disabled · Preview")

def reports():
    banner("Property reports","Generate a commercial assessment with historical statistics, local conditions, regional loss, building damage scenarios, continuity planning and due diligence.")
    button("Create a portfolio executive brief","Due diligence",primary=True)
    sites=S.workspace["sites"]
    items={p["id"]:p for p in sites}
    if S.get("active"):items[S.active["id"]]=S.active
    if not items:
        button("Analyze a site first","Property analysis",primary=True)
        return
    ids=list(items)
    idx=ids.index(S.active["id"]) if S.get("active") and S.active["id"] in ids else 0
    choice=st.selectbox("Property",ids,index=idx,format_func=lambda k:items[k]["name"]+" · "+k[:4])
    month_selector()
    site=conditions.with_cached_context(items[choice],S.get("condition_cache",{}))
    p={**analyze(site),**county_context(site)}
    cards(("FEMA county rating" if p.get("nearby") else "Mapped hazard",p["zone"],location_label(p)),("Nearby years",p["local"],"Within five miles"),("Scenario",f"${p['loss']:,.0f}" if p["value"] else "Pending",f"{p['damage']}% damage"))
    if not p["value"]:
        st.info("Building value is pending. You can still download the assessment; financial damage amounts will be marked unavailable.")
        button("Set building value","Property analysis",items[choice])
    property_hazards(site)
    title("Prepare site conditions")
    condition_disclosure()
    status=conditions.readings_summary(site)
    if st.button("Refresh site conditions" if status["checked"] else "Prepare report with site conditions",type="primary"):
        site=fetch_site_conditions(site)
        p={**analyze(site),**county_context(site)}
        status=conditions.readings_summary(site)
    if status["checked"]:
        st.caption(f"Checked {status['checked']} · {status['available']} of {status['applicable']} applicable condition readings returned.")
        if site.get("context",{}).get("Scope"):st.caption(site["context"]["Scope"]+". Refresh to request all applicable site conditions.")
        readings=conditions.context_values(site)
        with st.expander("Preview site conditions",expanded=True):
            st.dataframe(pd.DataFrame([(label,readings[key]) for key,label in conditions.FIELDS],columns=["Indicator","Reading"]),hide_index=True,width="stretch")
        if status["available"]<status["applicable"]:
            st.warning("Some readings are unavailable. The PDF will identify missing or out-of-coverage data rather than assume a value.")
        stored=next((item for item in sites if item["id"]==choice),None)
        if stored and conditions.context_key(stored)==conditions.context_key(site) and stored.get("context")!=site.get("context"):
            if st.button("Save refreshed conditions to property"):
                updated=[{**item,"context":site["context"],**({"state":site["state"]} if site.get("state") else {})} if item["id"]==choice else item for item in sites]
                commit({**S.workspace,"sites":updated})
                st.success("Refreshed condition readings saved.")
    else:
        st.info("Prepare the report to retrieve site conditions for this property. No data requests are made until you click.")
        if not st.checkbox("Download a report without live site conditions",key="without_conditions_"+choice):
            button("Review property","Property analysis",site)
            return
    try:
        # Read only the bundled county dataset. No new external lookup.
        p["region_loss"]=us.report_region(site.get("fips") or us.locate(site["lat"],site["lon"]).get("fips"))
    except Exception:
        p["region_loss"]={}
    try:p["recent_archive"]=us.archive_for(site["lat"],site["lon"])
    except Exception:p["recent_archive"]=[]
    with st.expander("Optional business continuity assumptions"):
        st.caption("Report-only what-if inputs. No actual revenue, downtime or insurance recovery is inferred. Inputs stay in the current session and are not saved to your property.")
        if st.checkbox("Include my own disruption assumptions",key="continuity_"+choice):
            p["business_inputs"]={
                "daily_revenue":st.number_input("Normal daily revenue ($)",min_value=0.,value=None,step=100.,key="daily_revenue_"+choice),
                "closure_days":st.number_input("Assumed closure duration (days)",min_value=0,max_value=3650,value=None,key="closure_days_"+choice),
                "daily_extra_cost":st.number_input("Incremental expense per closure day ($)",min_value=0.,value=None,step=100.,key="daily_extra_"+choice)}
    if S.uid and os.getenv("STRIPE_SECRET_KEY") and S.tier=="Preview" and choice not in S.workspace.get("paid",[]):
        if choice not in {s["id"] for s in sites}:st.info("Save this site before purchasing a report.")
        else:checkout("Report",choice)
    else:
        st.download_button("Download commercial property assessment (PDF)",report(p),file_name=f"HazardScope-{choice[:8]}.pdf",mime="application/pdf",type="primary")
    button("Review property","Property analysis",site)

def account():
    banner("Account & plans","Choose a workspace size based on the number of properties you monitor.")
    st.write("Current plan",S.tier)
    st.caption("Illustrative monthly pricing. Confirm final pricing and terms on Stripe. Each account has an individual workspace.")
    for col,(name,price,limit) in zip(st.columns(3),[("Starter",49,5),("Professional",199,50),("Enterprise",999,1000)]):
        with col:
            with st.container(border=True):
                title(name)
                st.metric("Monthly",f"${price}")
                st.write(f"{limit:,} saved properties")
                st.caption("Acquisition screening · Review queue · Portfolio briefs")
                if name=="Starter":st.write("Individual workspace")
                if name in ("Professional","Enterprise"):st.write("View-only team sharing")
                if name=="Enterprise":st.caption("Read-only API when configured")
                if S.tier=="Preview":checkout(name)
    if S.uid and S.get("customer"):checkout("Manage")
    if not S.uid:
        st.info("This preview keeps your workspace in browser-session memory only. Customer accounts, email delivery and payments are disabled.")
    st.caption("No live emergency notification guarantee. Confirm site conditions with local authorities.")
    if S.workspace["sites"]:
        with st.expander("Workspace data"):
            st.download_button("Export properties",json.dumps(S.workspace["sites"],indent=2),"properties.json","application/json")
            if st.checkbox("Remove saved properties and disable alerts") and st.button("Clear workspace"):
                commit({**S.workspace,"sites":[],"alerts":False})
                S.active=None
                S.matches=[]
                st.rerun()

    if S.uid:
        with st.expander("Shared portfolios"):
            st.caption("View-only access for verified teammates. Refresh to check current memberships.")
            if st.button("Load shared portfolios"):
                try:
                    portfolios=accounts.shared_with(st.user.email)
                    if not portfolios:st.info("No shared portfolios.")
                    for owner,properties in portfolios.items():
                        st.text(owner)
                        if properties:portfolio_table(properties,key="shared_portfolio_"+str(owner))
                except Exception:st.warning("Shared portfolios could not be loaded.")
        with st.expander("Team access"):
            st.caption("Professional and Enterprise subscribers can grant view access to all saved locations and financial values. Enter verified work emails, one per line. Saving replaces the entire list.")
            with accounts.connect() as conn:
                existing=conn.execute("SELECT member FROM ember_shares WHERE owner=%s",(S.uid,)).fetchall()
            members=st.text_area("Authorized team members",value="\n".join(r[0] for r in existing))
            if st.button("Replace access list"):
                emails=[v.strip().lower() for v in members.splitlines() if v.strip()]
                if emails and S.tier not in ["Enterprise","Professional"]:st.error("Upgrade to share sites.")
                elif any(e.count("@")!=1 or " " in e for e in emails):st.error("Check email addresses.")
                else:
                    accounts.provision_team(S.uid,emails)
                    st.success("Access updated. No emails were sent.")
        if os.getenv("EMBER_API_URL"):
            with st.expander("Read-only portfolio API"):
                st.code("GET "+os.environ["EMBER_API_URL"].rstrip("/")+"/v1/properties")
                st.caption("Use a bearer token. Rotating the key immediately invalidates the previous one.")
                if S.tier=="Enterprise" and st.button("Generate or rotate key"):
                    st.code(accounts.api_key(S.uid,True))
                    st.warning("Store this token securely. It is shown only once.")
                if st.button("Revoke API access"):
                    accounts.api_key(S.uid,False)
                    st.success("Key revoked.")

def run():
    skin()
    admin=startup()
    nav(admin)
    S.is_admin=admin
    if S.page=="Risk explorer":
        pane=st.radio("Explore",["United States","California history","California dashboard"],horizontal=True,key="risk_scope")
        if pane=="California history":return
        if pane=="California dashboard":california_dashboard()
        else:
            us.dashboard(banner,cards,button)
            if S.workspace["sites"]:portfolio_table(S.workspace["sites"])
        st.stop()
    if S.page=="Business prospects" and admin:
        if st.radio("Directory",["National registry","California directory"],horizontal=True,key="which_db")=="National registry":
            us.directory(banner,cards,select_site,goto)
            st.stop()
        atlas.render()
        title("Open a directory location")
        st.caption("Use the account ID from the directory. Registration points are approximate. Verify the street address before relying on site checks.")
        code=st.text_input("Account ID",placeholder="ABC-00640860").strip()
        if st.button("Open in property analysis"):
            records=atlas.load_sites()
            if code in records.index:
                row=records.loc[code]
                select_site(row.Company,row.lat,row.lon,rounded=row.Stage=="Registered business")
                if S.get("active"):
                    goto("Property analysis")
                    st.rerun()
            else:st.warning("No saved directory match. Use the exact ID from the Account column.")
    elif S.page=="Pilot demo":sales.demo(banner,cards,title,button,us.locate,county_context)
    elif S.page=="Due diligence":sales.review(banner,cards,title,button,commit,county_context,location_label)
    elif S.page=="Acquisition screening":acquisition.render(banner,cards,title,button,map_view,commit,us.locate,feed.lookup,atlas.county_at,
        lambda row:bulk.inspect(row,feed.whp,feed.perimeters,ember_value.building,ember_value.use_for,ember_value.RATES))
    elif S.page=="Property analysis":property_page()
    elif S.page=="My properties":portfolio()
    elif S.page=="Site comparison":portfolio(True)
    elif S.page=="Reports":reports()
    elif S.page=="Live incidents":incident_page()
    elif S.page=="Alerts":incident_page(True)
    elif S.page=="Account":account()
    elif S.page=="All hazards":
        import hazard_view
        hazard_view.render(us,S.workspace["sites"],banner)
    elif S.page=="Data freshness":freshness_page()
    else:
        button("Compare all 18 natural hazards","All hazards",key="hazard_home")
        a,b=st.columns(2)
        with a:button("Explore the commercial demo","Pilot demo",primary=True)
        with b:button("Bulk property analysis","Acquisition screening")
        us.dashboard(banner,cards,button)
        if S.workspace["sites"]:portfolio_table(S.workspace["sites"])
    st.stop()

