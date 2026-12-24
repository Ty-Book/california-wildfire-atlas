"""Read-only data sources. Never interpret failed requests as zero hazard."""
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
import math
from us_registry import STATES
from ember_conditions import GROUPS, ZONE_NOT_COVERED, LAND_NOT_COVERED
import requests
import ember_evidence as evidence
import numpy as np
import pandas as pd
from PIL import Image

ROOT = Path(__file__).resolve().parent
FIRE = "https://services3.arcgis.com/T4QMspbfLg3qTGWY/ArcGIS/rest/services/WFIGS_Incident_Locations_Current/FeatureServer/0"
DROUGHT = "https://services5.arcgis.com/0OTVzJS4K09zlixn/arcgis/rest/services/USDM_current/FeatureServer/0"
CENSUS = "https://geocoding.geo.census.gov/geocoder/geographies/onelineaddress"
NODATA = "Unavailable"

def retrieve(url, params=None, binary=False):
    r = requests.get(url, params=params, headers={"User-Agent":"EmberAtlas/1.0 (https://github.com/Ty-Book/california-wildfire-atlas)"},timeout=(6,22))
    r.raise_for_status()
    if binary:
        return r.content
    data=r.json()
    if "error" in data or data.get("exceededTransferLimit"):
        raise ValueError("Source unavailable or partial")
    return data

def lookup(address):
    data=retrieve(CENSUS,dict(address=address,benchmark="Public_AR_Current",vintage="Current_Current",format="json"))
    return [(m["matchedAddress"],m["coordinates"]["y"],m["coordinates"]["x"]) for m in data["result"]["addressMatches"] if m["addressComponents"]["state"] in STATES]

def distance(lat,lon,y,x):
    v=np.sin(np.radians(y-lat)/2)**2+np.cos(np.radians(lat))*np.cos(np.radians(y))*np.sin(np.radians(x-lon)/2)**2
    return 7917.52*np.arcsin(np.sqrt(np.clip(v,0,1)))

def incidents():
    params=dict(where="POOState LIKE 'US-%' AND IncidentTypeCategory='WF' AND FireOutDateTime IS NULL",outFields="UniqueFireIdentifier,IncidentName,POOState,POOCounty,IncidentSize,PercentContained,FireDiscoveryDateTime,ModifiedOnDateTime_dt",outSR=4326,f="json",orderByFields="UniqueFireIdentifier",resultRecordCount=1000)
    records=[]
    for i in range(25):
        r=requests.get(FIRE+"/query",params=dict(params,resultOffset=i*1000),timeout=(6,25))
        r.raise_for_status()
        data=r.json()
        if "features" not in data:raise ValueError("Unavailable incident feed")
        records.extend(data["features"])
        if not data.get("exceededTransferLimit"):break
    else:raise ValueError("Incomplete incident feed")
    from ember_updates import stamp_ms
    out=[]
    for item in records:
        if not item.get("geometry") or item["attributes"]["POOState"][3:] not in STATES:continue
        a=item["attributes"]
        g=item["geometry"]
        out.append(dict(id=a["UniqueFireIdentifier"],name=a["IncidentName"] or "Unnamed",state=a["POOState"][3:],county=a["POOCounty"],lat=g["y"],lon=g["x"],acres=a["IncidentSize"],contained=a["PercentContained"],discovered=stamp_ms(a.get("FireDiscoveryDateTime")),updated=stamp_ms(a.get("ModifiedOnDateTime_dt"))))
    return out, datetime.now(timezone.utc).isoformat(timespec="seconds")

def spatial(url,y,x,fields):
    return [f["attributes"] for f in retrieve(url+"/query",dict(geometry=f"{x},{y}",geometryType="esriGeometryPoint",inSR=4326,spatialRel="esriSpatialRelIntersects",outFields=fields,returnGeometry="false",f="json"))["features"]]

def hazard(y,x):
    from atlas_business import ZONE,SRA
    failed=False
    for url,label in [(ZONE,"2025 LRA"),(SRA,"2024 SRA")]:
        try:
            values=[a["FHSZ_Description"] for a in spatial(url,y,x,"FHSZ_Description")]
            for level in ["Very High","High","Moderate"]:
                if level in values:
                    return {"Zone":level,"Zone layer":label}
        except Exception:
            failed=True
    return {"Zone":NODATA if failed else "Unclassified"}

def drought(y,x):
    values=spatial(DROUGHT,y,x,"DM,MapDate")
    if not values:
        return {"Drought":"No matching polygon"}
    d=max(values,key=lambda a:str(a["DM"]))
    return {"Drought":"D"+str(d["DM"]).lstrip("D")+" · "+str(pd.to_datetime(d["MapDate"],unit="ms").date())}

def weather(y,x):
    url=retrieve(f"https://api.weather.gov/points/{y:.4f},{x:.4f}")["properties"]["forecastHourly"]
    if not url.startswith("https://api.weather.gov/"):
        raise ValueError()
    p=retrieve(url)["properties"]["periods"][0]
    rh=(p.get("relativeHumidity") or {}).get("value")
    temp=p.get("temperature")
    unit=p.get("temperatureUnit")
    short=p.get("shortForecast")
    forecast=(f"{temp}°{unit}" if temp is not None and unit else "") + (f" · {short}" if short else "")
    wind=" ".join(str(p[k]) for k in ("windSpeed","windDirection") if p.get(k))
    return {"Forecast":forecast.strip(" ·") or NODATA,"Wind":wind or NODATA,"Humidity":str(rh)+"%" if rh is not None else NODATA,"Forecast hour":p.get("startTime") or NODATA}

def terrain(y,x):
    scale=2**13
    tx=(x+180)/360*scale
    ty=(1-math.asinh(math.tan(math.radians(y)))/math.pi)*scale/2
    image=Image.open(BytesIO(retrieve(f"https://s3.amazonaws.com/elevation-tiles-prod/terrarium/13/{int(tx)}/{int(ty)}.png",binary=True))).convert("RGB")
    rgb=np.asarray(image,dtype=float)
    dem=rgb[:,:,0]*256+rgb[:,:,1]+rgb[:,:,2]/256-32768
    spacing=40075017*math.cos(math.radians(y))/(scale*256)
    row,col=int(ty%1*256),int(tx%1*256)
    g=np.gradient(dem,spacing)
    slope=np.degrees(np.arctan(np.hypot(*g)))
    return {"Elevation":f"{dem[row,col]*3.28084:,.0f} ft","Slope":f"{slope[row,col]:.1f}°"}

def land(y,x):
    dy=300/111320
    dx=dy/math.cos(math.radians(y))
    params=dict(service="WMS",request="GetMap",version="1.1.1",layers="mrlc_display:eva_nlcd2021_landcover_20230630",styles="",srs="EPSG:4326",bbox=f"{x-dx},{y-dy},{x+dx},{y+dy}",width=20,height=20,format="image/geotiff")
    image=Image.open(BytesIO(retrieve("https://www.mrlc.gov/geoserver/wms",params,True))).convert("RGB")
    colors=[bytes(c).hex() for c in image.getdata()]
    classes={"Forest":["68ab5f","1c5f2c","b5c58f"],"Shrub":["ccb879"],"Grass":["dfdfc2"],"Developed":["ab0000","eb0000","d99282","dec5c5"]}
    if not set(colors).intersection(sum(classes.values(),[])):
        raise ValueError()
    return {k:f"{sum(c in palette for c in colors)/len(colors):.0%}" for k,palette in classes.items()}

def whp(y,x):
    return evidence.whp(y,x,retrieve)

def perimeters(y,x):
    return evidence.perimeters(y,x,retrieve)

def enrich(y,x,state=""):
    # The same national source jobs run for California and all other states.
    # Local CAL FIRE hazard zones and the configured CONUS land-cover layer
    # have explicit geographic coverage limits.
    state=(state or "").upper()
    jobs={"terrain":terrain,"weather":weather,"drought":drought,"whp":whp,"perimeters":perimeters}
    if state not in ("AK","HI"):jobs["land"]=land
    if state=="CA":jobs["hazard"]=hazard
    result={"Checked":datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")}
    for group,fields in GROUPS.items():
        for field in fields:
            if group=="hazard" and state and state!="CA":result[field]=ZONE_NOT_COVERED
            elif group=="land" and state in ("AK","HI"):result[field]=LAND_NOT_COVERED
            else:result[field]=NODATA
    with ThreadPoolExecutor(7) as pool:
        futures={group:pool.submit(fn,y,x) for group,fn in jobs.items()}
        for group,f in futures.items():
            try:
                data=f.result()
                for field in GROUPS[group]:
                    if data.get(field) not in (None,""):
                        result[field]=data[field]
            except Exception:
                # One failing source cannot hide successful independent readings.
                pass
    return result
