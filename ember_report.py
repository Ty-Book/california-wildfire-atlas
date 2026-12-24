"""Business property report, generated entirely from saved data and report inputs."""
from ember_report_layout import p, table, tiles, render, SeasonChart, PageBreak, Spacer
from ember_report_stats import property_stats, continuity, evidence_actions, money, number
from ember_conditions import context_values, readings_summary, FIELDS
from ember_commercial import CHECKS, review_state

def report(site):
    s=site
    st=property_stats(s)
    info=context_values(s)
    coverage=readings_summary(s)
    region=s.get("region_loss") or {}
    val=s.get("valuation") or {}
    acq=s.get("acquisition") or {}
    bulk=s.get("bulk_analysis") or {}
    review=review_state(s)
    place=s.get("place") or str(s.get("county","Unknown"))+" County, CA"
    national=bool(s.get("nearby"))
    demo=bool(s.get("demo") or val.get("basis")=="Illustrative demo assumption")
    location=acq.get("coordinate_basis") or ("Rounded registry coordinates" if s.get("rounded") else "Census address match (approximate)" if s.get("matched") else "Selected coordinates; parcel not verified")
    address=acq.get("matched_address") or acq.get("address")
    score=number(s.get("score"),100)
    val_basis=val.get("basis","User or existing site") if st["value"] else "Pending building value"
    distance=number(s.get("miles"))
    miles=f"{distance:.1f} mi" if distance is not None else "Unavailable"
    def freq(v):return f"{v:.1f}%" if v is not None else "Unavailable"
    def count(v):return f"{v:,.0f}" if v is not None else "Unavailable"
    flow=[p("Commercial property wildfire assessment","title"),p(s.get("name","Property"),"section"),
          p(f"{place} | {s['lat']:.5f}, {s['lon']:.5f} | Selected month: {s.get('month','Unknown')}"),
          p("EXAMPLE ONLY: fictional property and/or illustrative values." if demo else "Decision-support screening for property management, acquisitions and insurance discussions. Not a certification of safety."),
          tiles([("FEMA county rating",s.get("rating","Unrated"),f"Relative score: {score:.1f}/100" if score is not None else "Score unavailable"),
                 ("Local USFS hazard potential",info["WHP class"],"2023 class, 270 m; not probability"),
                 ("Local mapped fire history",str(s.get("local","Unavailable")),"Years with records within 5 mi"),
                 ("Building value input",money(st["value"]),val_basis),
                 ("Selected gross damage",money(st["selected"]),f"{st['damage']:g}% assumed damage" if st["damage"] is not None else "Assumption unavailable"),
                 ("Site evidence coverage",f"{coverage['available']}/{coverage['applicable']}","Returned applicable readings; not certainty")]),
          p("Site identity and decision status","section"),
          table(["Item","Reading"],[("Location basis",location),("Address",address or "Not recorded"),
                ("Historical perimeter at pin",info["Mapped perimeters"]),("Closest mapped station",f"{s.get('station','Unavailable')} | {miles} straight-line"),
                ("Review status (user marked)",f"{review['stage']} | {len(review['checks'])}/4 steps marked"),
                ("Site observations",info["Checked"] or "Not requested")],[175,365]),
          p("Priority: validate the intended parcel, local rules, value and operational plan before using this report for an acquisition or renewal.","small"),
          PageBreak(),p("Historical and regional wildfire exposure","title"),
          p("Nearby occurrence history (five-mile radius)","section"),
          tiles([("Years with records",count(st["active_years"]),f"Out of {st['years']} record years"),("Mapped fire records",count(st["records"]),"Origins" if national else "Perimeter centers"),
                 ("Records per year",f"{st['record_rate']:.2f}" if st["record_rate"] is not None else "Unavailable","Count divided by record years"),
                 ("Years without records",count(st["quiet_years"]),"Not proof of fire absence"),("Latest recorded year",str(s.get("latest","Unavailable")),"Within five miles"),
                 ("Peak month(s)",st["peak"],freq(st["peak_pct"])+" | "+("nearby history" if national else "county model"))]),
          p("Seasonal historical frequency: nearby origins, 1992–2024" if national else "Seasonal county recurrence estimate, 1976–2025","section")]
    if st["curve"]:
        flow += [SeasonChart(st["curve"],s.get("index")),p("Orange = selected month. Percentages refer to recorded events in the indicated scope, not the likelihood this building burns.","small")]
    else:flow.append(p("Monthly history unavailable; no seasonal series can be estimated."))
    d=s.get("history_detail") or {}
    if d:
        nearest=number(d.get("nearest"))
        flow.append(p(f"Additional mapped records: {d['within_1']} within 1 mi; {d['within_3']} within 3 mi; nearest record: "+(f"{nearest:.2f} mi" if nearest is not None else "None recorded in 5 mi")+f"; {d['latest_decade']} records from {d['last_year']-9}–{d['last_year']} ({d['dated_count']} dated records in full window).","small"))
    else:flow.append(p("Additional distance and decade counts unavailable; refresh historical records to populate when supported.","small"))
    flow += [p("FEMA modeled expected annual loss (regional context)","section"),
             table(["Geography","All consequences","Buildings only"],[
                 ("County",money(region.get("county_total")),money(region.get("county_buildings"))),
                 ("State",money(region.get("state_total")),money(region.get("state_buildings"))),
                 ("United States",money(region.get("national_total")),money(region.get("national_buildings")))], [150,195,195]),
             p((region.get("nri_vintage") or s.get("nri_vintage") or "Original bundled FEMA NRI snapshot; exact release not recorded")+". Modeled annual averages across geographic areas; not annual losses for this property. State and US sums use available county values only.","small")]
    if region:
        flow.append(p(f"County rows with total / building loss: state {region.get('state_total_coverage',0)}/{region.get('state_buildings_coverage',0)} of {region.get('state_count',0)}; US {region.get('national_total_coverage',0)}/{region.get('national_buildings_coverage',0)} of {region.get('national_count',0)}.","small"))
    recent=s.get("recent_archive") or []
    if recent:
        flow += [PageBreak(),p("Recent federal wildfire observations","title"),
                 p("WFIGS year-to-date records captured by the daily archive. These are reported incident points; dates and locations may change. They are not added to the fixed USFS / CAL FIRE recurrence models."),
                 table(["Year / last checked UTC","Within 1 mi","Within 3 mi","Within 5 mi","Nearest (mi)"],[(f"{a['year']} | {a['checked']}",a["within_1"],a["within_3"],a["within_5"],f"{a['nearest']:.2f}" if a["nearest"] is not None else "None mapped") for a in recent],[195,85,85,85,90]),
                 p("Archive is cumulative from the first available successful capture and can omit records. A zero count is only zero returned archived observations, not evidence of no fires. Incident distances are to reported points, not the fire edge.")]
    else:
        flow.append(p("Newer WFIGS incident archive unavailable in this report. See live incidents and data freshness for the latest successful checks.","small"))
    flow += [PageBreak(),p("Local conditions and emergency access","title"),
             p("Snapshot checked: "+(info["Checked"] or "Not requested")+". "+str((s.get("context") or {}).get("Scope") or "Readings are point or nearby-area observations, not a field inspection.")),
             table(["Indicator","Reading","Indicator","Reading"],[(FIELDS[i][1],info[FIELDS[i][0]],FIELDS[i+1][1],info[FIELDS[i+1][0]]) for i in range(0,len(FIELDS),2)],[104,166,104,166]),
             p("Fire response context","section"),
             table(["Indicator","Reading"],[("Mapped station",s.get("station","Unavailable")),("Distance",miles+" (straight-line; not travel time)"),
                 ("Response time / water supply","Not assessed; confirm with responsible department"),("Evacuation routes / road access","Not assessed; confirm local emergency plan")],[175,365]),
             p("Local hazard classification in California uses CAL FIRE layers. Outside California the report explicitly marks that layer not applicable. Nationwide WHP, historical polygons, weather, terrain and drought are independently requested where available. NLCD configured layer covers contiguous US only. Forecast conditions are time-limited; refresh before use.","small")]
    if bulk:
        flow += [p("Separately dated bulk evidence","section"),
                 table(["Check","Reading"],[("Bulk checked",bulk.get("checked") or "Unknown"),("USFS WHP",str(bulk.get("whp","Unavailable"))+" | "+str((bulk.get("source_checked") or {}).get("whp") or "Observation time unknown")),("Mapped perimeter",str(bulk.get("perimeters","Unavailable"))+" | "+str((bulk.get("source_checked") or {}).get("perimeters") or "Observation time unknown")),
                        ("Provisional building scenario (not accepted)",money((bulk.get("footprint") or {}).get("proposal"))),("Source status","; ".join(bulk.get("failures") or []) or "No recorded failures")],[175,365])]
    flow += [PageBreak(),p("Building financial exposure","title"),
             p("Building-only gross damage sensitivity","section"),
             table(["Assumed fraction damaged","Gross illustrative amount","Basis"],[(f"{d:g}%"+(" (selected)" if d==st["damage"] else ""),money(amount),"Building value × fraction") for d,amount in st["scenarios"]],[170,180,190]),
             p("These are stress tests, not probability-weighted or predicted losses. No land, contents, downtime, deductibles or insurance recovery is included."),
             p("Value inputs and provenance","section")]
    details=[("Replacement-cost input",money(st["value"])),("Value basis",val_basis),("Valuation check",val.get("checked") or "Not recorded")]
    if val.get("method") in ("nsi_fullrep","nsi_area"):
        details += [("USACE NSI modeled structure",str(val.get("nsi_id") or "Unknown")+" | "+str(val.get("nsi_distance") if val.get("nsi_distance") is not None else "Unknown")+" m from pin"),
                    ("Modeled floor area",str(val.get("nsi_area") or "Unavailable")+" sq ft (modeled)")]
    if not val.get("manual",True):
        area,floors,rate=number(val.get("area")),number(val.get("floors")),number(val.get("rate"))
        if None not in (area,floors,rate):details.append(("Construction estimate",f"{area*floors:,.0f} sq ft × ${rate:,.2f}/sq ft | {val.get('use','')}"))
        details.append(("Footprint / imagery",str(val.get("footprint_source") or "Not recorded")+" | "+str(val.get("footprint_image_date") or "Date unavailable")))
        if number(val.get("height_m")):details.append(("Mapped height",f"{val['height_m']} m; verify actual story count"))
    if number(val.get("sale")):details.append(("Prior sale (not replacement cost)",money(val["sale"])+" | "+str(val.get("sale_date") or "Date unavailable")))
    if number(val.get("market")):details.append(("Residential market estimate (not replacement cost)",money(val["market"])))
    flow += [table(["Input","Source / amount"],details,[175,365]),
             PageBreak(),p("Business interruption and insurance readiness","title"),
             p("Optional disruption planning (user assumptions)","section")]
    bc=continuity(s.get("business_inputs"))
    flow += [table(["Scenario input / calculation","Amount"],[("Assumed closure length",f"{bc['days']:g} days" if bc["days"] is not None else "Not supplied"),
                ("Normal daily revenue",money(bc["revenue"])),("Gross revenue exposed over closure",money(bc["gross_revenue"])),("Daily incremental operating expense",money(bc["extra"])),("Illustrative incremental expense",money(bc["extra_cost"]))],[310,230]),
             p("Revenue exposed is not lost profit or actual loss; it ignores recaptured sales, variable costs and insurance. Incremental expense is separate; do not add amounts without accounting review.","small"),
             p("Duration sensitivity (illustrative)","section"),
             table(["Closure duration","Gross revenue exposed","Incremental expense"],[(f"{days} days",money(bc["revenue"]*days if bc["revenue"] is not None else None),money(bc["extra"]*days if bc["extra"] is not None else None)) for days in (7,14,30,90)],[160,190,190]),
             p("Insurance and continuity information to obtain","section"),
             table(["Information gap","Who to consult"],[("Building and contents limits, deductible, wildfire exclusions","Insurance broker / finance"),("Business interruption limits, waiting period, period of restoration","Broker / risk manager"),("Critical vendors, alternate sites and recovery time objectives","Operations / business continuity team"),("Emergency contacts, communications and evacuation plan","Facilities / local emergency authorities")],[350,190]),
             p("The above are preparation items, not confirmed coverage gaps or evidence of insurability.","small"),
             PageBreak(),p("Risk management action plan","title"),
             p("Suggested follow-up priorities and responsible functions. Assign owners and dates internally; actions are not field findings or guarantees."),
             table(["Timing","Suggested owner","Action"],evidence_actions(s),[100,110,330]),
             p("Due diligence checklist","section"),
             table(["Review item","User-attested status"],[(label,"Marked reviewed" if key in review["checks"] else "Pending") for key,label in CHECKS],[350,190]),
             p("Additional site-specific follow-up","section")]
    for action in s.get("actions",[]):flow.append(p("• "+str(action)))
    flow += [PageBreak(),p("Data provenance and limitations","title"),
             table(["Dataset / origin","Interpretation and limitations"],[
                 ("FEMA National Risk Index\nhttps://hazards.fema.gov/nri/",(region.get("nri_vintage") or s.get("nri_vintage") or "Original bundled snapshot; release date unrecorded")+". Relative wildfire score/rating and modeled expected annual losses are county context only."),
                 (("USFS FPA FOD 7th edition, 1992–2024" if national else "CAL FIRE / FRAP perimeter records, 1976–2025"),
                  "Five-mile history counts reported fire origins and percent of years with records." if national else "Five-mile history counts perimeter centers; county monthly estimate weights the 50-year series 65% and latest 10 years 35%, smoothed toward statewide average. Centers do not establish burn extent."),
                 ("USFS 2023 WHP, 270 m | https://doi.org/10.2737/RDS-2015-0047-4","Relative landscape potential; no damage probability. Local hazard classes from CAL FIRE apply to California only."),
                 ("NIFC historical perimeter archive","Incomplete mapped polygons. Pin intersection is not evidence the building burned; no intersection is not proof of safety."),
                 ("USGS National Map / AWS Terrain Tiles","Mapped station locations and straight-line distances; terrain point estimates. No guarantee of station capability or response time."),
                 ("NWS / US Drought Monitor / MRLC NLCD 2021","Hourly forecast, dated drought and configured land-cover sample (~600 m, selected classes only); geographic and service coverage vary."),
                 ("FEMA USA Structures / ICC Feb 2025 / USACE NSI","Mapped footprint and assumed construction rate or modeled replacement cost; confirm structure, area, stories and costs. Not an appraisal or insurance limit."),
                 ("US Census geocoder / county boundaries","Approximate address match and county context. Always verify site and boundaries.")],[205,335]),
             p("Report boundaries","section"),
             p("Missing, unavailable, not requested, unclassified or out-of-coverage observations never establish safety. Report figures are screening inputs; they do not predict parcel-level ignition or damage probability, current emergency conditions, actual insurance recovery or business-loss forecasts. Review applicable local official maps and qualified experts before relying on them."),
             p("Private review notes are excluded. Treat property locations and financial assumptions as confidential; share only with authorized recipients.","small")]
    if acq.get("address_source"):
        flow.append(p("Supplied address source: "+str(acq["address_source"]),"small"))
    return render(flow,"EmberAtlas | Commercial property wildfire assessment",demo=demo)
