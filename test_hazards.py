import unittest
from unittest.mock import patch
import hazards as h

class Tests(unittest.TestCase):
    def test_portfolio(self):
        rows={"A":{k:["Very High"] for k in h.HAZARDS}}
        p=list(h.portfolio(rows,[("A",100),("A",None),(None,250)]))
        self.assertEqual(len(p),18)
        self.assertEqual(p[0]["Known high-site value ($)"],100)
        self.assertEqual(p[0]["Rated"],2)
        self.assertEqual(p[0]["Unrated or unmatched"],1)

    def test_complete_release(self):
        base={str(i):"CA" for i in range(3000)}
        row={"STATEABBRV":"CA","NRI_VER":"fixture"}
        for k in h.HAZARDS:
            row.update({k+"_"+field:"Very Low" if field=="RISKR" else 0 for field in h.FIELDS})
        records=[dict(row,STCOFIPS=k) for k in base]
        data=h.validate(base,records)
        self.assertIsNone(data["rows"]["0"]["DRGT"][5])
        self.assertEqual(data["rows"]["0"]["WFIR"][5],0)
        for change in ({"WFIR_RISKS":101},{"HAIL_EALT":-1},{"NRI_VER":"other"},{"STCOFIPS":"1"},{"TSUN_RISKR":"unknown"}):
            with self.assertRaises(ValueError):h.validate(base,[{**records[0],**change},*records[1:]])

    def test_failed_refresh(self):
        with patch.object(h,"download",side_effect=ValueError),patch.object(h.u,"write_json") as write:
            with self.assertRaises(ValueError):h.refresh()
            self.assertEqual(write.call_count,1)
            self.assertNotEqual(write.call_args.args[0],h.PATH)
