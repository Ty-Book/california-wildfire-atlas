"""UI wiring smoke tests with a Streamlit stand-in; no network, accounts or billing."""
import importlib.util
import pathlib
import sys
import unittest
from unittest.mock import patch
import pandas  # Load before temporarily patching sys.modules.

from test_ember_commercial import locate, site, county
from test_ember_acquisition import State


class Fake:
    def __init__(self, sites, submit=False):
        self.session_state=State(workspace={"sites":sites})
        self.submit=submit
        self.downloads=[]
        self.errors=[]
        self.reruns=0
    def columns(self, sizes):
        return [self]*(sizes if isinstance(sizes,int) else len(sizes))
    def container(self, **kw):return self
    def expander(self,*args,**kw):return self
    def form(self,*args,**kw):return self
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def checkbox(self,label,**kw):return label!="Only properties with review flags"
    def number_input(self,label,low,high,value,**kw):return value
    def selectbox(self,label,options,index=0,**kw):
        if label=="Review status" and self.submit:return "Reviewed"
        return options[index]
    def text_area(self,*args,**kw):return "Test private note"
    def form_submit_button(self,*args,**kw):return self.submit
    def download_button(self,label,data,*args,**kw):self.downloads.append((label,data))
    def error(self,message):self.errors.append(message)
    def rerun(self):self.reruns+=1
    def __getattr__(self,name):return lambda *a,**kw:None


def load(fake):
    spec=importlib.util.spec_from_file_location("sales_test",pathlib.Path(__file__).with_name("ember_sales.py"))
    mod=importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules,{"streamlit":fake}):spec.loader.exec_module(mod)
    return mod


def noop(*a,**k):pass


class TestSales(unittest.TestCase):
    def test_demo_keeps_existing_workspace_and_generates_exports(self):
        existing=[site()]
        fake=Fake(existing)
        mod=load(fake)
        mod.demo(noop,noop,noop,noop,locate,county)
        self.assertEqual(fake.session_state.workspace["sites"],existing)
        self.assertEqual(len(fake.session_state.commercial_demo),5)
        self.assertEqual(len(fake.downloads),2)
        self.assertTrue(fake.downloads[0][1].startswith(b"%PDF"))
        self.assertIn(b"Illustrative demo",fake.downloads[1][1])
        self.assertFalse(fake.errors)

    def test_review_saves_via_supplied_commit_and_omits_notes_in_exports(self):
        fake=Fake([site()],submit=True)
        mod=load(fake)
        def commit(state):fake.session_state.workspace=state
        mod.review(noop,noop,noop,noop,commit,county,lambda s:s["county"])
        review=fake.session_state.workspace["sites"][0]["review"]
        self.assertEqual(review["stage"],"Reviewed")
        self.assertEqual(len(review["checks"]),4)
        self.assertEqual(fake.reruns,1)
        self.assertNotIn(b"Test private note",fake.downloads[1][1])

    def test_empty_review_does_not_commit_or_export(self):
        fake=Fake([],submit=True)
        load(fake).review(noop,noop,noop,noop,lambda _:self.fail("Unexpected save"),county,lambda s:"Test")
        self.assertEqual(fake.downloads,[])


if __name__=="__main__":unittest.main()
