"""Offline smoke test for the countrywide lookup, saved estimates and a US report."""
import national as n
import ember_value as ev
from unittest.mock import patch
from streamlit.testing.v1 import AppTest
codes=n.risk()
assert len(codes)==3144 and set(codes.STUSPS)==set(n.STATES)
assert set(n.stations().state)==set(n.STATES)
assert set(n.counts().State)==set(n.STATES)
ids,tree,shapes=n.geography()
for state,frame in codes.groupby("STUSPS"):
    p=shapes[list(ids).index(frame.index[0])].representative_point()
    assert n.locate(p.y,p.x)["state"]==state
assert n.local_summary(None)["local"]=="Unavailable"
assert n.local_summary([])["local"]=="0.0%"
assert n.local_summary([[0,0,"a",2018,3],[0,0,"b",2018,3]])["years"]==1
app=AppTest.from_file("wildfire_dashboard.py",default_timeout=60).run()
def click(label):
    next(b for b in app.button if b.label==label).click().run()
    assert not app.exception
click("Analyze property")
app.radio[0].set_value("Coordinates").run()
app.number_input[0].set_value(40.01)
app.number_input[1].set_value(-105.27)
app.text_input[0].set_value("Boulder site")
with patch.object(ev,"lookup",return_value={"matches":[dict(area=2000,kind="Retail",inside=True,building="1",distance=0,address="")]}),patch.object(n,"fire_points",return_value=[[40.01,-105.27,"Example",2010,5]]):
    click("Analyze point")
assert app.session_state["active"]["place"]=="Boulder County, CO"
click("Save property")
click("Create report")
assert len(app.get("download_button"))
print("All jurisdictions and US property workflow passed.")
