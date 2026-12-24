"""Optional private-deployment wildfire notification worker.

Explicit operator enablement + verified account opt-in + discovery after opt-in.
No customer info in public refresh jobs or logs. Dry run does NOT send email.
"""
import os, math, smtplib, ssl
from datetime import datetime, timezone
from email.message import EmailMessage
from urllib.parse import urlparse
from ember_updates import miles, num

MAX_DELIVERIES=25
REQUIRED=("DATABASE_URL","SMTP_USER","SMTP_PASSWORD","SMTP_HOST","SMTP_FROM","APP_URL")
def enabled():
    return os.getenv("ENABLE_MONITOR_WORKER")=="yes" and os.getenv("ENABLE_EMAIL")=="yes" and all(os.getenv(k) for k in REQUIRED) and urlparse(os.getenv("APP_URL","")).scheme=="https"

def parsed(value):
    try:
        t=datetime.fromisoformat(str(value).replace("Z","+00:00"))
        return t if t.tzinfo is not None else None
    except (TypeError,ValueError):return None

def candidates(state,events):
    if state.get("alerts") is not True:return []
    since=parsed(state.get("alerts_since"))
    radius=num(state.get("radius"),1,100)
    if since is None or radius is None:return []
    result=[]
    for site in state.get("sites",[]):
        y=num(site.get("lat"),-90,90);x=num(site.get("lon"),-180,180)
        if y is None or x is None or not site.get("id"):continue
        for e in events:
            discovered=parsed(e.get("discovered"))
            if not e.get("id") or discovered is None or discovered<since:continue
            a=num(e.get("lat"),-90,90);b=num(e.get("lon"),-180,180)
            if a is None or b is None:continue
            d=miles(y,x,a,b)
            if d<=radius:result.append((site,e,d))
    return sorted(result,key=lambda t:(t[2],str(t[0]["id"]),str(t[1]["id"])))

def send(email,site,event,distance,stamp):
    msg=EmailMessage()
    msg["To"],msg["From"],msg["Subject"]=email,os.environ["SMTP_FROM"],"EmberAtlas | Nearby reported wildfire"
    msg.set_content(f"{site['name']}: {event['name']} is listed {distance:.1f} miles away, based on federal incident records retrieved {stamp}. "
                    "Distance is to a reported point, not the fire edge. This is not an emergency warning; data may be delayed. "
                    "Follow official local alerts and evacuation instructions: https://www.ready.gov/wildfires\n"
                    "Manage or disable alerts: "+os.environ["APP_URL"])
    with smtplib.SMTP_SSL(os.environ["SMTP_HOST"],int(os.getenv("SMTP_PORT","465")),timeout=15,context=ssl.create_default_context()) as smtp:
        smtp.login(os.environ["SMTP_USER"],os.environ["SMTP_PASSWORD"]);smtp.send_message(msg)

def run_monitor(deliver=False):
    # Default CLI invocation is a dry-run with no network/DB/customer reads.
    if not deliver or not enabled():return {"status":"disabled or dry run","sent":0}
    from ember_accounts import connect,prepare
    from ember_data import incidents
    prepare()
    sent=0;failed=0
    def heartbeat(status):
        with connect() as db:
            db.execute("INSERT INTO ember_monitor_status(id,checked,status) VALUES (1,now(),%s) ON CONFLICT(id) DO UPDATE SET checked=excluded.checked,status=excluded.status",(status,))
    try:
        events,stamp=incidents()
        with connect() as db:
            users=db.execute("SELECT uid,state FROM ember_accounts WHERE state->>'alerts'='true' ORDER BY uid").fetchall()
        # Cap outbound mail; subsequent runs continue pending matches. No recipient or site data logged.
        for uid,state in users:
            if sent+failed>=MAX_DELIVERIES:break
            for site,event,_ in candidates(state,events):
                if sent+failed>=MAX_DELIVERIES:break
                try:
                    # Recheck the current opt-in and property under a lock immediately
                    # before each send. Commit the deduplication marker per message.
                    with connect() as db:
                        row=db.execute("SELECT email,state FROM ember_accounts WHERE uid=%s FOR UPDATE",(uid,)).fetchone()
                        if not row:continue
                        email,current=row
                        relevant=next((t for t in candidates(current,[event]) if t[0]["id"]==site["id"]),None)
                        if not relevant:continue
                        reviewed,ev,d=relevant
                        if not db.execute("INSERT INTO ember_notices VALUES (%s,%s,%s) ON CONFLICT DO NOTHING RETURNING uid",(uid,reviewed["id"],ev["id"])).fetchone():continue
                        send(email,reviewed,ev,d,stamp)
                    sent+=1
                except Exception:failed+=1
        heartbeat("Partial delivery errors" if failed else "Check completed")
        return {"status":"partial" if failed else "checked","sent":sent,"failed":failed}
    except Exception:
        try:heartbeat("Feed or worker unavailable")
        except Exception:pass
        raise RuntimeError("Monitor failed; no claim of successful check") from None

if __name__=="__main__":
    import argparse,json
    a=argparse.ArgumentParser();a.add_argument("--deliver",action="store_true")
    print(json.dumps(run_monitor(a.parse_args().deliver)))
