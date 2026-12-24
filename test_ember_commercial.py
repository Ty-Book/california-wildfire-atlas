import math
import unittest
from ember_commercial import (
    CHECKS, demo_sites, review_state, update_review, rows_for, summarize, display_records, workflow_estimate
)
from ember_portfolio_report import executive_report
from ember_screen import csv_bytes


def county(site):
    return {"rating":site.get("rating"),"score":site.get("score")}


def locate(y,x):
    return {"county":"Test", "state":"CA", "place":"Test County, CA", "fips":"00000",
            "rating":"Relatively High","score":71.2}


def site(name="One", id="one", **kw):
    return dict(id=id,name=name,county="Test",rating="Relatively High",score=71.2,
                value=100000,damage=30,**kw)


class TestCommercial(unittest.TestCase):
    def test_demo_uses_lookup_not_hardcoded_risk(self):
        calls=[]
        def lookup(y,x):
            calls.append((y,x))
            return locate(y,x)
        sites=demo_sites(lookup)
        self.assertEqual(len(calls),5)
        rows=rows_for(sites,county)
        self.assertTrue(all(r["demo"] for r in rows))
        self.assertTrue(all(r["rating"]=="Relatively High" for r in rows))
        self.assertEqual(summarize(rows)["priced"],4)

    def test_demo_unavailable_no_invented_score(self):
        def unavailable(*args): raise ValueError("No snapshot")
        rows=rows_for(demo_sites(unavailable),county)
        self.assertTrue(all(r["rating"]=="Unrated" and r["score"] is None for r in rows))
        self.assertTrue(all("County match unavailable" in r["flags"] for r in rows))

    def test_review_copy_and_completion(self):
        orig=[site()]
        new=update_review(orig,"one","Reviewed",[c[0] for c in CHECKS],"Internal note",stamp="2026-12-23")
        self.assertNotIn("review",orig[0])
        self.assertEqual(review_state(new[0])["stage"],"Reviewed")
        self.assertEqual(len(review_state(new[0])["checks"]),4)

    def test_review_requires_checks_and_existing_site(self):
        with self.assertRaises(ValueError):
            update_review([site()],"one","Reviewed",[],"")
        with self.assertRaises(ValueError):
            update_review([site()],"missing","On hold",[],"")
        with self.assertRaises(ValueError):
            update_review([site()],"one","In progress",[],"x"*501)

    def test_review_persists_existing_fields(self):
        orig=[site(),site("Two","two")]
        new=update_review(orig,"two","On hold",["location"],"check")
        self.assertEqual(orig[0],new[0])
        self.assertEqual(new[1]["value"],100000)
        self.assertEqual(new[1]["review"]["checks"],["location"])

    def test_queue_flags_and_order(self):
        rows=rows_for([site("High","high"),{**site("No rating","none"),"rating":None},
                       {**site("Low","low"),"rating":"Very Low"},
                       {**site("Missing value","missing"),"value":0}],county)
        self.assertEqual([r["id"] for r in rows],["missing","none","high","low"])
        self.assertIn("County rating unavailable",rows[1]["flags"])
        self.assertIn("Higher county rating",rows[2]["flags"])

    def test_summary_unknown_not_zero_and_nonfinite_excluded(self):
        rows=rows_for([{**site(),"value":float("nan"),"damage":float("inf")}],county)
        summary=summarize(rows)
        self.assertIsNone(summary["value"])
        self.assertIsNone(summary["scenario"])
        self.assertEqual(summary["priced"],0)

    def test_summary_and_no_notes_in_export(self):
        sites=update_review([site()],"one","In progress",["location"],"PRIVATE-NOTE")
        rows=rows_for(sites,county)
        summary=summarize(rows)
        self.assertEqual(summary["scenario"],30000)
        exported=csv_bytes(display_records(rows))
        self.assertIn(b"User or existing site",exported)
        self.assertNotIn(b"PRIVATE-NOTE",exported)
        self.assertIn(b"not a parcel",exported)

    def test_workflow_estimate_positive_negative_and_invalid(self):
        self.assertEqual(workflow_estimate(20,40,10,50,199),
                         {"hours":10.0,"labor":500.0,"after_fee":301.0})
        self.assertLess(workflow_estimate(20,10,40,50,199)["after_fee"],0)
        with self.assertRaises(ValueError):
            workflow_estimate(float("nan"),10,40,50,199)

    def test_pdf_report_escapes_markup_and_long_rows(self):
        # User text must not be parsed as ReportLab XML.
        rows=rows_for([site("Site <&> "+("X"*95),str(i)) for i in range(18)],county)
        pdf=executive_report(rows)
        self.assertTrue(pdf.startswith(b"%PDF"))
        self.assertGreater(len(pdf),2000)
        with self.assertRaises(ValueError):
            executive_report([])


if __name__=="__main__":
    unittest.main()
