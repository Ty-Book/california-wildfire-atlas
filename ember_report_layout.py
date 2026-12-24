"""Shared printable report components, with wrapping and no hard truncation."""
from datetime import datetime, timezone
from io import BytesIO
from xml.sax.saxutils import escape
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, Table, TableStyle, Spacer, PageBreak, Flowable

NAVY=colors.HexColor("#112837")
TEAL=colors.HexColor("#036D68")
GREY=colors.HexColor("#475D6A")
LIGHT=colors.HexColor("#EAF3F1")
ORANGE=colors.HexColor("#C44B17")
WHITE=colors.white
W=540
STYLES={
 "title":ParagraphStyle("EA title",fontName="Helvetica-Bold",fontSize=23,leading=27,textColor=NAVY,spaceAfter=10,splitLongWords=1),
 "section":ParagraphStyle("EA section",fontName="Helvetica-Bold",fontSize=13,leading=17,textColor=NAVY,spaceBefore=12,spaceAfter=7),
 "body":ParagraphStyle("EA body",fontName="Helvetica",fontSize=10,leading=14,textColor=GREY,spaceAfter=7,splitLongWords=1),
 "cell":ParagraphStyle("EA cell",fontName="Helvetica",fontSize=9.5,leading=12.5,textColor=NAVY,splitLongWords=1),
 "head":ParagraphStyle("EA header",fontName="Helvetica-Bold",fontSize=9.5,leading=12.5,textColor=WHITE,splitLongWords=1),
 "value":ParagraphStyle("EA value",fontName="Helvetica-Bold",fontSize=16,leading=19,textColor=TEAL,spaceAfter=4,splitLongWords=1),
 "small":ParagraphStyle("EA small",fontName="Helvetica",fontSize=8.7,leading=12,textColor=GREY,spaceAfter=6,splitLongWords=1)
}

def p(text,style="body"):
    return Paragraph(escape(str(text)),STYLES[style])

def table(headers,rows,widths):
    t=Table([[p(x,"head") for x in headers]]+[[p(x,"cell") for x in row] for row in rows],
            colWidths=widths,repeatRows=1,hAlign="LEFT")
    t.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),NAVY),("ROWBACKGROUNDS",(0,1),(-1,-1),[WHITE,LIGHT]),
                           ("VALIGN",(0,0),(-1,-1),"TOP"),("TOPPADDING",(0,0),(-1,-1),6),("BOTTOMPADDING",(0,0),(-1,-1),6)]))
    return t

def tiles(items,columns=3):
    cells=[[p(label,"small"),p(value,"value"),p(note,"small")] for label,value,note in items]
    rows=[cells[i:i+columns] for i in range(0,len(cells),columns)]
    t=Table(rows,colWidths=[W/columns]*columns,hAlign="LEFT")
    t.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,-1),LIGHT),("INNERGRID",(0,0),(-1,-1),2,WHITE),
                           ("VALIGN",(0,0),(-1,-1),"TOP"),("LEFTPADDING",(0,0),(-1,-1),10),("TOPPADDING",(0,0),(-1,-1),9)]))
    return t

class SeasonChart(Flowable):
    def __init__(self,curve,selected):
        super().__init__()
        self.width=W;self.height=155
        self.curve=curve;self.selected=selected
    def draw(self):
        c=self.canv
        c.setFont("Helvetica",8);c.setFillColor(GREY)
        for v in (0,25,50,75,100):
            y=22+v*1.04
            c.drawRightString(32,y-2,f"{v}%")
            c.setStrokeColor(colors.HexColor("#DCE6E6"));c.line(40,y,536,y)
        for i,v in enumerate(self.curve):
            x=46+i*41
            c.setFillColor(ORANGE if i==self.selected else TEAL)
            c.rect(x,22,30,v*1.04,fill=1,stroke=0)
            c.setFillColor(NAVY);c.setFont("Helvetica",8)
            c.drawCentredString(x+15,27+v*1.04,f"{v:.1f}%")
            c.drawCentredString(x+15,7,"Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()[i])

def render(flow,title,demo=False):
    out=BytesIO()
    doc=SimpleDocTemplate(out,pagesize=(612,792),leftMargin=30,rightMargin=30,
                          topMargin=61,bottomMargin=47,title=title,author="EmberAtlas")
    stamp=datetime.now(timezone.utc).strftime("%Y-%m-%d UTC")
    def frame(c,d):
        c.setFillColor(NAVY);c.rect(0,747,612,45,fill=1,stroke=0)
        c.setFillColor(WHITE);c.setFont("Helvetica-Bold",12);c.drawString(36,765,"EMBERATLAS   /   INTELLIGENCE")
        c.setFillColor(colors.HexColor("#FFAD78"));c.setFont("Helvetica-Bold",9)
        c.drawRightString(576,765,"EXAMPLE DATA" if demo else "CONFIDENTIAL WORKING BRIEF")
        c.setStrokeColor(colors.HexColor("#CADADD"));c.line(36,39,576,39)
        c.setFillColor(GREY);c.setFont("Helvetica",8)
        c.drawString(36,25,f"{stamp}  |  Screening only - not an appraisal or parcel loss probability")
        c.drawRightString(576,25,f"Page {d.page}")
    doc.build(flow,onFirstPage=frame,onLaterPages=frame)
    return out.getvalue()
