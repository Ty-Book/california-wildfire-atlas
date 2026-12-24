"""Workflow integration tests using a small Streamlit stand-in and synthetic sites."""
import importlib.util
import io
import pathlib
import sys
import unittest
import pandas  # Load before temporarily patching sys.modules.
from contextlib import nullcontext
from unittest.mock import patch

from ember_screen import TEMPLATE
from test_ember_screen import locate
from ember_report import report


class State(dict):
    __getattr__ = dict.__getitem__
    __setattr__ = dict.__setitem__


class Upload(io.BytesIO):
    @property
    def size(self):
        return len(self.getvalue())


class FakeStreamlit:
    def __init__(self, text, consent=False, choose=True, confirm=True, tier="Preview"):
        self.session_state = State(workspace={"sites": []}, tier=tier)
        self.upload = Upload((TEMPLATE + text).encode())
        self.consent, self.choose, self.confirm = consent, choose, confirm
        self.errors, self.downloads = [], []
    def file_uploader(self, *a, **k): return self.upload
    def checkbox(self, label, **k):
        return self.consent if "Census" in label else self.confirm
    def button(self, label, **k): return not k.get("disabled", False)
    def spinner(self, *a, **k): return nullcontext()
    def selectbox(self, label, options, **k): return options[0]
    def multiselect(self, label, options, max_selections, **k):
        return options[:max_selections] if self.choose else []
    def download_button(self, label, data, *a, **k): self.downloads.append((label, data))
    def error(self, text): self.errors.append(text)
    def rerun(self): pass
    def __getattr__(self, name): return lambda *a, **k: None


def run_workflow(fake, lookup):
    spec = importlib.util.spec_from_file_location("acquisition_test", pathlib.Path(__file__).with_name("ember_acquisition.py"))
    mod = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {"streamlit": fake}):
        spec.loader.exec_module(mod)
    noop = lambda *a, **k: None
    def commit(state): fake.session_state.workspace = state
    mod.render(noop, noop, noop, noop, noop, commit, locate, lookup, lambda x,y: "Example")


class TestWorkflow(unittest.TestCase):
    def test_coordinates_screen_and_save(self):
        fake = FakeStreamlit("Site,,39,-105,100000,25\n")
        run_workflow(fake, lambda _: self.fail("Unexpected lookup"))
        sites=fake.session_state.workspace["sites"]
        self.assertEqual(len(sites),1)
        self.assertEqual(sites[0]["value"],100000)
        self.assertEqual(sites[0]["nearby"]["local"],"Unavailable")
        self.assertEqual(fake.session_state.page,"My properties")
        self.assertFalse(fake.errors)

    def test_address_no_consent(self):
        fake = FakeStreamlit("Site,Some address,,,100000,25\n")
        run_workflow(fake, lambda _: self.fail("Unexpected lookup"))
        self.assertEqual(fake.session_state.workspace["sites"],[])
        data=dict(fake.downloads)["Export screening results with sources"]
        self.assertIn(b"Address lookup not enabled",data)

    def test_address_with_consent(self):
        fake=FakeStreamlit("Site,Some address,,,100000,25\n",consent=True)
        calls=[]
        def lookup(address):
            calls.append(address)
            return [("Reviewed match",39,-105)]
        run_workflow(fake,lookup)
        self.assertEqual(calls,["Some address"])
        self.assertIn("approximate",fake.session_state.workspace["sites"][0]["acquisition"]["coordinate_basis"])

    def test_requires_review(self):
        fake=FakeStreamlit("Site,,39,-105,100000,25\n",confirm=False)
        run_workflow(fake,lambda _: [])
        self.assertFalse(fake.session_state.workspace["sites"])

    def test_plan_capacity(self):
        fake=FakeStreamlit("Site,,39,-105,100000,25\n")
        fake.session_state.workspace["sites"]=[dict(name=str(i),lat=40,lon=-105) for i in range(5)]
        run_workflow(fake,lambda _: [])
        self.assertEqual(len(fake.session_state.workspace["sites"]),5)

    def test_report_with_unavailable_history(self):
        p=dict(name="Synthetic site",county="Example",place="Example county",lat=39,lon=-105,
               month="January",nearby={"local":"Unavailable"},zone="Unrated",rating="Unrated",score=None,
               local="Unavailable",risk="Unavailable",curve=[],years="—",fires="Unknown",latest="Unknown",
               value=100000,damage=25,loss=25000,valuation={"manual":True,"basis":"User supplied (CSV)"},
               station="Example station",miles=1.2,index=0,context={},actions=["Verify the parcel."])
        generated=report(p)
        self.assertTrue(generated.startswith(b"%PDF"))
        self.assertGreater(len(generated),1000)


if __name__ == "__main__":
    unittest.main()
