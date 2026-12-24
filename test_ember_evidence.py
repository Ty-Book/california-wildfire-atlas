"""Deterministic tests of federal data adapters using synthetic, not live records."""
import json
import unittest
from unittest.mock import Mock
import ember_evidence as e
import ember_nsi as n
from ember_conditions import context_values
from ember_commercial import rows_for,display_records

class EvidenceTests(unittest.TestCase):
    def test_documented_class_and_geometry(self):
        retrieve=Mock(return_value={"value":"4"})
        self.assertEqual(e.whp(39,-105,retrieve),{"WHP class":"High"})
        url, params=retrieve.call_args.args
        self.assertEqual(url,e.WHP_URL+"/identify")
        self.assertEqual(json.loads(params["geometry"])["x"],-105)
        for v in ("NoData","4,5,6",0,8,3.2,True,None,float("nan")):
            with self.subTest(v=v),self.assertRaises(ValueError):
                e.whp(39,-105,lambda *args:{"value":v})

    def test_perimeter_empty_differs_from_failure(self):
        empty=e.perimeters(39,-105,lambda *args:{"features":[]})
        self.assertEqual(empty["Mapped perimeters"],"No mapped intersection")
        for data in ({"error":{}},{"features":[],"exceededTransferLimit":True},{}):
            with self.assertRaises(ValueError): e.perimeters(39,-105,lambda *args:data)

    def test_perimeter_intersection_and_latest_valid_year(self):
        result=e.perimeters(39,-105,lambda *args:{"features":[
            {"attributes":{"OBJECTID":1,"FIRE_YEAR_INT":2004}},
            {"attributes":{"OBJECTID":2,"FIRE_YEAR_INT":2020}},
            {"attributes":{"OBJECTID":3,"FIRE_YEAR_INT":None}}]})
        self.assertEqual(result,{"Mapped perimeters":"Mapped intersection found","Latest perimeter year":"2020"})

    def test_report_context_and_export(self):
        site={"id":"x","name":"Example","lat":39,"lon":-105,"state":"CO","county":"Example","value":50000,"damage":30,
              "context":{"Checked":"2026-12-23","WHP class":"High","Mapped perimeters":"Mapped intersection found","Latest perimeter year":"2020"},
              "valuation":{"basis":"USACE NSI modeled full replacement","nsi_id":"12","nsi_distance":1.5}}
        self.assertEqual(context_values(site)["WHP class"],"High")
        rows=rows_for([site],lambda _:{"rating":"Relatively Low","score":5})
        record=display_records(rows)[0]
        self.assertEqual(record["USFS WHP class (2023, 270 m)"],"High")
        self.assertEqual(record["USACE NSI modeled structure ID"],"12")
        self.assertIn("High local USFS potential",rows[0]["flags"])

class ValuationTests(unittest.TestCase):
    @staticmethod
    def f(identifier,lon=-105,lat=39,**props):
        return {"type":"Feature","geometry":{"type":"Point","coordinates":[lon,lat]},
                "properties":{"fd_id":identifier,**props}}
    def test_candidates_bounded_and_allowlisted(self):
        items=[self.f(1,fullrep=200000,val_struct=100000,sqft=2000,num_story=2,pop2amu65=99),
               self.f(2,lon=-105.0004,val_struct=100000),self.f(3,lon=-105.01,fullrep=99999),
               self.f(4,lon=float("nan"))]
        records=n.candidates({"type":"FeatureCollection","features":items},39,-105)
        self.assertEqual([r["id"] for r in records],["1","2"])
        self.assertNotIn("pop2amu65",records[0])
        self.assertEqual(records[0]["area"],2000)
        self.assertEqual(records[0]["stories"],2)
        self.assertEqual(n.confirmed_value(records[0],False),0)
        self.assertEqual(n.confirmed_value(records[0],True),200000)
        self.assertEqual(n.confirmed_value(records[1],True),0)
        self.assertEqual(records[1]["depreciated"],100000)

    def test_missing_invalid_or_depreciated_never_full(self):
        for raw in ("",None,False,0,-5,float("nan"),float("inf"),"bad"):
            self.assertEqual(n.confirmed_value({"full":raw,"depreciated":888},True),0)

    def test_closed_bounded_request(self):
        retrieve=Mock(return_value={"type":"FeatureCollection","features":[]})
        self.assertEqual(n.lookup(39,-105,retrieve),[])
        url,params=retrieve.call_args.args
        self.assertEqual(url,n.API)
        coords=[float(v) for v in params["bbox"].split(",")]
        self.assertEqual(coords[:2],coords[-2:])
        self.assertEqual(len(coords),10)
        self.assertEqual(params["fmt"],"fc")

    def test_invalid_response_fails(self):
        for payload in ({}, {"type":"FeatureCollection","features":None}, {"type":"FeatureCollection","features":[{}]*201}):
            with self.assertRaises(ValueError):n.candidates(payload,39,-105)

if __name__=="__main__":unittest.main()

class FootprintFallbackTests(unittest.TestCase):
    def test_height_suggestions_only_for_appropriate_uses(self):
        from ember_cost import suggested_floors
        self.assertEqual(suggested_floors(11.4,"Office (B, IIB)"),3)
        self.assertEqual(suggested_floors(6,"Home (R-3, VB)"),2)
        self.assertIsNone(suggested_floors(12,"Warehouse (S-1, IIB)"))
        self.assertIsNone(suggested_floors(None,"Office (B, IIB)"))
        self.assertIsNone(suggested_floors(float("nan"),"Office (B, IIB)"))
