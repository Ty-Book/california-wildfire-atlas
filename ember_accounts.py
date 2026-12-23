"""Server-side workspace, alert delivery and hosted subscription checkout."""
import hashlib, json, os, smtplib, ssl
from email.message import EmailMessage
from urllib.parse import urlparse
from datetime import datetime,timezone
from ember_data import incidents, distance

def identity(user):
    if not (user.get("email_verified") is True and user.get("sub") and user.get("iss") and user.get("email")):
        raise ValueError("A verified identity is required.")
    if user.get("exp",0) <= datetime.now(timezone.utc).timestamp():
        raise ValueError("Sign in again.")
    return hashlib.sha256((user["iss"]+"|"+user["sub"]).encode()).hexdigest()

def connect():
    import psycopg
    return psycopg.connect(os.environ["DATABASE_URL"],connect_timeout=6,sslmode="require")

def prepare():
    with connect() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS ember_accounts (
          uid text primary key, email text not null, state jsonb not null default '{}',
          revision integer not null default 0, customer text unique)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS ember_notices (
          uid text, site text, incident text, primary key(uid,site,incident))""")

        conn.execute("""CREATE TABLE IF NOT EXISTS ember_shares(
          owner text,member text,primary key(owner,member))""")
        conn.execute("""CREATE TABLE IF NOT EXISTS ember_keys(
          owner text primary key,digest text unique not null)""")

def read(uid,email):
    prepare()
    with connect() as conn:
        conn.execute("INSERT INTO ember_accounts(uid,email) VALUES (%s,%s) ON CONFLICT(uid) DO UPDATE SET email=excluded.email",(uid,email))
        return conn.execute("SELECT state,revision,customer FROM ember_accounts WHERE uid=%s",(uid,)).fetchone()

def save(uid,state,revision):
    with connect() as conn:
        row=conn.execute("UPDATE ember_accounts SET state=%s,revision=revision+1 WHERE uid=%s AND revision=%s RETURNING revision",(json.dumps(state,allow_nan=False),uid,revision)).fetchone()
        if not row:
            raise ValueError("Workspace changed in another session")
        return row[0]

def stripe_client():
    import stripe
    stripe.api_key=os.environ["STRIPE_SECRET_KEY"]
    return stripe

def prices():
    return {name:os.getenv("STRIPE_"+name.upper()+"_PRICE") for name in ["Starter","Professional","Enterprise","Report"] if os.getenv("STRIPE_"+name.upper()+"_PRICE")}

def plan(customer):
    if not customer or not os.getenv("STRIPE_SECRET_KEY"):
        return "Preview"
    stripe=stripe_client()
    plans={i.price.id for sub in stripe.Subscription.list(customer=customer,status="active").auto_paging_iter() for i in sub["items"].data}
    return next((k for k in ["Enterprise","Professional","Starter"] if prices().get(k) in plans),"Preview")

def pay(uid,email,product,site_id=""):
    stripe=stripe_client()
    base=os.environ["APP_URL"].rstrip("/")
    if urlparse(base).scheme!="https":
        raise ValueError()
    with connect() as conn:
        customer=conn.execute("SELECT customer FROM ember_accounts WHERE uid=%s FOR UPDATE",(uid,)).fetchone()[0]
        if not customer:
            customer=stripe.Customer.create(email=email,idempotency_key="ember-customer-"+uid).id
            conn.execute("UPDATE ember_accounts SET customer=%s WHERE uid=%s",(customer,uid))
    if product=="Manage" or (product!="Report" and plan(customer)!="Preview"):
        return stripe.billing_portal.Session.create(customer=customer,return_url=base).url
    return stripe.checkout.Session.create(customer=customer,mode="payment" if product=="Report" else "subscription",
        line_items=[{"price":prices()[product],"quantity":1}],metadata={"property":site_id},
        success_url=base+"/?receipt={CHECKOUT_SESSION_ID}",cancel_url=base).url

def receipt(customer,token):
    if not customer or not token.startswith("cs_"):
        return ""
    s=stripe_client().checkout.Session.retrieve(token,expand=["line_items"])
    if s.customer==customer and s.payment_status=="paid" and s.mode=="payment" and s.line_items.data[0].price.id==prices().get("Report"):
        return s.metadata.get("property","")
    return ""

def monitor():
    # Explicit operator activation and individual opt-in are both required.
    if os.getenv("ENABLE_EMAIL")!="yes":
        return
    events,stamp=incidents()
    prepare()
    with connect() as db:
        users=db.execute("SELECT uid,email,state FROM ember_accounts WHERE state->>'alerts'='true'").fetchall()
    for uid,email,state in users:
        for site in state.get("sites",[]):
            for e in events:
                miles=distance(site["lat"],site["lon"],e["lat"],e["lon"])
                if not e["id"] or miles>state["radius"]:
                    continue
                with connect() as db:
                    if not db.execute("INSERT INTO ember_notices VALUES (%s,%s,%s) ON CONFLICT DO NOTHING RETURNING uid",(uid,site["id"],e["id"])).fetchone():
                        continue
                    msg=EmailMessage()
                    msg["To"],msg["From"],msg["Subject"]=email,os.environ["SMTP_FROM"],"EmberAtlas | Nearby wildfire record"
                    msg.set_content(f"{site['name']} • {e['name']} is listed {miles:.1f} miles away in NIFC records checked {stamp}. This distance is to a reported point. Data may be delayed. Follow official local alerts and evacuation instructions. https://www.fire.ca.gov/incidents\nManage alerts at "+os.environ["APP_URL"])
                    with smtplib.SMTP_SSL(os.environ["SMTP_HOST"],int(os.getenv("SMTP_PORT","465")),timeout=15,context=ssl.create_default_context()) as smtp:
                        smtp.login(os.environ["SMTP_USER"],os.environ["SMTP_PASSWORD"])
                        smtp.send_message(msg)

if __name__=="__main__":
    monitor()

def provision_team(uid,emails):
    with connect() as conn:
        conn.execute("DELETE FROM ember_shares WHERE owner=%s",(uid,))
        for email in set(emails):
            conn.execute("INSERT INTO ember_shares(owner,member) VALUES (%s,%s)",(uid,email.strip().lower()))

def shared_with(email):
    with connect() as conn:
        rows=conn.execute("""SELECT a.email,a.customer,a.state->'sites'
          FROM ember_accounts a JOIN ember_shares s ON s.owner=a.uid
          WHERE s.member=%s""",(email.strip().lower(),)).fetchall()
    return {owner:sites or [] for owner,customer,sites in rows if plan(customer) in ("Professional","Enterprise")}

def api_key(uid,issue):
    import secrets
    token=secrets.token_urlsafe(40) if issue else None
    with connect() as conn:
        conn.execute("DELETE FROM ember_keys WHERE owner=%s",(uid,))
        if issue:conn.execute("INSERT INTO ember_keys(owner,digest) VALUES (%s,%s)",(uid,hashlib.sha256(token.encode()).hexdigest()))
    return token
