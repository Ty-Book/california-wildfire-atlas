from streamlit.testing.v1 import AppTest
a=AppTest.from_file("wildfire_dashboard.py",default_timeout=60).run()
def check(step):
 print(step,[e.message for e in a.exception],flush=True);assert not a.exception
def click(txt):
 next(b for b in a.button if b.label==txt).click().run()
 check(txt)
check("start")
click("Analyze property")
a.radio[0].set_value("Example sites").run()
click("Santa Rosa • North")
click("Save property")
click("Create report")
print(len(a.get("download_button")))
click("My properties")
click("Site comparison")
click("Explore examples")
click("Risk explorer")
click("Business prospects")
click("Account")
