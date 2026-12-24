"""Streamlit acquisition workflow. All external address lookups require opt-in."""
import hashlib
import uuid

import pandas as pd
import streamlit as st

import ember_screen as screen

COLORS = {
    "Very High": [234, 93, 72], "Relatively High": [239, 152, 81],
    "Relatively Moderate": [244, 202, 121], "Relatively Low": [73, 170, 158],
    "Very Low": [39, 108, 123], "Unrated": [160, 170, 180],
}
LIMITS = {"Preview": 5, "Starter": 5, "Professional": 50, "Enterprise": 1000}


def render(banner, cards, title, button, map_view, commit, locate, lookup, ca_county):
    S = st.session_state
    banner("Acquisition screening", "Screen a list of candidate properties, prioritize county-level exposure and save the sites you want to investigate.",
           "EmberAtlas / Portfolio intelligence")
    st.caption("County screening is a first-pass due-diligence tool, not a parcel hazard map, insurance decision or probability of loss.")
    st.download_button("Download CSV template", screen.TEMPLATE, "emberatlas-acquisition-template.csv", "text/csv")
    st.markdown("**Upload candidate sites** — up to 1,000 rows. Include a name, latitude and longitude or a US street address. Building replacement values and assumed damage percentages are optional. Blank damage assumptions default to 30%.")
    upload = st.file_uploader("Property CSV", type=["csv"], key="acquisition_file")
    if upload is None:
        S.pop("acquisition_results", None)
        return
    if upload.size > screen.MAX_BYTES:
        st.error("File exceeds 1 MB. Split it into smaller files.")
        return
    raw = upload.getvalue()
    digest = hashlib.sha256(raw).hexdigest()
    try:
        rows, errors = screen.parse_csv(raw)
    except ValueError as e:
        st.error(str(e))
        return
    address_count = sum(r["lat"] is None for r in rows)
    if errors:
        st.warning(f"{len(errors):,} invalid rows will not be screened. Correct these in your CSV.")
        st.dataframe(pd.DataFrame(errors), hide_index=True, width="stretch")
        st.download_button("Download row errors", screen.csv_bytes(errors), "emberatlas-row-errors.csv", "text/csv")
    st.caption(f"{len(rows):,} valid rows · {address_count:,} require address lookup. Coordinate-based screening uses bundled county data locally.")
    consent = st.checkbox("Allow sending address-only rows to the US Census geocoder", key="acquisition_census")
    if address_count > screen.MAX_ADDRESS_ROWS and consent:
        st.warning(f"Address lookup is limited to {screen.MAX_ADDRESS_ROWS} rows per run. Use coordinates or split the address list.")
    if st.button("Screen candidates", type="primary", disabled=not rows or (consent and address_count > screen.MAX_ADDRESS_ROWS)):
        S.pop("acquisition_results", None)
        with st.spinner("Matching counties and screening candidate sites…"):
            try:
                results = screen.screen_rows(rows, locate, lookup if consent else None)
                S.acquisition_results = {"digest": digest, "results": results}
            except ValueError as e:
                st.error(str(e))
    run = S.get("acquisition_results", {})
    if run.get("digest") != digest:
        return
    results = run["results"]
    matched = screen.ready(results)
    m = screen.summary(matched)
    title("Screening results")
    cards(("County matched", f"{len(matched):,} / {len(results):,}", "Review before saving"),
          ("Higher county rating", f"{m['high_count']:,}", "Top two FEMA classes"),
          ("Unrated", f"{m['unrated_count']:,}", "Not evidence of low risk"),
          ("Unresolved", f"{len(results)-len(matched):,}", "Excluded from matched totals"))
    cards(("Supplied values", f"${m['building_value']:,.0f}" if m["priced"] else "Unavailable", f"{m['priced']:,} of {len(matched):,} matched sites"),
          ("Higher-rated value", f"${m['high_value']:,.0f}" if m["priced"] else "Unavailable", "Supplied values only"),
          ("Unrated value", f"${m['unrated_value']:,.0f}" if m["priced"] else "Unavailable", "Supplied values only"),
          ("Damage scenario", f"${m['scenario']:,.0f}" if m["priced"] else "Unavailable", "Assumed damage × supplied value"))
    st.caption("Financial totals exclude sites without a positive building value and all unmatched rows. Scenario impacts are illustrative gross impacts, not expected losses.")
    if matched:
        dist = pd.DataFrame({"County rating": list(screen.RATINGS), "Properties": [m["by_rating"].get(r, 0) for r in screen.RATINGS]})
        st.bar_chart(dist, x="County rating", y="Properties", x_label="FEMA relative rating", y_label="Matched properties")
        geography = st.selectbox("Map state", sorted({r["state"] for r in matched}), key="acquisition_map_"+digest[:12])
        points = [dict(lat=r["lat"], lon=r["lon"], color=COLORS[r["rating"]],
                       label=f"{r['name']} · {r['place']} · {r['rating']}" + (f" · Score {r['score']:.1f}/100" if r["score"] is not None else ""))
                  for r in matched if r["state"] == geography]
        map_view(points, sum(r["lat"] for r in points)/len(points), sum(r["lon"] for r in points)/len(points), zoom=4)
        st.caption("Red / orange · higher county rating; yellow · moderate; teal / blue · lower; gray · unrated. Each point is an input or approximate matched coordinate.")
    view = screen.result_rows(results)
    st.dataframe(pd.DataFrame(view), hide_index=True, width="stretch")
    st.download_button("Export screening results with sources", screen.csv_bytes(view), "emberatlas-acquisition-screening.csv", "text/csv")
    st.caption("Source: " + screen.SOURCE + ". Exact snapshot release is not recorded. " + screen.LIMITATION)
    st.markdown("[FEMA National Risk Index](https://hazards.fema.gov/nri/)")
    if not matched:
        return
    title("Save reviewed candidates")
    sites = S.workspace["sites"]
    keys = {screen.site_key(s) for s in sites}
    candidates = {r["row"]: r for r in matched if screen.site_key(r) not in keys}
    available = max(0, LIMITS[S.tier] - len(sites))
    st.caption(f"{available:,} available saved-property slots on your {S.tier} plan. {len(matched)-len(candidates):,} already in workspace. Saving also retains the input coordinate basis and supplied value basis.")
    if not candidates or not available:
        button("Open saved portfolio", "My properties")
        return
    chosen = st.multiselect("Reviewed properties to save", list(candidates),
                            format_func=lambda i: f"{candidates[i]['name']} · {candidates[i]['place']}",
                            max_selections=min(available, len(candidates)), key="acquisition_select_"+digest[:12])
    confirm = st.checkbox("I reviewed the matching locations and understand county-level limitations", key="acquisition_review_"+digest[:12])
    if st.button("Save selected properties", type="primary", disabled=not chosen or not confirm):
        # Keep the workspace unchanged if any selected property cannot be prepared.
        try:
            additions = [screen.saved_site(candidates[i], uuid.uuid4().hex,
                         ca_county(candidates[i]["lon"], candidates[i]["lat"]) if candidates[i]["state"] == "CA" else None)
                         for i in chosen]
        except Exception:
            st.error("Could not prepare the selected locations. Nothing was saved.")
        else:
            if len(sites) + len(additions) > LIMITS[S.tier]:
                st.error("Workspace capacity changed; reload and select fewer properties.")
            else:
                commit({**S.workspace, "sites": sites + additions})
                S.page = "My properties"
                S.acquisition_saved = len(additions)
                st.rerun()
