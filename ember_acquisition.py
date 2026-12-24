"""Streamlit acquisition workflow. All external address lookups require opt-in."""
import hashlib
import uuid

import pandas as pd
import streamlit as st

import ember_screen as screen
import ember_bulk as bulk

COLORS = {
    "Very High": [234, 93, 72], "Relatively High": [239, 152, 81],
    "Relatively Moderate": [244, 202, 121], "Relatively Low": [73, 170, 158],
    "Very Low": [39, 108, 123], "Unrated": [160, 170, 180],
}
LIMITS = {"Preview": 5, "Starter": 5, "Professional": 50, "Enterprise": 1000}


def render_bulk(title, cards, run, rows, fetch, digest, example=False):
    """One opt-in, bounded batch at a time; session results are retained by row."""
    S=st.session_state
    title("2 · Local property analysis")
    st.caption("Screen up to 20 sites per batch, starting with higher-rated counties. Only coordinates are sent to the public USFS wildfire hazard, NIFC historical perimeter and FEMA footprint services. No paid lookups. An approximate geocoded point is not a verified property.")
    checks=run.setdefault("bulk",{})
    m=bulk.summarize(rows,checks)
    permission=st.checkbox("Allow sending coordinates to the three public data sources",key="bulk_consent_"+digest[:12])
    todo=min(bulk.BATCH_LIMIT,m["pending"])
    retry_count=min(bulk.BATCH_LIMIT,m["partial"])
    a,b=st.columns(2)
    start=a.button(f"Check next {todo} properties" if todo else "All matched properties checked",
                   type="primary",disabled=not permission or todo==0,key="bulk_next_"+digest[:12])
    retry=b.button(f"Retry {retry_count} incomplete checks" if retry_count else "No incomplete checks",
                   disabled=not permission or retry_count==0,key="bulk_retry_"+digest[:12])
    if start or retry:
        bar=st.progress(0.0,text="Checking property evidence…")
        def progress(row_id,outcome,done,total):
            checks[row_id]=outcome
            S.acquisition_results=run
            bar.progress(done/total,text=f"Checked {done} of {total} sites in this batch")
        run["bulk"]=bulk.run_batch(rows,checks,fetch,retry=bool(retry and not start),progress=progress)
        S.acquisition_results=run
        bar.empty()
        checks=run["bulk"]
        m=bulk.summarize(rows,checks)
        st.success(f"Batch complete. {m['checked']:,} of {m['matched']:,} eligible sites have local check results.")
    cards(("Local checks",f"{m['checked']:,} / {m['matched']:,}","Results retained in this session"),
          ("Local evidence priority",f"{m['priority']:,}","High WHP or mapped perimeter"),
          ("Provisional cost scenarios",f"{m['proposals']:,}","Not confirmed building values"),
          ("Partial / failed checks",f"{m['partial']:,}","Retry incomplete sources"))
    if m["matched"]:
        st.progress(m["checked"]/m["matched"],text=f"{m['pending']:,} properties waiting for local checks")
    st.caption("Portfolio totals above use supplied values only. Proposed footprint-based construction costs are not added to those totals or used for loss scenarios. A mapped footprint, class or perimeter is not proof of damage or safety.")
    title("3 · Prioritized review queue")
    view=bulk.records(rows,checks,example=example)
    priorities=["All review priorities",*bulk.PRIORITIES]
    selected=st.selectbox("Filter review queue",priorities,key="bulk_filter_"+digest[:12])
    visible=[r for r in view if selected==priorities[0] or r["Review priority"]==selected]
    if visible:
        columns=["Property","State","County","Review priority","FEMA wildfire rating","USFS WHP class (270 m)",
                 "NIFC historical perimeter","Latest mapped perimeter year","Footprint match","Building value ($)",
                 "Provisional construction scenario ($)","Local check status","Review flags"]
        st.dataframe(pd.DataFrame(visible)[columns],hide_index=True,width="stretch",height=min(610,70+35*len(visible)))
    else:st.info("No properties match this filter.")
    st.download_button("Export complete bulk review CSV",screen.csv_bytes(view),"emberatlas-bulk-review.csv","text/csv",
                       key="bulk_csv_"+digest[:12])
    st.caption("Export includes all rows, even unresolved or not-yet-checked sites, with source URLs, timestamps, match status, cost assumptions and review flags. Priority is a due-diligence workflow, not a parcel risk ranking.")
    return checks


def render(banner, cards, title, button, map_view, commit, locate, lookup, ca_county, bulk_fetch=None):
    S = st.session_state
    banner("Bulk property analysis", "Screen up to 1,000 candidate properties, add local evidence and tentative building costs, then export a prioritized due-diligence queue.",
           "EmberAtlas / Portfolio intelligence")
    st.caption("County screening is a first-pass due-diligence tool, not a parcel hazard map, insurance decision or probability of loss.")
    st.download_button("Download CSV template", screen.TEMPLATE, "emberatlas-acquisition-template.csv", "text/csv")
    if bulk_fetch:
        st.download_button("Download public business test addresses", bulk.PUBLIC_CSV, "emberatlas-public-business-examples.csv", "text/csv")
        mode=st.radio("Location input",["Upload your CSV","Explore example portfolio"],horizontal=True,key="bulk_input_mode")
    else:mode="Upload your CSV"
    st.markdown("**Upload candidate sites** — up to 1,000 rows. Include a name, latitude and longitude or a US street address. Building replacement values and assumed damage percentages are optional. Blank damage assumptions default to 30%.")
    example=mode=="Explore example portfolio"
    if example:
        raw=bulk.EXAMPLE_CSV.encode()
        st.info("Example portfolio: fictional property labels at public test coordinates. The source readings are live, but no actual customer portfolio or verified property value is implied.")
    else:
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
    if address_count > screen.MAX_ADDRESS_ROWS:
        st.info(f"Address-only lists are geocoded in batches of {screen.MAX_ADDRESS_ROWS}; continue from each completed batch without re-uploading. Coordinates are screened together.")
    if st.button("Screen candidates", type="primary", disabled=not rows):
        S.pop("acquisition_results", None)
        with st.spinner("Matching counties and screening candidate sites…"):
            try:
                results = screen.screen_rows(rows, locate, None)
                if consent and address_count:
                    results=[{**r,"status":"Address lookup pending"} if r["status"]=="Address lookup not enabled" else r for r in results]
                    results=screen.resolve_pending(results,locate,lookup)
                S.acquisition_results = {"digest": digest, "results": results}
            except ValueError as e:
                st.error(str(e))
    run = S.get("acquisition_results", {})
    if run.get("digest") != digest:
        return
    results = run["results"]
    remaining=sum(r["status"] in ("Address lookup pending","Address lookup not enabled") for r in results)
    if remaining:
        st.caption(f"{remaining:,} address-only locations remain unresolved.")
        if st.button(f"Resolve next {min(remaining,screen.MAX_ADDRESS_ROWS)} addresses",disabled=not consent,key="address_next_"+digest[:12]):
            with st.spinner("Matching the next address batch…"):
                results=screen.resolve_pending(results,locate,lookup)
                run["results"]=results
                S.acquisition_results=run
    matched = screen.ready(results)
    m = screen.summary(matched)
    title("1 · County screening results")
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
    st.caption("Source: " + screen.SOURCE + ". Each result carries its available source version. " + screen.LIMITATION)
    st.markdown("[FEMA National Risk Index](https://hazards.fema.gov/nri/)")
    bulk_checks=render_bulk(title,cards,run,results,bulk_fetch,digest,example) if bulk_fetch else {}
    if not matched:
        return
    title("Save reviewed candidates")
    sites = S.workspace["sites"]
    keys = {screen.site_key(s) for s in sites}
    candidates = {r["row"]: r for r in matched if screen.site_key(r) not in keys}
    # Explicitly attach a repeat bulk run to existing properties, without changing
    # their valuation, review status, or full-condition snapshot.
    existing_rows={screen.site_key(r):r for r in matched if bulk.result_for(r,bulk_checks)}
    existing={s["id"]:s for s in sites if screen.site_key(s) in existing_rows}
    if existing and bulk_fetch:
        st.markdown("**Update existing saved properties with this bulk evidence**")
        existing_choices=st.multiselect("Saved properties to update",list(existing),
            format_func=lambda i:existing[i]["name"]+" · "+i[:5],key="bulk_existing_"+digest[:12])
        if st.button("Attach completed bulk evidence",disabled=not existing_choices,key="bulk_attach_"+digest[:12]):
            updated=[bulk.attach(s,existing_rows[screen.site_key(s)],bulk_checks) if s["id"] in existing_choices else s for s in sites]
            commit({**S.workspace,"sites":updated})
            st.success(f"Attached bulk evidence to {len(existing_choices)} existing properties. Confirmed values unchanged.")
            sites=updated

    available = max(0, LIMITS[S.tier] - len(sites))
    st.caption(f"{available:,} available saved-property slots on your {S.tier} plan. {len(matched)-len(candidates):,} already in workspace. Saving retains input coordinate and supplied value basis, plus available bulk evidence and footprint candidates. Provisional construction estimates remain unconfirmed.")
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
            additions=[bulk.attach(site,candidates[i],bulk_checks) for site,i in zip(additions,chosen)]
            if example:
                for site in additions:
                    site["demo"]=True
                    if site["value"]:site["valuation"]={"basis":"Illustrative demo assumption","manual":True}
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
