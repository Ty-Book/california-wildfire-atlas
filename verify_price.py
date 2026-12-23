from streamlit.testing.v1 import AppTest
import ember_value as ev
from unittest.mock import patch
a=AppTest.from_file("wildfire_dashboard.py",default_timeout=60).run()
def click(s):
 next(b for b in a.button if b.label==s).click().run()
 assert not a.exception
click('Analyze property')
a.radio[0].set_value('Coordinates').run()
with patch.object(ev,'lookup',return_value={'matches':[dict(area=2000,kind='Retail',inside=True,building='100',distance=0,address='')],'sale':dict(price=980000,date='2025',address='test',source='Example')}):
 click('Analyze point')
assert a.session_state['active']['value']==350620
next(n for n in a.number_input if n.label=='Floors').set_value(2).run()
assert a.session_state['active']['value']==701240
click('Save property')
click('Create report')
assert len(a.get("download_button"))
print('saved',a.session_state['workspace']['sites'][0]['valuation'])
click('My properties')
click('Open property')
assert a.session_state['active']['value']==701240
next(n for n in a.checkbox if 'own building' in n.label).check().run()
next(n for n in a.number_input if n.label=='Building value (USD)').set_value(470000).run()
assert a.session_state['active']['value']==470000
print('PASS')
a.radio[0].set_value("Coordinates").run()
with patch.object(ev,"lookup",return_value={"matches":[dict(area=1500,kind="Warehouse",inside=False,building="2",distance=10,address="")]}):
 click("Analyze point")
assert a.session_state["active"]["value"]==0
next(n for n in a.checkbox if "confirm this" in n.label).check().run()
assert a.session_state["active"]["value"]==193335
print("Off-pin check passed")
