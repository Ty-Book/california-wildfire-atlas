"""National report regression tests with synthetic source responses."""
import ast
import importlib.util
import os
import pathlib
import sys
import unittest
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import patch
import pandas as pd
import numpy as np
import PIL.Image

import ember_conditions as conditions
from ember_metrics import compact_dollars
from ember_report import report
from test_ember_acquisition import State

ROOT=pathlib.Path(__file__).parent
EXAMPLE={
    "terrain":{"Elevation":"5,123 ft","Slope":"5.4°"},
    "weather":{"Forecast":"58°F · Sunny","Wind":"8 mph W","Humidity":"32%","Forecast hour":"2026-12-23T15:00:00-07:00"},
    "drought":{"Drought":"D1 · 2026-12-22"},
    "land":{"Forest":"25%","Shrub":"10%","Grass":"15%","Developed":"30%"},
    "hazard":{"Zone":"High","Zone layer":"2025 LRA"},
}


def make_data():
    # Load the actual source module while stubbing unused HTTP and registry imports.
    spec=importlib.util.spec_from_file_location("conditions_test_data",ROOT/"ember_data.py")
    mod=importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules,{"requests":SimpleNamespace(),"us_registry":SimpleNamespace(STATES=["CA","CO","AK","HI"])}):
        spec.loader.exec_module(mod)
    return mod


def site(state="CO",id="co",context=None):
    return dict(id=id,state=state,name="Example",county="Example",place="Example County, "+state,
                lat=39.0,lon=-105.0,value=100000,damage=30,context=context or {},rating="Relatively High",score=80.0,
                nearby={"local":"Unavailable"})


def fake_analyze(s):
    return {**s,"month":"December","zone":s["rating"],"local":"Unavailable","risk":"Unavailable","curve":[],
            "years":"—","fires":"Unknown","latest":"Unknown","station":"Example station","miles":1.2,
            "index":11,"loss":30000,"actions":["Verify the parcel."]}


class FakeReportUI:
    def __init__(self,s,pressed=None,allow_blank=False):
        self.S=State(workspace={"sites":[s]},uid=None,tier="Preview")
        self.pressed=pressed
        self.allow_blank=allow_blank
        self.downloads=[]
        self.calls=[]
        self.rendered=[]
    def selectbox(self,label,options,**kw):return options[0]
    def button(self,label,**kw):return label==self.pressed
    def checkbox(self,*a,**k):return self.allow_blank
    def spinner(self,*a,**k):return nullcontext()
    def expander(self,*a,**k):return nullcontext()
    def download_button(self,label,data,**kw):self.downloads.append(data)
    def __getattr__(self,name):return lambda *a,**k:None
    def run(self):
        # Execute the real report and condition-fetch functions without Streamlit.
        tree=ast.parse((ROOT/"ember_ui.py").read_text())
        keep={"reports","fetch_site_conditions","condition_disclosure"}
        mini=ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in keep],type_ignores=[])
        def enrich(y,x,state):
            self.calls.append(state)
            return {"Checked":"2026-12-23 20:00 UTC",**EXAMPLE["terrain"],**EXAMPLE["weather"],**EXAMPLE["land"],**EXAMPLE["drought"]}
        def render(p):self.rendered.append(p);return report(p)
        def commit(workspace):self.S.workspace=workspace
        noop=lambda *a,**k:None
        env=dict(S=self.S,st=self,conditions=conditions,feed=SimpleNamespace(enrich=enrich),
                 us=SimpleNamespace(locate=lambda y,x:{"state":"CO"}),banner=noop,button=noop,
                 month_selector=noop,analyze=fake_analyze,county_context=lambda s:{"rating":s["rating"],"score":s["score"]},
                 cards=noop,location_label=lambda s:s["place"],title=noop,commit=commit,pd=pd,os=os,report=render,checkout=noop)
        exec(compile(mini,"ember_ui.py","exec"),env)
        env["reports"]()


class TestConditions(unittest.TestCase):
    def test_non_california_queries_all_applicable_sources(self):
        mod=make_data()
        with patch.multiple(mod, **{name:lambda y,x,group=name:EXAMPLE[group] for name in EXAMPLE}):
            c=mod.enrich(39,-105,"CO")
        self.assertEqual(c["Elevation"],"5,123 ft")
        self.assertEqual(c["Forest"],"25%")
        self.assertEqual(c["Forecast"],"58°F · Sunny")
        self.assertEqual(c["Drought"],"D1 · 2026-12-22")
        self.assertEqual(c["Zone"],conditions.ZONE_NOT_COVERED)

    def test_california_zone_and_alaska_coverage(self):
        mod=make_data()
        with patch.multiple(mod, **{name:lambda y,x,group=name:EXAMPLE[group] for name in EXAMPLE}):
            ca=mod.enrich(38,-122,"CA")
            ak=mod.enrich(61,-149,"AK")
            hi=mod.enrich(21,-158,"HI")
        self.assertEqual(ca["Zone"],"High")
        for result in (ak,hi):
            self.assertEqual(result["Forest"],conditions.LAND_NOT_COVERED)
            self.assertEqual(result["Elevation"],"5,123 ft")
            self.assertEqual(result["Zone"],conditions.ZONE_NOT_COVERED)

    def test_partial_source_failure_keeps_independent_readings(self):
        mod=make_data()
        def unavailable(*a):raise ValueError("Source unavailable")
        with patch.multiple(mod,terrain=unavailable,weather=lambda *a:{"Forecast":"Sunny"},land=unavailable,drought=lambda *a:EXAMPLE["drought"]):
            r=mod.enrich(39,-105,"CO")
        self.assertEqual(r["Elevation"],"Unavailable")
        self.assertEqual(r["Slope"],"Unavailable")
        self.assertEqual(r["Forecast"],"Sunny")
        self.assertEqual(r["Wind"],"Unavailable")
        self.assertEqual(r["Forest"],"Unavailable")
        self.assertEqual(r["Drought"],EXAMPLE["drought"]["Drought"])

    def test_legacy_context_and_status(self):
        s=site(context={"Checked":"2026-12-23 20:00 UTC","Elevation":"850 ft","Zone":"Very High"})
        values=conditions.context_values(s)
        self.assertEqual(values["Elevation"],"850 ft")
        self.assertEqual(values["Humidity"],"Unavailable")
        self.assertEqual(values["Zone"],conditions.ZONE_NOT_COVERED)
        self.assertEqual(conditions.context_values(site())["Elevation"],"Not requested")
        self.assertEqual(conditions.readings_summary(s)["available"],1)

    def test_state_lookup_and_cache_isolate_locations(self):
        orig=site()
        orig.pop("state")
        seen=[]
        fresh=conditions.refresh_context(orig,lambda y,x,state:seen.append(state) or {"Checked":"2026-12-23 20:00 UTC","Elevation":"1 ft"},lambda y,x:{"state":"TX"})
        self.assertEqual(seen,["TX"])
        self.assertEqual(fresh["state"],"TX")
        cache={conditions.context_key(fresh):{"state":"TX","context":fresh["context"]}}
        self.assertEqual(conditions.with_cached_context(orig,cache)["context"]["Elevation"],"1 ft")
        self.assertEqual(conditions.with_cached_context({**orig,"lat":40},cache)["context"],{})
        self.assertEqual(conditions.with_cached_context({**orig,"id":"other"},cache)["context"],{})

    def test_report_requires_preparation_or_explicit_no_data(self):
        ui=FakeReportUI(site())
        ui.run()
        self.assertEqual(ui.downloads,[])
        self.assertEqual(ui.calls,[])
        ui.allow_blank=True;ui.run()
        self.assertEqual(len(ui.downloads),1)
        self.assertFalse(ui.rendered[0]["context"])

    def test_report_fetches_national_conditions_and_reuses_cache(self):
        ui=FakeReportUI(site(),pressed="Prepare report with site conditions")
        ui.run()
        self.assertEqual(ui.calls,["CO"])
        self.assertEqual(ui.rendered[0]["context"]["Elevation"],"5,123 ft")
        self.assertTrue(ui.downloads[0].startswith(b"%PDF"))
        ui.pressed=None;ui.run()
        self.assertEqual(ui.calls,["CO"])
        self.assertEqual(len(ui.downloads),2)
        self.assertEqual(ui.rendered[1]["context"]["Forest"],"25%")
        self.assertEqual(ui.S.workspace["sites"][0]["context"],{})
        ui.pressed="Save refreshed conditions to property";ui.run()
        self.assertEqual(ui.S.workspace["sites"][0]["context"]["Elevation"],"5,123 ft")

    def test_compact_national_dollars(self):
        self.assertEqual(compact_dollars(3894485000),"$3.89B")
        self.assertEqual(compact_dollars(3674507000),"$3.67B")
        self.assertEqual(compact_dollars(228349100),"$228.35M")
        self.assertEqual(compact_dollars(0),"$0")
        self.assertEqual(compact_dollars(float("nan")),"Unavailable")


if __name__=="__main__":unittest.main()
