import unittest
from unittest.mock import patch
import site_hazards as s

class SiteChecks(unittest.TestCase):
    def test_quadrants_and_missing(self):
        row=dict(lat=30,lon=-95,radii=[100,0,None,50])
        for y,x,expected in [(30.1,-94.9,True),(29.9,-94.9,False),(29.9,-95.1,None),(30.1,-95.1,True)]:
            self.assertIs(next(s.nearby([row],y,x,50))["inside_64kt_sector"],expected)
        self.assertFalse(list(s.nearby([row],20,-95,50)))

    def test_empty_vs_partial(self):
        with patch.object(s,"read",return_value=b'{"features":[]}'):
            self.assertEqual(s.point(s.NFHL,29,-95),[])
        with patch.object(s,"read",return_value=b'{"features":[],"exceededTransferLimit":true}'):
            with self.assertRaises(ValueError):s.point(s.NFHL,29,-95)

    def test_guidance(self):
        self.assertEqual(len(s.ACTIONS),len(s.HAZARDS))
