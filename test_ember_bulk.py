"""Bulk review regression tests. All API responses are synthetic."""
import csv
import io
import unittest
from unittest.mock import Mock
from types import SimpleNamespace
from contextlib import nullcontext
from threading import Lock

import ember_bulk as bulk
import ember_screen as screen
from ember_conditions import context_values
from test_ember_screen import locate

RATES={"Office (B, IIB)":250,"Warehouse (S-1, IIB)":130}
def use_for(kind):return {"office":"Office (B, IIB)","warehouse":"Warehouse (S-1, IIB)"}.get(kind,"Other")
def row(i,y=39,x=-105,rating="Relatively Low",value=0):
    return {**locate(y,x),"row":i,"name":f"Property {i}","address":"","lat":y,"lon":x,
            "rating":rating,"value":value,"damage":30,"status":"Ready for location review",
            "coordinate_basis":"User-provided coordinates","matched_address":"","checked":"2026-12-23"}
def footprint(inside=True,kind="office",**extra):
    return {"building":"12","area":1000,"height":7.6,"kind":kind,"distance":0 if inside else 10,"inside":inside,**extra}
def whp(y,x):return {"WHP class":"High"}
def perimeters(y,x):return {"Mapped perimeters":"No mapped intersection","Latest perimeter year":"Not applicable"}
def fetch(r):
    return bulk.inspect(r,whp,perimeters,lambda *a:[footprint()],use_for,RATES)
def fail(*args):raise RuntimeError("Synthetic source failure")

class BulkTest(unittest.TestCase):
    def test_public_addresses_parse_and_retain_source(self):
        rows,errors=screen.parse_csv(bulk.PUBLIC_CSV.encode())
        self.assertFalse(errors)
        self.assertEqual(len(rows),8)
        self.assertTrue(all(r["address_source"].startswith("https://") for r in rows))
        self.assertTrue(all(r["value"]==0 and r["lat"] is None for r in rows))

    def test_proposals_require_unique_containing_footprint(self):
        f=bulk.candidate([footprint()],use_for,RATES)
        self.assertEqual(f["proposal"],500000)
        self.assertEqual(f["floors"],2)
        self.assertIn("unverified",f["floor_basis"])
        for matches in ([footprint(False)], [footprint(),footprint(building="15")], [],[footprint(area=float("nan"))]):
            self.assertIsNone(bulk.candidate(matches,use_for,RATES)["proposal"])
        warehouse=bulk.candidate([footprint(kind="warehouse")],use_for,RATES)
        self.assertEqual(warehouse["proposal"],130000)
        self.assertIn("actual stories unknown",warehouse["floor_basis"])
        self.assertIsNone(bulk.candidate([footprint(kind="unknown")],use_for,RATES)["proposal"])

    def test_partial_source_failure_never_low(self):
        r=bulk.inspect(row(2),fail,perimeters,lambda *a:[footprint()],use_for,RATES)
        self.assertEqual(r["whp"],"Unavailable")
        self.assertEqual(r["perimeters"],"No mapped intersection")
        self.assertIn("USFS hazard",r["failures"])
        self.assertEqual(r["footprint"]["proposal"],500000)
        self.assertEqual(bulk.priority(row(2),r)[0],"Data / location review")

    def test_bounded_batches_resume_and_prioritize(self):
        rows=[row(i,y=39+i*.001,rating="Very High" if i>=25 else "Very Low") for i in range(40)]
        calls=[]
        result=bulk.run_batch(rows,{},fetch,progress=lambda i,r,done,total:calls.append(i))
        self.assertEqual(len(result),20)
        self.assertTrue(all(i in result for i in range(25,40)))
        self.assertEqual(len(calls),20)
        done=bulk.run_batch(rows,result,fetch)
        self.assertEqual(len(done),40)
        self.assertEqual(bulk.summarize(rows,done)["pending"],0)
        self.assertEqual(bulk.run_batch(rows,done,lambda r:self.fail("Duplicate query")),done)
        with self.assertRaises(ValueError):bulk.next_rows(rows,{},limit=21)

    def test_1000_rows_bounded(self):
        rows=[row(i,y=30+i*.001) for i in range(1000)]
        self.assertEqual(len(bulk.next_rows(rows,{})),20)
        self.assertEqual(len(bulk.records(rows,{})),1000)

    def test_shared_points_reuse_and_flag(self):
        rows=[row(1),row(2),row(3,y=40)]
        seen=[]
        def wrapped(r):
            seen.append(r["row"])
            return fetch(r)
        results=bulk.run_batch(rows,{},wrapped)
        self.assertEqual(len(seen),2)
        self.assertEqual(len(results),3)
        self.assertIn("Shared pin",bulk.records(rows,results)[0]["Review flags"])

    def test_position_identity_and_unresolved(self):
        r=row(2)
        result={2:fetch(r)}
        self.assertIsNone(bulk.result_for({**r,"lat":38},result))
        unresolved={**r,"status":"Unresolved","lat":None,"lon":None}
        self.assertFalse(bulk.next_rows([unresolved],{}))
        self.assertEqual(bulk.records([unresolved],{})[0]["Local check status"],"Location unresolved")

    def test_retry_preserves_success_and_separate_dates(self):
        r=row(2)
        old=bulk.inspect(r,whp,fail,lambda *a:[footprint()],use_for,RATES)
        old["checked"]="2026-01-01 01:00 UTC"
        old["source_checked"]["whp"]=old["checked"]
        old["source_checked"]["footprint"]=old["checked"]
        new=bulk.run_batch([r],{2:old},lambda x:bulk.inspect(x,fail,perimeters,fail,use_for,RATES),retry=True)[2]
        self.assertEqual(new["whp"],"High")
        self.assertEqual(new["footprint"]["proposal"],500000)
        self.assertEqual(new["perimeters"],"No mapped intersection")
        self.assertEqual(new["source_checked"]["whp"],old["checked"])
        self.assertIn("USFS hazard",new["failures"])

    def test_attach_does_not_promote_or_override_value(self):
        r=row(2,value=12000)
        s=screen.saved_site(r,"a")
        attached=bulk.attach(s,r,{2:fetch(r)})
        self.assertEqual(attached["value"],12000)
        self.assertEqual(attached["valuation"]["basis"],"User supplied (CSV)")
        self.assertEqual(attached["bulk_analysis"]["footprint"]["proposal"],500000)
        self.assertEqual(context_values(attached)["WHP class"],"High")
        self.assertEqual(context_values(attached)["Elevation"],"Not requested")
        self.assertTrue(attached["pricing"]["bulk_review_required"])
        prior={**s,"context":{"Checked":"2026-12-23","Elevation":"77 ft"},"pricing":{"checked":"existing","matches":[]}}
        updated=bulk.attach(prior,r,{2:fetch(r)})
        self.assertEqual(updated["context"],prior["context"])
        self.assertEqual(updated["pricing"],prior["pricing"])

    def test_export_includes_unconfirmed_and_does_not_summarize_as_value(self):
        r=row(2)
        view=bulk.records([r],{2:fetch(r)})
        self.assertEqual(view[0]["Provisional construction scenario ($)"],500000)
        self.assertIsNone(view[0]["Building value ($)"])
        self.assertIsNone(view[0]["Illustrative scenario ($)"])
        self.assertEqual(view[0]["Review priority"],"Local evidence review")
        data=screen.csv_bytes(view)
        self.assertIn(b"Unconfirmed; excluded from totals",data)
        self.assertIn(b"270 m",data)
        self.assertIn(b"https://",data)

if __name__=="__main__":unittest.main()

class AddressBulkTest(unittest.TestCase):
    def test_address_resolution_in_batches_and_preserves_prior(self):
        rows,_=screen.parse_csv((screen.TEMPLATE+"".join(f"Property {i},Address {i},,,0,30\n" for i in range(45))).encode())
        pending=screen.screen_rows(rows,locate)
        calls=[]
        def lookup(address):
            calls.append(address)
            return [(address,39+int(address.split()[-1])/1000,-105)]
        a=screen.resolve_pending(pending,locate,lookup)
        self.assertEqual(len(screen.ready(a)),20)
        b=screen.resolve_pending(a,locate,lookup)
        self.assertEqual(len(screen.ready(b)),40)
        c=screen.resolve_pending(b,locate,lookup)
        self.assertEqual(len(screen.ready(c)),45)
        self.assertEqual(len(calls),45)
        self.assertEqual(a[0],c[0])
    def test_address_duplicate_across_batches(self):
        rows,_=screen.parse_csv((screen.TEMPLATE+"Same,,39,-105,0,30\nSame,A,,,0,30\n").encode())
        result=screen.resolve_pending(screen.screen_rows(rows,locate),locate,lambda a:[("Address",39,-105)])
        self.assertEqual(result[1]["status"],"Duplicate name and coordinates")
