"""National point-scale hazard evidence. Not an annual probability or damage model."""
import json
from datetime import date
from math import isfinite

WHP_URL = "https://imagery.geoplatform.gov/iipp/rest/services/Fire_Aviation/USFS_EDW_RMRS_WildfireHazardPotentialClassified/ImageServer"
WHP_DOC = "https://www.fs.usda.gov/rds/archive/catalog/RDS-2015-0047-4"
PERIMETER_URL = "https://services3.arcgis.com/T4QMspbfLg3qTGWY/arcgis/rest/services/InterAgencyFirePerimeterHistory_All_Years_View/FeatureServer/0"
WHP_CLASSES = {1:"Very low", 2:"Low", 3:"Moderate", 4:"High", 5:"Very high", 6:"Nonburnable (mapped)", 7:"Water (mapped)"}


def whp(y, x, retrieve):
    """Accept only documented categorical pixel values, never rendered RGB."""
    data = retrieve(WHP_URL + "/identify", {
        "geometry": json.dumps({"x":x,"y":y,"spatialReference":{"wkid":4326}}),
        "geometryType":"esriGeometryPoint","returnGeometry":"false",
        "returnCatalogItems":"false","f":"json"})
    # Unknown values, including NoData and colors, are unavailable.
    raw = data.get("value")
    try:
        if isinstance(raw, bool): raise ValueError()
        value = float(raw)
        if not isfinite(value) or value not in WHP_CLASSES: raise ValueError()
    except (ValueError,TypeError):
        raise ValueError("No recognized WHP class")
    return {"WHP class":WHP_CLASSES[int(value)]}


def perimeters(y, x, retrieve):
    """Report intersection with mapped historical polygons, not a burn count."""
    data = retrieve(PERIMETER_URL+"/query", {
        "where":"1=1","geometry":f"{x},{y}","geometryType":"esriGeometryPoint",
        "inSR":4326,"spatialRel":"esriSpatialRelIntersects","outFields":"OBJECTID,FIRE_YEAR_INT",
        "returnGeometry":"false","f":"json"})
    if data.get("error") or data.get("exceededTransferLimit") or not isinstance(data.get("features"),list):
        raise ValueError("Incomplete perimeter response")
    if not data["features"]:
        return {"Mapped perimeters":"No mapped intersection","Latest perimeter year":"Not applicable"}
    years = []
    for feature in data["features"]:
        attrs = feature.get("attributes")
        if not isinstance(attrs,dict) or "OBJECTID" not in attrs:
            raise ValueError("Unexpected polygon record")
        try:
            year=int(attrs["FIRE_YEAR_INT"])
            if 1800 <= year <= date.today().year: years.append(year)
        except (TypeError,ValueError,KeyError):
            pass
    return {"Mapped perimeters":"Mapped intersection found","Latest perimeter year":str(max(years)) if years else "Unavailable"}
