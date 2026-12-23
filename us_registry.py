"""US EPA Facility Registry Service. Download one state at a time, index locally."""
import io, os, sqlite3, tempfile, threading, zipfile
from pathlib import Path
import requests
import pandas as pd

STATES="AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY".split()
ROOT=Path(os.getenv("EMBER_FACILITY_DIR",str(Path(tempfile.gettempdir())/"ember-facilities-v1")))
SOURCE="https://ordsext.epa.gov/FLA/www3/state_files/state_single_{}.zip"
COLS={"REGISTRY_ID":"ID","PRIMARY_NAME":"Facility","CITY_NAME":"City","COUNTY_NAME":"County","FIPS_CODE":"FIPS","STATE_CODE":"State","LATITUDE83":"lat","LONGITUDE83":"lon","NAICS_CODES":"NAICS","SITE_TYPE_NAME":"Type"}
LOCK=threading.Lock()

def fix(conn,state):
    import shapely as sh
    import national as n
    ok=n.risk()
    ids,tree,shapes=n.geography()
    frame=pd.read_sql_query('SELECT rowid,FIPS,lat,lon FROM facilities',conn)
    wrong=frame.FIPS.map(ok.STUSPS)!=state
    corrected=frame[wrong].copy()
    corrected["FIPS"]="00000"
    pts=corrected.dropna(subset=['lat','lon'])
    i,j=tree.query(sh.points(pts.lon.to_numpy(),pts.lat.to_numpy()),predicate="within")
    fips=ids[j]
    matched=(ok.loc[fips,'STUSPS'].to_numpy()==state)
    corrected.loc[pts.index[i[matched]],"FIPS"]=fips[matched]
    conn.executemany("UPDATE facilities SET FIPS=? WHERE rowid=?",zip(corrected.FIPS,corrected.rowid))
    conn.commit()

def index(state,archive=None,replace=False):
    if state not in STATES:raise ValueError("Unsupported state")
    ROOT.mkdir(exist_ok=True,parents=True)
    dest=ROOT/(state+".sqlite")
    if dest.exists() and not replace:return dest
    with LOCK:
        if dest.exists() and not replace:return dest
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            if archive is None:
                archive=Path(tmp)/"state.zip"
                with requests.get(SOURCE.format(state.lower()),stream=True,timeout=(8,100)) as r, archive.open("wb") as f:
                    r.raise_for_status()
                    for block in r.iter_content(262144):f.write(block)
            db=Path(tmp)/"index.sqlite"
            conn=sqlite3.connect(db)
            try:
                with zipfile.ZipFile(archive) as z:
                    name=next(n for n in z.namelist() if n.lower().endswith(".csv"))
                    with z.open(name) as raw:
                        for frame in pd.read_csv(raw,encoding="cp1252",encoding_errors="replace",dtype=str,keep_default_na=False,usecols=list(COLS),chunksize=25000):
                            frame=frame.rename(columns=COLS)
                            frame=frame[(frame.State==state)&frame.ID.ne("")&frame.Facility.ne("")].copy()
                            for field in ["lat","lon"]:frame[field]=pd.to_numeric(frame[field],errors="coerce")
                            frame.loc[~(frame.lat.between(18,72)&(frame.lon.between(-180,-65)|((state=='AK')&frame.lon.between(170,180)))),["lat","lon"]]=None
                            frame["FIPS"]=frame.FIPS.str.strip().str.zfill(5)
                            frame.to_sql("facilities",conn,if_exists="append",index=False)
                conn.executescript("""DELETE FROM facilities WHERE rowid NOT IN (SELECT min(rowid) FROM facilities GROUP BY ID);
                    CREATE UNIQUE INDEX id_idx ON facilities(ID);
                    CREATE INDEX county_idx ON facilities(FIPS);
                    CREATE INDEX city_idx ON facilities(City);""")
                fix(conn,state)
                if not conn.execute("SELECT 1 FROM facilities LIMIT 1").fetchone():raise ValueError("Empty source")
                conn.commit()
            finally:conn.close()
            db.replace(dest)
    return dest

def summary(state,path):
    with sqlite3.connect(path) as db:
        return pd.read_sql_query("SELECT State,FIPS,count(*) AS records,count(lat) AS located FROM facilities GROUP BY State,FIPS",db)

if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('--states',nargs='+',default=STATES,choices=STATES)
    parser.add_argument('--refresh',action='store_true')
    parser.add_argument('--archives',type=Path)
    parser.add_argument('--manifest',type=Path)
    args=parser.parse_args()
    rows=[]
    for state in args.states:
        path=index(state,args.archives/(state+".zip") if args.archives else None,args.refresh)
        df=summary(state,path)
        print(state,df.records.sum(),df.located.sum(),flush=True)
        rows.append(df)
    if args.manifest:pd.concat(rows).to_csv(args.manifest,index=False)
