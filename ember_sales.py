"""Commercial UI: separate sample pilot, review queue, and executive reports."""
from __future__ import annotations

import os
from urllib.parse import urlsplit

import pandas as pd
import streamlit as st

import ember_commercial as commercial
import ember_screen as screening
from ember_portfolio_report import executive_report, money


def overview(rows, cards):
    m = commercial.summarize(rows)
    cards(("Properties", f"{m['count']:,}", f"{m['reviewed']:,} marked reviewed"),
          ("Higher county rating", f"{m['higher']:,}", "Top two FEMA classes"),
          ("Unrated", f"{m['unrated']:,}", "Further review needed"),
          ("Building value", money(m["value"]), f"{m['priced']:,} priced sites"))
    cards(("Value in higher-rated counties", money(m["higher_value"]), "Not expected loss"),
          ("Value in unrated counties", money(m["unrated_value"]), "Available values only"),
          ("Illustrative damage impact", money(m["scenario"]), f"{m['scenario_count']:,} usable scenarios"))
    st.caption("Totals exclude missing inputs. Damage scenarios are gross assumed impacts, not forecasts or expected losses. County ratings are not parcel-level risk probabilities.")
    counts = pd.DataFrame({"County rating": list(m["by_rating"]), "Properties": list(m["by_rating"].values())})
    st.bar_chart(counts, x="County rating", y="Properties", x_label="FEMA wildfire risk rating", y_label="Property count")


def exports(rows, key, demo=False):
    a,b = st.columns(2)
    a.download_button("Download executive brief (PDF)", executive_report(rows, demo=demo),
                      "emberatlas-demo-brief.pdf" if demo else "emberatlas-portfolio-brief.pdf",
                      "application/pdf", key=key+"_pdf", type="primary", width="stretch")
    b.download_button("Download all properties (CSV)", screening.csv_bytes(commercial.display_records(rows)),
                      "emberatlas-demo-screening.csv" if demo else "emberatlas-review-queue.csv",
                      "text/csv", key=key+"_csv", width="stretch")
    st.caption("Reports include exposure concentration, value coverage, damage stress tests, geographic summaries, county sources and limitations. Private review notes are excluded. Only share actual property reports with authorized recipients.")


def demo(banner, cards, title, button, locate, county_context):
    banner("See EmberAtlas in action", "Screen candidate properties, organize follow-up, and give decision-makers a single portfolio brief.",
           "EmberAtlas / Commercial pilot")
    st.info("Demonstration only: fictional assets, approximate city pins, illustrative building values, and no customer data. County ratings are obtained from the bundled dataset, never fabricated.")
    a,b,c = st.columns(3)
    for col,heading,copy in [(a,"Acquisition teams","Review proposed sites and identify missing risk or value inputs."),
                             (b,"Property managers","Organize due diligence across a portfolio of existing properties."),
                             (c,"Executives","Share a concise exposure and follow-up brief with stakeholders.")]:
        with col:
            with st.container(border=True):
                title(heading); st.write(copy)
    if "commercial_demo" not in st.session_state:
        st.session_state.commercial_demo = commercial.demo_sites(locate)
    sites = st.session_state.commercial_demo
    rows = commercial.rows_for(sites, county_context)
    title("Example multi-state portfolio")
    overview(rows, cards)
    if not any(r["location_resolved"] for r in rows):
        st.warning("Bundled county data could not be accessed. Example locations are still shown as unmatched; no ratings are inferred.")
    table = pd.DataFrame(commercial.display_records(rows))
    st.dataframe(table[["Property","County location","FEMA county rating","Building value ($)","Review flags"]],
                 hide_index=True,width="stretch")
    exports(rows, "sales_demo", demo=True)
    with st.expander("Estimate the workflow value", expanded=True):
        st.caption("Illustrative labor-cost calculator. Enter your team's own workflow assumptions; savings have not been measured or guaranteed.")
        a,b,c,d = st.columns(4)
        sites_per_month = a.number_input("Sites reviewed / month",0,10000,25)
        before = b.number_input("Current minutes / site",0,1440,45)
        after = c.number_input("With EmberAtlas (assumed min / site)",0,1440,20)
        hourly = d.number_input("Labor cost / hour ($)",0.0,1000.0,60.0,step=5.0)
        fee = st.selectbox("Illustrative monthly subscription", [49,199,999],index=1,format_func=lambda n:f"${n}/month")
        result = commercial.workflow_estimate(sites_per_month,before,after,hourly,fee)
        cards(("Estimated time difference",f"{result['hours']:+.1f} hrs/mo","Current minus assumed new time"),
              ("Estimated labor-cost difference",f"${result['labor']:+,.0f}/mo","Not a measured saving"),
              ("After subscription fee",f"${result['after_fee']:+,.0f}/mo","Before other costs"))
    title("Run a pilot with your team")
    st.write("Start with five public or authorized example sites. Compare outputs against internal records and local hazard maps, time the review process, and decide whether a larger subscription is worthwhile. Use a private deployment before entering confidential information.")
    a,b = st.columns(2)
    with a: button("Start screening a CSV","Acquisition screening",primary=True)
    with b: button("Explore subscription plans","Account")
    pilot_url = os.getenv("EMBER_PILOT_URL","").strip()
    try:
        parsed = urlsplit(pilot_url)
        if parsed.scheme == "https" and parsed.netloc and not parsed.username and not parsed.password:
            st.link_button("Request a pilot or product demonstration",pilot_url,width="stretch")
    except ValueError:
        pass  # Invalid operator configuration does not break the demo.


def review(banner, cards, title, button, commit, county_context, location_label):
    S = st.session_state
    banner("Due diligence workspace", "Track what your team has reviewed, prioritize missing information, and prepare an executive brief.")
    sites = S.workspace["sites"]
    if not sites:
        st.info("Save an acquisition candidate or property to begin a review. Explore the demo without adding any example sites to your workspace.")
        a,b = st.columns(2)
        with a: button("Screen candidate properties","Acquisition screening",primary=True)
        with b: button("See example portfolio","Pilot demo")
        return
    rows = commercial.rows_for(sites,county_context)
    overview(rows,cards)
    if any(r["demo"] for r in rows):
        st.warning("This workspace contains example data. Do not use it for a real transaction.")
    title("Review queue")
    status = st.selectbox("Filter by review status", ["All statuses"]+list(commercial.STAGES))
    flagged = st.checkbox("Only properties with review flags")
    filtered = [r for r in rows if (status=="All statuses" or r["stage"]==status) and (not flagged or r["flags"])]
    if filtered:
        table=pd.DataFrame(commercial.display_records(filtered))
        st.dataframe(table[["Property","County location","FEMA county rating","Building value ($)","Review status (user marked)","Review steps marked","Review flags"]],
                     hide_index=True,width="stretch")
    else:
        st.info("No sites match this filter.")
    st.caption("Queue order is based on workflow status and missing inputs, then higher-rated counties. It does not rank the actual risk of structures.")
    title("Record a property review")
    site_by_id={s["id"]:s for s in sites}
    selected=st.selectbox("Choose a saved site",[r["id"] for r in rows],
                          format_func=lambda key: site_by_id[key]["name"]+" · "+location_label(site_by_id[key])+" · "+key[:6])
    site=site_by_id[selected]
    saved=commercial.review_state(site)
    with st.form("due_diligence_"+selected):
        stage=st.selectbox("Review status",commercial.STAGES,index=commercial.STAGES.index(saved["stage"]))
        checked=[key for key,label in commercial.CHECKS if st.checkbox(label,value=key in saved["checks"],key="review_"+selected+"_"+key)]
        note=st.text_area("Internal review note (optional)",value=saved["note"],max_chars=500,key="review_note_"+selected)
        st.caption("Checks record your own review actions; EmberAtlas does not certify that any site is safe or insurable. Notes stay in the workspace and follow its existing sharing permissions.")
        submitted=st.form_submit_button("Save review",type="primary")
    if submitted:
        try:
            updates=commercial.update_review(sites,selected,stage,checked,note)
            commit({**S.workspace,"sites":updates})
            if S.get("active") and S.active["id"]==selected:
                S.active={**S.active,"review":next(s["review"] for s in updates if s["id"]==selected)}
            S.review_saved=True
            st.rerun()
        except ValueError as e:
            st.error(str(e))
    if S.pop("review_saved",False):
        st.success("Review saved to your workspace.")
    button("Open detailed property analysis","Property analysis",site)
    title("Executive reporting")
    st.caption("Brief and CSV cover the full saved portfolio, regardless of the table filter. The PDF summarizes all sites and lists the first 12 in workflow order; the CSV lists every site.")
    exports(rows,"review")
