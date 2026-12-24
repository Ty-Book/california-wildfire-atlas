"""Printable portfolio executive brief; all generation is local and in memory."""
from datetime import datetime, timezone
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak

import ember_commercial as commercial
from ember_report_stats import portfolio_stats, percent

NAVY = colors.HexColor("#112837")
TEAL = colors.HexColor("#036D68")
GREY = colors.HexColor("#475D6A")
LIGHT = colors.HexColor("#EAF3F1")


def money(value):
    return "Unavailable" if value is None else f"${value:,.0f}"


def executive_report(rows, demo=False):
    if not rows:
        raise ValueError("Add at least one property before creating a brief.")
    out = BytesIO()
    doc = SimpleDocTemplate(out, pagesize=(612, 792), leftMargin=36, rightMargin=36,
                            topMargin=65, bottomMargin=50, title="EmberAtlas portfolio review")
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name="EAHeader", fontName="Helvetica-Bold", fontSize=23, leading=28,
                              textColor=NAVY, spaceAfter=9))
    styles.add(ParagraphStyle(name="EASection", fontName="Helvetica-Bold", fontSize=14, leading=18,
                              textColor=NAVY, spaceBefore=14, spaceAfter=7))
    styles.add(ParagraphStyle(name="EABody", fontName="Helvetica", fontSize=10, leading=14,
                              textColor=GREY, spaceAfter=7, splitLongWords=1))
    styles.add(ParagraphStyle(name="EACell", fontName="Helvetica", fontSize=9, leading=12,
                              textColor=NAVY, splitLongWords=1))
    styles.add(ParagraphStyle(name="EATableHeader", fontName="Helvetica-Bold", fontSize=9,
                              leading=12, textColor=colors.white))
    styles.add(ParagraphStyle(name="EAValue", fontName="Helvetica-Bold", fontSize=17, leading=21,
                              textColor=TEAL, spaceAfter=2))
    def p(text, style="EABody"):
        # The data is customer-controlled; never interpret it as ReportLab markup.
        return Paragraph(escape(str(text)), styles[style])
    show_demo = bool(demo or any(r.get("demo") for r in rows))
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d UTC")
    def frame(c, d):
        c.setFillColor(NAVY); c.rect(0, 747, 612, 45, stroke=0, fill=1)
        c.setFillColor(colors.white); c.setFont("Helvetica-Bold", 12)
        c.drawString(36, 764, "EMBERATLAS  /  PORTFOLIO INTELLIGENCE")
        c.setFillColor(colors.HexColor("#FFAD78"))
        c.setFont("Helvetica-Bold", 9)
        c.drawRightString(576, 764, "CONTAINS EXAMPLE DATA" if show_demo else "CONFIDENTIAL WORKING BRIEF")
        c.setStrokeColor(colors.HexColor("#CADADD")); c.line(36, 39, 576, 39)
        c.setFillColor(GREY); c.setFont("Helvetica", 8)
        c.drawString(36, 25, "Screening only - not a parcel risk probability, appraisal or safety determination")
        c.drawRightString(576, 25, f"Page {d.page}")
    m = commercial.summarize(rows)
    flow = [p("Executive portfolio review", "EAHeader"),
            p("Prepared " + stamp + ". Fictional assets and/or illustrative values are included; not an actual customer portfolio."
              if show_demo else "Prepared " + stamp + ". Review status and financial inputs are customer-provided."),
            p("Portfolio overview", "EASection")]
    def tile(label, value, note):
        return [p(label), p(value, "EAValue"), p(note)]
    overview = Table([[tile("Properties", str(m["count"]), f'{m["reviewed"]} marked reviewed'),
                       tile("Higher county rating", str(m["higher"]), "Top two FEMA classes"),
                       tile("Unrated properties", str(m["unrated"]), "Requires further review")],
                      [tile("Building value", money(m["value"]), f'{m["priced"]}/{m["count"]} priced'),
                       tile("Value in higher-rated counties", money(m["higher_value"]), "Not expected loss"),
                       tile("Illustrative damage impact", money(m["scenario"]), f'{m["scenario_count"]}/{m["count"]} usable scenarios')]],
                     colWidths=[180, 180, 180], hAlign="LEFT")
    overview.setStyle(TableStyle([("BACKGROUND", (0,0),(-1,-1),LIGHT),("VALIGN",(0,0),(-1,-1),"TOP"),
                                  ("BOX",(0,0),(-1,-1),.5,colors.white),("INNERGRID",(0,0),(-1,-1),2,colors.white),
                                  ("LEFTPADDING",(0,0),(-1,-1),9),("TOPPADDING",(0,0),(-1,-1),8)]))
    flow += [overview, p("Building totals cover available inputs only. Gross illustrative impact equals building value multiplied by each selected assumed damage fraction. It is not expected loss, insured loss, or a forecast."),
             p("County rating distribution", "EASection")]
    dist = [[p("Relative wildfire rating", "EATableHeader"),p("Properties", "EATableHeader")]]
    dist += [[p(r,"EACell"),p(n,"EACell")] for r,n in m["by_rating"].items()]
    def table(rows, widths):
        t=Table(rows, colWidths=widths, repeatRows=1, hAlign="LEFT")
        t.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),NAVY),("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.white,LIGHT]),
                               ("VALIGN",(0,0),(-1,-1),"TOP"),("BOTTOMPADDING",(0,0),(-1,-1),6),
                               ("TOPPADDING",(0,0),(-1,-1),6)]))
        return t
    flow += [table(dist,[400,140]), p("Source: FEMA National Risk Index | "+"; ".join(sorted({r.get("nri_vintage") or "Original bundled snapshot; release date unrecorded" for r in rows}))+" | https://hazards.fema.gov/nri/")]
    stats=portfolio_stats(rows)
    flow += [PageBreak(),p("Exposure and data coverage","EAHeader"),
             p("Monetary concentration uses the available building inputs only; estimates may include user-supplied or modeled amounts. Local evidence is counted separately from county ratings."),
             table([[p(x,"EATableHeader") for x in ("Portfolio indicator","Result","Interpretation")]]+
                   [[p(x,"EACell") for x in r] for r in [
                       ("Price coverage",f'{stats["priced"]}/{m["count"]} ({percent(stats["priced"],m["count"])})',"Building input present, not verified appraisal"),
                       ("Higher county rating",f'{m["higher"]}/{m["count"]} ({percent(m["higher"],m["count"])})',"Top two FEMA rating classes"),
                       ("Local evidence priority",f'{stats["local_count"]}/{m["count"]}',"High/very high WHP or mapped perimeter intersection"),
                       ("Local evidence coverage",f'{stats["local_checked"]}/{m["count"]}',"At least one usable WHP or perimeter result; not a full site check"),
                       ("Building value with local evidence priority",money(stats["local_value"]),"Available inputs only; not expected loss"),
                       ("Higher county value share",percent(stats["high_value"],stats["total"]) if stats["high_value"] is not None and stats["total"] else "Unavailable","Share of priced portfolio, not estimated loss"),
                       ("Top five value concentration",percent(stats["top_value"],stats["total"]) if stats["top_value"] is not None and stats["total"] else "Unavailable","Share of available building value"),
                       ("Open reviews / completed checks",f'{stats["open"]} open / {stats["checks_complete"]} all 4',"User-marked review steps, not independently certified")]], [190,135,215]),
             p("Uniform building damage stress tests","EASection"),
             table([[p(x,"EATableHeader") for x in ("Assumed damage","Gross impact on priced sites","Scope")]]+
                   [[p(f"{d}%","EACell"),p(money(stats["total"]*d/100 if stats["total"] is not None else None),"EACell"),
                     p(f'{stats["priced"]} priced sites',"EACell")] for d in (10,25,50,100)],[140,230,170]),
             p("Uniform stress test applies the same assumed fraction to all available building values. No probability, correlated fire-event model, contents, interruption or insurance coverage is included."),
             PageBreak(),p("Geographic and asset concentration","EAHeader"),
             p("States are based on saved state codes. Missing states appear as Unknown. Higher-rated sites use county context only."),
             table([[p(x,"EATableHeader") for x in ("State","Sites","Higher rated","Priced","Building value")]]+
                   [[p(x,"EACell") for x in (state,g["count"],g["higher"],g["priced"],money(g["value"]))]
                    for state,g in sorted(stats["groups"].items())],[100,70,100,70,200]),
             p("Largest building inputs (up to five)","EASection"),
             table([[p(x,"EATableHeader") for x in ("Property / county","Building value","Share of priced value")]]+
                   [[p(r["name"]+" / "+r["place"],"EACell"),p(money(r["value"]),"EACell"),p(percent(r["value"],stats["total"]),"EACell")] for r in stats["top"]],[270,140,130]) if stats["top"] else p("No usable building inputs."),
             PageBreak(), p("Property review queue", "EAHeader"),
             p("Up to 12 sites shown in workflow order: open reviews with missing inputs first, then local mapped evidence, higher-rated counties, and other locations. The order is not a parcel risk ranking. Export CSV for all properties. Review status is a user attestation, not verified by EmberAtlas."),
             p(f"Showing {min(12,len(rows))} of {len(rows)} properties.", "EABody")]
    head=[p(x,"EATableHeader") for x in ("Property / county","County rating","Building value","Review / checks")]
    detail=[head]
    for r in rows[:12]:
        detail.append([p(r["name"]+" / "+r["place"],"EACell"),
                       p(r["rating"]+" | WHP: "+r.get("whp","Not requested"),"EACell"),
                       p(money(r["value"])+" | "+r["value_basis"],"EACell"),
                       p(f'{r["stage"]} ({r["checks"]}/4); ' + ("; ".join(r["flags"]) or "No listed flags"),"EACell")])
    flow += [table(detail,[170,99,99,172]),
             p("Recommended next steps", "EASection"),
             p("USFS 2023 WHP at 270 m is a relative hazard class, not probability; NIFC mapped perimeter records are incomplete. USACE NSI estimates are modeled, not verified building records. Confirm parcel boundaries and adopted local hazard maps; obtain a qualified site assessment when appropriate; verify building replacement costs; document mitigation and insurance review. Missing or low county-level data never establishes property safety."),
             p("Confidentiality: the brief contains the selected property names and financial inputs, but excludes private review notes. Share only with authorized recipients.")]
    doc.build(flow, onFirstPage=frame, onLaterPages=frame)
    return out.getvalue()
