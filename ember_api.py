"""Optional standalone ASGI service. Serve behind a rate-limited TLS proxy."""
import hashlib
from fastapi import FastAPI, Depends, HTTPException, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from ember_accounts import connect, plan

app=FastAPI(title="EmberAtlas portfolio API",version="1.0")

@app.get("/v1/properties")
def properties(response:Response, credentials:HTTPAuthorizationCredentials=Depends(HTTPBearer())):
    token=hashlib.sha256(credentials.credentials.encode()).hexdigest()
    with connect() as conn:
        row=conn.execute("""SELECT a.customer,a.state->'sites' FROM ember_keys k
          JOIN ember_accounts a ON a.uid=k.owner WHERE k.digest=%s""",(token,)).fetchone()
    if not row or plan(row[0])!="Enterprise":
        raise HTTPException(status_code=403,detail="Access denied")
    response.headers["Cache-Control"]="no-store"
    return {"properties":row[1] or []}
