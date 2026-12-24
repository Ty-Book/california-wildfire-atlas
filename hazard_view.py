"""HazardScope county and portfolio screening."""
import io
import pandas as pd
import streamlit as st
import hazards as h

COLUMNS=["Rating","Score","Events","Annualized frequency","Total EAL ($)","Building EAL ($)","Buildings exposed ($)","Agriculture EAL ($)"]
NOTE="County screening only. Scores are relative, not probabilities. Expected annual loss (EAL) covers the county, not an individual property."
UNITS="Frequency units and observation periods vary by hazard. Blank metrics are unavailable or inapplicable. Total EAL can include population equivalents."

@st.cache_data(max_entries=2)
def snapshot(modified):
    return h.u.read_json(h.PATH)

@st.cache_data(ttl=86400,show_spinner="Validating FEMA coverage across all counties…")
def first_snapshot():
    return h.validate(*h.download())

def brief(frame, title, source, notes):
    from reportlab.pdfgen.canvas import Canvas
    from reportlab.lib.pagesizes import landscape,letter
    buf=io.BytesIO()
    pdf=Canvas(buf,pagesize=landscape(letter))
    pdf.setFillColorRGB(.06,.16,.22)
    pdf.rect(0,525,792,87,fill=1,stroke=0)
    pdf.setFillColorRGB(1,1,1)
    pdf.setFont("Helvetica-Bold",19)
    pdf.drawString(26,574,"HazardScope   /   "+title)
    pdf.setFont("Helvetica",10)
    pdf.drawString(26,546,source)
    widths=([95,104,44,53,67,89,89,100,85] if len(frame.columns)==9 else [125,48,48,120,105,110,155])
    headers=["Hazard","Rating","Score","Events","Ann. freq.","Total EAL $","Building EAL $","Exposed bldgs $","Ag. EAL $"] if len(widths)==9 else frame.columns
    for i,row in enumerate([headers,*frame.itertuples(index=False,name=None)]):
        y=500-i*20
        pdf.setFillColorRGB(*((.87,.93,.95) if i%2==0 else (1,1,1)))
        pdf.rect(20,y-6,752,20,fill=1,stroke=0)
        pdf.setFillColorRGB(.06,.16,.22)
        x=26
        for value,w in zip(row,widths):
            label="-" if pd.isna(value) else str(value) if isinstance(value,str) else (format(value,",.2f") if abs(value)>=1 else format(value,".5g"))
            font="Helvetica" if i else "Helvetica-Bold"
            pdf.setFont(font,min(8.5,(w-4)/max(1,pdf.stringWidth(label,font,1))))
            pdf.drawString(x,y,label)
            x+=w
    pdf.setFont("Helvetica",9)
    for i,line in enumerate([*notes,"Source: "+h.u.NRI]):
        pdf.drawString(26,109-i*16,line)
    pdf.save()
    return buf.getvalue()

def export(frame,label,meta,notes,key):
    st.dataframe(frame,hide_index=True,width="stretch")
    for line in notes:
        st.caption(line)
    a,b=st.columns(2)
    a.download_button("Download PDF",brief(frame,label,meta,notes),"HazardScope-"+key+".pdf","application/pdf",key=key+"_pdf")
    b.download_button("Download CSV",frame.assign(Scope=label,Release=meta,Source=h.u.NRI,Limitations=" ".join(notes)).to_csv(index=False),
                      "HazardScope-"+key+".csv","text/csv",key=key+"_csv")

def render(us,sites,banner):
    banner("HazardScope","Compare 18 natural hazards across US counties and saved properties.")
    import site_hazards
    with st.expander("Site checks · flood, shaking, alerts, storm tracks and mitigation"):
        site_hazards.render(sites)
    if h.PATH.with_suffix(".status.json").exists() and h.u.read_json(h.PATH.with_suffix(".status.json"))["status"]=="Failed":
        st.warning("Latest FEMA refresh failed. Only previously validated results can be displayed.")
    try:
        data=snapshot(h.PATH.stat().st_mtime_ns) if h.PATH.exists() else first_snapshot()
    except Exception:
        st.warning("No validated county snapshot available. Site checks above remain independent.")
        return
    rows=data["rows"]
    table=us.risk()
    if data["source"]!=h.u.NRI or data["fields"]!=h.FIELDS or set(rows)!=set(table.index):
        st.error("Snapshot mismatch. Refresh FEMA data before using this screen.")
        return
    meta=f'FEMA National Risk Index | {data["version"]} | Checked {data["checked"]} | {h.u.fresh_label(data["checked"],36)}'
    st.caption(meta)
    labels={k:f"{r.NAMELSAD}, {r.STUSPS} ({k})" for k,r in table.iterrows()}
    matches=[]
    for site in sites:
        code=site.get("fips")
        if code not in rows:
            try:code=us.locate(site["lat"],site["lon"])["fips"]
            except (KeyError,ValueError,TypeError):code=None
        matches.append((code,site.get("value")))
    local,comparison,book=st.tabs(["County & property","National comparison","Portfolio"])
    with local:
        choices=[i for i,(k,_) in enumerate(matches) if k in rows]
        pick=st.selectbox("Saved property",[None]+choices,format_func=lambda i:"Browse counties" if i is None else str(sites[i]["name"]))
        code=matches[pick][0] if pick is not None else st.selectbox("County",sorted(labels,key=labels.get),format_func=labels.get)
        st.subheader(labels[code])
        frame=pd.DataFrame([[name,*rows[code][k]] for k,name in h.HAZARDS.items()],columns=["Hazard",*COLUMNS])
        frame=frame.sort_values("Total EAL ($)",ascending=False)
        export(frame,labels[code],meta,[NOTE,UNITS,"Frequencies are FEMA source values. PDF numbers are rounded. Use CSV for full precision."],"county")
    with comparison:
        hazard=st.selectbox("Hazard",list(h.HAZARDS),format_func=h.HAZARDS.get)
        national=pd.DataFrame([[labels[k],*v[hazard]] for k,v in rows.items()],columns=["County",*COLUMNS])
        rated=national.Rating.isin(h.RATED)
        losses=national["Total EAL ($)"]
        st.write(f"{rated.sum():,} rated counties of {len(rows):,} · {losses.count():,} with loss estimates · ${losses.sum():,.0f} combined county EAL")
        st.caption(NOTE+" "+UNITS)
        st.dataframe(national.sort_values("Total EAL ($)",ascending=False),hide_index=True,width="stretch")
        st.download_button("Download county comparison",national.assign(Hazard=h.HAZARDS[hazard],Release=meta,Source=h.u.NRI).to_csv(index=False),"HazardScope-"+hazard+".csv","text/csv")
    with book:
        if matches:
            st.write(f"{len(matches)} saved sites · {len(matches)-len(choices)} unmatched")
            export(pd.DataFrame(h.portfolio(rows,matches)),"Saved portfolio",meta,
                   [NOTE,"High includes Relatively High and Very High. Values are saved building inputs, including any estimates or demo values.",
                    "Each site can appear under multiple hazards. Do not sum across rows. Unrated includes inapplicable counties."],"portfolio")
        else:st.info("Save properties to compare portfolio exposure.")
