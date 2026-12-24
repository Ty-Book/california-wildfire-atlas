import csv
import io
import unittest
from ember_screen import *

def locate(lat, lon):
    if lat == 0:
        raise ValueError("Unmatched")
    return {"state": "CA" if lon < -110 else "CO", "county": "Example", "fips": "00000",
            "place": "Example county", "rating": "Relatively High", "score": 80.5}

class TestScreen(unittest.TestCase):
    def parse(self, lines):
        return parse_csv((TEMPLATE+lines).encode())
    def test_parse_coordinate(self):
        rows, errors = self.parse("Site,,38,-122,1200000,25\n")
        self.assertFalse(errors)
        self.assertEqual(rows[0]["value"], 1200000)
        self.assertEqual(rows[0]["damage"], 25)
    def test_invalid_rows(self):
        rows, errors = self.parse("Bad,,NaN,-122,0,30\nMissing,,38,,0,30\nBad value,,38,-122,-1,30\nBad damage,,38,-122,5,101\n")
        self.assertFalse(rows)
        self.assertEqual(len(errors), 4)
    def test_bad_headers(self):
        with self.assertRaises(ValueError):
            parse_csv(b"name,name,address\na,b,c\n")
        with self.assertRaises(ValueError):
            parse_csv(b"name,latitude,longitude\n")
    def test_limit(self):
        with self.assertRaises(ValueError):
            self.parse("Site,,38,-122,1,30\n"*1001)
    def test_address_lookup_disabled(self):
        rows,_ = self.parse("Site,Some address,,,0,\n")
        r = screen_rows(rows, locate)[0]
        self.assertEqual(r["status"], "Address lookup not enabled")
        self.assertIsNone(r["score"])
    def test_unique_match(self):
        rows,_ = self.parse("Site,Some address,,,0,\n")
        r = screen_rows(rows, locate, lambda _: [("Match",39,-105)])[0]
        self.assertEqual(r["status"], "Ready for location review")
        self.assertEqual(r["matched_address"], "Match")
        self.assertIn("approximate",r["coordinate_basis"])
    def test_ambiguous_match(self):
        rows,_ = self.parse("Site,Some address,,,0,\n")
        r = screen_rows(rows,locate,lambda _: [("a",39,-105),("b",39,-105)])[0]
        self.assertFalse(ready([r]))
    def test_address_limit(self):
        rows,_ = self.parse("Site,Some address,,,0,\n"*21)
        with self.assertRaises(ValueError): screen_rows(rows,locate,lambda _: [])
    def test_duplicate_and_unmatched(self):
        rows,_ = self.parse("Site,,38,-122,1,30\nSite,,38,-122,1,30\nSite2,,0,-122,1,30\n")
        out = screen_rows(rows,locate)
        self.assertEqual(len(ready(out)),1)
        self.assertIn("Duplicate",out[1]["status"])
        self.assertIsNone(out[2]["score"])
    def test_missing_rating_is_not_low(self):
        rows,_ = self.parse("Site,,38,-122,1,30\n")
        r = screen_rows(rows,lambda y,x: {**locate(y,x),"rating":None,"score":float("nan")})[0]
        self.assertEqual(r["rating"],"Unrated")
        self.assertIsNone(r["score"])
    def test_summary(self):
        s = summary([{"rating":"Relatively High","value":100,"damage":30},
                     {"rating":"Unrated","value":0,"damage":30},
                     {"rating":"Very Low","value":200,"damage":50}])
        self.assertEqual((s["count"],s["priced"],s["high_count"],s["high_value"],s["scenario"],s["unrated_count"]), (3,2,1,100,130,1))
    def test_export_preserves_numbers_and_escapes_formulas(self):
        data = csv_bytes([{"Name":"  =SUM(1,2)","Amount":-5,"Note":"\ttext"}])
        r=list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))[0]
        self.assertTrue(r["Name"].startswith("'"))
        self.assertEqual(r["Amount"],"-5")
        self.assertTrue(r["Note"].startswith("'"))
    def test_saved_site_unknown_history(self):
        rows,_=self.parse("Site,,39,-105,200000,40\n")
        r=screen_rows(rows,locate)[0]
        s=saved_site(r,"one")
        self.assertEqual(s["nearby"]["local"],"Unavailable")
        self.assertEqual(s["valuation"]["basis"],"User supplied (CSV)")
        self.assertFalse(s["nearby"]["curve"])
    def test_unresolved_cannot_save(self):
        rows,_=self.parse("Site,,0,-122,0,30\n")
        with self.assertRaises(ValueError): saved_site(screen_rows(rows,locate)[0],"one")
    def test_csv_export_discloses_limits(self):
        rows,_=self.parse("Site,,38,-122,1000,30\n")
        row=result_rows(screen_rows(rows,locate))[0]
        self.assertEqual(row["FEMA relative score / 100"],80.5)
        self.assertIn("not a parcel",row["Limitations"])
        self.assertEqual(row["Illustrative scenario ($)"],300)

if __name__ == "__main__":
    unittest.main()
