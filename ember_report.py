"""Printable decision brief generated in memory."""
from datetime import date
from io import BytesIO
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.utils import simpleSplit
from reportlab.lib.colors import HexColor
from ember_conditions import context_values, FIELDS

def report(p):
    file=BytesIO()
    c=Canvas(file,pagesize=(612,792))
    c.setTitle("EmberAtlas | Property screening")
    navy="#112837"; teal="#036d68"; gray="#475d6a"; orange="#ff884d"
    def box(x,y,w,h,color):
        c.setFillColor(HexColor(color));c.rect(x,y,w,h,fill=1,stroke=0)
    def label(x,y,s,size=10,bold=False,color=navy,width=520,lines=1):
        font="Helvetica-Bold" if bold else "Helvetica"
        c.setFillColor(HexColor(color));c.setFont(font,size)
        rows=simpleSplit(str(s),font,size,width)
        for i,t in enumerate(rows[:lines]):
            if i==lines-1 and len(rows)>lines:t=t[:-4]+"..."
            c.drawString(x,y-i*(size+3),t)
    national=bool(p.get("nearby"))
    where=p.get("place",p["county"]+" County, CA")
    def top(page):
        box(0,664,612,128,navy);box(0,660,612,4,orange)
        label(40,757,"EMBERATLAS   /   EXAMPLE PROPERTY" if p.get("demo") else "EMBERATLAS   /   PROPERTY INTELLIGENCE",10,True,orange)
        label(471,757,date.today().isoformat(),10,False,"#ffffff")
        label(40,712,p["name"],19,True,"#ffffff",530)
        label(40,684,f"{where}     /     {p['lat']:.5f}, {p['lon']:.5f}     /     {p['month']}",10,False,"#cbdce3")
        box(40,46,532,1,"#cedce1")
        label(40,26,"UNITED STATES   /    Screening only. Verify site and mapped boundaries.",9,False,gray)
        label(525,26,f"0{page} / 02",9,True)
    top(1)
    for i,(key,v) in enumerate([("FEMA COUNTY" if national else "MAPPED HAZARD",p["zone"]),("5-MILE HISTORY",p["local"]),("5-MILE MONTH" if national else "COUNTY MONTH",p["risk"])]):
        x=40+180*i
        box(x,565,171,69,"#eaf3f1");label(x+10,612,key,9,True,teal);label(x+10,582,v,12 if len(v)>14 else 16,True,navy,155)
    label(40,533,"When fires have occurred",16,True)
    if national:
        label(40,510,f"{p['years']} of 33 years had nearby wildfire origins. Fires within five miles: {p['fires']}. Latest year: {p['latest']}." if p['curve'] else "US fire history unavailable. No frequency estimate can be made.",10,False,gray)
    else:label(40,510,f"{p['years']} of 50 years had a fire center within five miles. {p['fires']} mapped fires in total. Latest year: {p['latest']}.",10,False,gray)
    label(40,482,"Years with nearby wildfire origins by month   /   1992–2024" if national else "County monthly recurrence estimate   /   1976–2025",10,True)
    for i,v in enumerate(p["curve"]):
        x=43+44*i
        h=max(1,v*1.03)
        box(x,353,31,h,teal if i!=p['index'] else "#c44b17")
        label(x,359+h,f"{v:.1f}%",8,True)
        label(x,337,"Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()[i],9)
    label(40,295,"Replacement cost scenarios",16,True)
    label(40,271,f"Building value   ${p['value']:,.0f}    /    Selected damage   {p['damage']}%    /    Gross impact   ${p['loss']:,.0f}",11,True,teal)
    val=p.get("valuation",{})
    source=val.get("basis","User or demo")
    if val.get("method")=="nsi_fullrep":
        source+=f" | NSI ID {val.get('nsi_id','Unknown')} | {val.get('nsi_area') or 'Unknown'} sq ft modeled | {val.get('nsi_distance','Unknown')} m from pin"
    elif val and not val.get("manual",True):
        source+=f" | {val['area']*val['floors']:,} sq ft x ${val['rate']:,.2f}/sq ft | {val['use']}"
    if not val.get("manual",True) and val.get("height_m"):source+=f" | mapped height {val['height_m']:.1f} m; story count user reviewed"
    if val.get("method")=="nsi_area":source+=f" | NSI ID {val.get('nsi_id','Unknown')}"
    if val.get("sale"):
        source+=f" | Last sale ${val['sale']:,} ({val['sale_date']})"
    if val.get("market"):source+=f" | RentCast property estimate ${val['market']:,}"
    label(40,253,source,9,False,gray,532,2)
    label(40,229,"Screening only. Land, downtime and insurance excluded. Verify construction costs.",9,False,gray)
    label(40,209,"Nearest mapped station",13,True)
    label(40,190,f"{p['station']}   /   {p['miles']:.1f} mi straight-line distance. Travel time and availability unknown.",10,False,gray,520,2)
    label(40,148,"How to read these estimates",12,True)
    label(40,128,"US Forest Service fire occurrence records, 1992–2024. The nearby percentages measure how often at least one fire started within five miles in the indicated month or year. Coverage and point accuracy vary. FEMA county wildfire ratings describe relative area risk. Neither measure predicts building damage." if national else "County percentages estimate at least one recorded wildfire perimeter center in that county in the selected month. The Atlas combines 50 years (65%) with the latest 10 years (35%), smoothed toward the statewide average. Nearby history is the share of years with a center within five miles. Neither estimates the chance of a property burning. Perimeter centers may lie outside burned areas.",10,False,gray,530,5)
    c.showPage();top(2)
    score=p.get("score")
    if "rating" in p:
        label(40,647,f"FEMA county wildfire rating: {p['rating']} | Relative score: {score:.1f}/100" if score is not None else f"FEMA county wildfire rating: {p['rating']} | Score unavailable",10,True,teal)
        label(40,633,"Bundled NRI snapshot (release date not recorded); county context, not parcel risk.",9,False,gray)
    label(40,618,"Site conditions",17,True)
    info=context_values(p)
    label(40,595,("Checked: "+info["Checked"]+(" | Bulk evidence only" if p.get("context",{}).get("Scope") else "")) if info["Checked"] else "Site checks not requested. Live conditions are not included.",10,False,gray)
    for i,(k,name) in enumerate(FIELDS):
        y=568-(i%8)*23;x=40+(i//8)*267
        label(x,y,name,9,True,teal,width=78);label(x+84,y,info[k],9,False,navy,170,2)
    label(40,380,"Recommended follow-up",16,True)
    for i,s in enumerate(p["actions"]):
        label(40,350-i*42,"0"+str(i+1),11,True,teal)
        label(68,350-i*42,s,10,False,navy,494,2)
    label(40,210,"Sources and limitations",13,True)
    label(40,195,("USFS FPA FOD 7th edition, FEMA National Risk Index and Census county boundaries. " if national else "CAL FIRE / FRAP historical perimeters, 1976–2025. Recommended 2025 local and 2024 state fire hazard zones via ArcGIS. ")+"USGS National Map fire and EMS stations. USGS NLCD 2021 configured contiguous-US land cover sampled across roughly 600 m, selected classes only. AWS Terrain Tiles, NWS hourly forecast and U.S. Drought Monitor. USFS 2023 WHP (270 m class) is not a probability. NIFC historical polygon intersection is not proof of damage; history is incomplete. USACE NSI values are modeled building replacement estimates, not verified records. CAL FIRE local zone layers apply only in California; outside California verify adopted local hazard maps. Census address matches and map points are approximate. Unclassified or missing data cannot establish safety. Confirm with the local fire authority and qualified professionals. This is not an appraisal, evacuation service or underwriting determination.",9,False,gray,530,12)
    c.save()
    return file.getvalue()

