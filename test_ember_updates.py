import base64,csv,io,lzma,tempfile,unittest
from pathlib import Path
from datetime import datetime,timezone
from unittest.mock import patch
import ember_updates as u
import ember_monitor as monitor

NOW=datetime(2026,12,23,21,tzinfo=timezone.utc)
MS=int(NOW.timestamp()*1000)

class Adapter:
    def __init__(self,rows,partial=False):self.rows=rows;self.partial=partial
    def __call__(self,url,params):
        if params.get("returnIdsOnly")=="true":
            return {"objectIds":list(self.rows),"objectIdFieldName":"OBJECTID"}
        ids=[int(i) for i in params["objectIds"].split(",")]
        return {"features":[self.rows[i] for i in ids[:-1] if i in self.rows] if self.partial else [self.rows[i] for i in ids]}

def event(i,**kw):
    a={"OBJECTID":i,"UniqueFireIdentifier":f"WF-{i}","IncidentName":"Test incident","POOState":"US-CO",
       "POOCounty":"Test","IncidentSize":100,"PercentContained":30,"FireDiscoveryDateTime":MS,"ModifiedOnDateTime_dt":MS,**kw}
    return {"attributes":a,"geometry":{"x":-105,"y":39}}

class UpdateTests(unittest.TestCase):
    def test_archive_dedup_and_keep_disappeared(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)
            first=u.archive_refresh(out,Adapter({1:event(1),2:event(2,UniqueFireIdentifier="WF-1"),3:event(3)}),NOW)
            self.assertEqual(first["retained"],2)
            later=datetime(2026,12,24,21,tzinfo=timezone.utc)
            second=u.archive_refresh(out,Adapter({1:event(1,IncidentSize=200,ModifiedOnDateTime_dt=MS+1000)}),later)
            self.assertEqual(second["retained"],2)
            records=u.read_json(out/"incidents_2026.json")["records"]
            self.assertEqual(records[0]["acres"],200)
            self.assertEqual(records[1]["last_seen"],NOW.isoformat(timespec="seconds"))
            self.assertEqual(u.nearby_archive(39,-105,out)[0]["within_5"],2)

    def test_partial_and_empty_do_not_replace(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)
            u.archive_refresh(out,Adapter({1:event(1)}),NOW)
            original=(out/"incidents_2026.json").read_bytes()
            for adapter in (Adapter({1:event(1),2:event(2)},partial=True),Adapter({}),Adapter({1:event(1,FireDiscoveryDateTime=None)})):
                with self.assertRaises(ValueError):u.archive_refresh(out,adapter,NOW)
                self.assertEqual((out/"incidents_2026.json").read_bytes(),original)

    def test_rollover_keeps_prior_year(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)
            u.archive_refresh(out,Adapter({1:event(1)}),NOW)
            jan=datetime(2027,1,1,12,tzinfo=timezone.utc)
            u.archive_refresh(out,Adapter({2:event(2,FireDiscoveryDateTime=int(jan.timestamp()*1000))}),jan)
            self.assertEqual([s["year"] for s in u.archive_status(out)],[2026,2027])

    def test_risk_exact_county_match_and_versions(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);out=root/"updates"
            f=io.StringIO()
            writer=csv.DictWriter(f,fieldnames=["GEOID","STUSPS"]);writer.writeheader()
            rows={}
            for i in range(3001):
                k=f"{i:05d}"
                writer.writerow({"GEOID":k,"STUSPS":"CO"})
                rows[i]={"attributes":{"OBJECTID":i,"STCOFIPS":k,"STATEABBRV":"CO","NRI_VER":"test version","WFIR_RISKS":35,
                                       "WFIR_RISKR":"Relatively Low","WFIR_EALT":40,"WFIR_EALB":25}}
            (root/"us_risk_0.txt").write_bytes(base64.b64encode(lzma.compress(f.getvalue().encode())))
            r=u.risk_refresh(root,out,Adapter(rows),NOW)
            self.assertEqual(r["count"],3001)
            self.assertEqual(u.risk_overlay(out,{f"{i:05d}" for i in range(3001)})["version"],"test version")
            before=(out/"nri_counties.json").read_bytes()
            rows.pop(10)
            with self.assertRaises(ValueError):u.risk_refresh(root,out,Adapter(rows),NOW)
            self.assertEqual((out/"nri_counties.json").read_bytes(),before)
            self.assertIsNone(u.risk_overlay(out,{"00000"}))

    def test_freshness_and_missing(self):
        self.assertEqual(u.fresh_label(NOW.isoformat(),1,NOW),"Current check")
        self.assertEqual(u.fresh_label("2026-12-20T21:00:00+00:00",36,NOW),"Stale check")
        self.assertEqual(u.fresh_label(None,1,NOW),"Not checked")

    def test_alert_requires_opt_in_discovery_date_and_radius(self):
        state={"alerts":True,"alerts_since":NOW.isoformat(),"radius":10,"sites":[{"id":"x","lat":39,"lon":-105}]}
        events=[{"id":"new","discovered":NOW.isoformat(),"lat":39,"lon":-105},
                {"id":"old","discovered":"2026-01-01T00:00:00+00:00","lat":39,"lon":-105},
                {"id":"far","discovered":NOW.isoformat(),"lat":40,"lon":-105},
                {"id":"unknown","lat":39,"lon":-105}]
        self.assertEqual([e["id"] for _,e,_ in monitor.candidates(state,events)],["new"])
        self.assertFalse(monitor.candidates({**state,"alerts":False},events))
        self.assertFalse(monitor.candidates({**state,"alerts_since":""},events))
        with patch.dict("os.environ",{},clear=True):
            self.assertEqual(monitor.run_monitor(deliver=True)["sent"],0)
        self.assertEqual(monitor.run_monitor()["sent"],0)
