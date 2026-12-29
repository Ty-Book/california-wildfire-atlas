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
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import landscape, letter
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, LongTable, TableStyle
    from xml.sax.saxutils import escape
    buf=io.BytesIO()
    doc=SimpleDocTemplate(buf,pagesize=landscape(letter),leftMargin=24,rightMargin=24,
                          topMargin=28,bottomMargin=32)
    styles=getSampleStyleSheet()
    cell=ParagraphStyle("Cell",fontName="Helvetica",fontSize=8,leading=10,splitLongWords=True)
    head=ParagraphStyle("Header",parent=cell,fontName="Helvetica-Bold",textColor=colors.white)
    def para(value,style=cell):
        return Paragraph(escape(str(value)),style)
    def fmt(value):
        if pd.isna(value):return "Unavailable"
        if isinstance(value,str):return value
        return format(value,",.2f") if abs(value)>=1 else format(value,".5g")
    story=[para("HazardScope / "+title,styles["Title"]),para(source,styles["Normal"]),Spacer(1,12)]
    headers=[para(c,head) for c in frame.columns]
    rows=[headers]+[[para(fmt(v)) for v in row] for row in frame.itertuples(index=False,name=None)]
    if len(headers):
        table=LongTable(rows,colWidths=[doc.width/len(headers)]*len(headers),repeatRows=1)
        table.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor("#173747")),
            ("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.white,colors.HexColor("#edf3f5")]),
            ("VALIGN",(0,0),(-1,-1),"TOP"),("BOTTOMPADDING",(0,0),(-1,-1),6)]))
        story.append(table)
    story.extend([Spacer(1,12),para("Sources and limitations",styles["Heading2"])])
    story.extend(para(line,styles["Normal"]) for line in [*notes,"Source: "+h.u.NRI])
    def footer(canvas,document):
        canvas.setFont("Helvetica",8)
        canvas.drawString(24,16,"HazardScope | County screening, not property loss prediction")
        canvas.drawRightString(768,16,f"Page {document.page}")
    doc.build(story,onFirstPage=footer,onLaterPages=footer)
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
