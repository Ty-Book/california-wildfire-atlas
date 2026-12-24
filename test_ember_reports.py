import unittest
import pandas as pd
from ember_report_stats import property_stats, continuity, region_stats, history_detail, portfolio_stats, evidence_actions
from ember_report import report
from ember_portfolio_report import executive_report
from ember_commercial import rows_for
from test_ember_conditions import site, fake_analyze
from test_ember_commercial import site as commercial_site, county

class Reports(unittest.TestCase):
    def test_property_no_value_or_invalid_curve(self):
        r=property_stats({"value":0,"damage":25,"curve":[float("nan")]*12})
        self.assertIsNone(r["selected"]);self.assertFalse(r["curve"])
        self.assertTrue(all(v is None for _,v in r["scenarios"]))
        s=property_stats({"value":100000,"damage":30,"curve":[12]*12,"fires":100,"years":20})
        self.assertEqual(s["selected"],30000)
        self.assertEqual(s["record_rate"],2)
        self.assertEqual(s["quiet_years"],30)
        self.assertIn("Jan",s["peak"]);self.assertIn("Dec",s["peak"])

    def test_disruption_assumptions(self):
        self.assertEqual(continuity({"daily_revenue":12000,"closure_days":10,"daily_extra_cost":300})["gross_revenue"],120000)
        self.assertEqual(continuity({"daily_extra_cost":300,"closure_days":10})["extra_cost"],3000)
        self.assertIsNone(continuity({"daily_revenue":12000})["gross_revenue"])
        self.assertIsNone(continuity({"daily_revenue":-1,"closure_days":10})["gross_revenue"])

    def test_region_missing_excluded(self):
        table=pd.DataFrame({"STUSPS":["CA","CA","OR"],"WFIR_EALT":[100,None,500],"WFIR_EALB":[80,20,None]},index=["001","002","003"])
        a=region_stats(table,"001")
        self.assertEqual(a["county_total"],100);self.assertEqual(a["state_total"],100)
        self.assertEqual(a["state_total_coverage"],1);self.assertEqual(a["state_count"],2)
        self.assertEqual(a["national_total"],600)
        self.assertEqual(a["national_buildings"],100)
        self.assertIsNone(region_stats(table,"002")["county_total"])
        self.assertEqual(region_stats(table,"999"),{})

    def test_distance_and_decade(self):
        d=history_detail([0.5,1.5,4.9],[2024,2017,1992],2024)
        self.assertEqual((d["within_1"],d["within_3"],d["nearest"],d["latest_decade"]),(1,2,.5,2))
        self.assertEqual(history_detail(None,None,2024),{})
        self.assertIsNone(history_detail([],[],2024)["nearest"])

    def test_portfolio_exposure_no_double_count(self):
        rows=rows_for([{**commercial_site(state="CO"),"context":{"WHP class":"High","Mapped perimeters":"Mapped intersection found"}},
                       {**commercial_site("Two","two",state="CA"),"rating":"Very Low","value":0}],county)
        m=portfolio_stats(rows)
        self.assertEqual(m["local_count"],1);self.assertEqual(m["local_value"],100000)
        self.assertEqual(m["priced"],1);self.assertEqual(m["groups"]["CA"]["count"],1)
        self.assertIsNone(m["groups"]["CA"]["value"])

    def test_reports_render_missing_values_long_names_bulk_and_actions(self):
        s=fake_analyze(site(context={"Checked":"2026-12-23", "WHP class":"High"}))
        s.update(name="Long <&> property "*25,value=0,rounded=True,
                 bulk_analysis={"whp":"Very high","perimeters":"Mapped intersection found","checked":"2026-12-23","source_checked":{"whp":"2026-12-22"},"footprint":{"proposal":100000}})
        self.assertTrue(report(s).startswith(b"%PDF"))
        self.assertTrue(any(x[0]=="Immediate" for x in evidence_actions(s)))
        self.assertTrue(executive_report(rows_for([commercial_site("Long <&> "*25,str(i),state="CA") for i in range(20)],county)).startswith(b"%PDF"))
