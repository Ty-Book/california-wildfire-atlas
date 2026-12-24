"""Offline integration check. Uses temporary Postgres, a mocked subscription and fake mail."""
from unittest.mock import patch
import os,tempfile
from pathlib import Path
import pgserver,psycopg
import ember_accounts as a
import ember_monitor as monitor
import ember_data as feed
from datetime import datetime, timezone, timedelta
import ember_api as api
from fastapi.testclient import TestClient
from contextlib import ExitStack
folder=Path(tempfile.mkdtemp())
import subprocess,atexit,secrets
bins=Path(pgserver.__file__).parent/'pginstall'/'bin'
pw=secrets.token_urlsafe(32)
(folder/'key').write_text(pw)
data=folder/'db'
subprocess.run([bins/'initdb','-D',data,'--auth=scram-sha-256','--username=postgres','--pwfile='+str(folder/'key'),'--locale=C','--encoding=UTF8'],check=True)
(folder/'key').unlink()
subprocess.run([bins/'pg_ctl','-D',data,'-l',folder/'log','-o',"-h 127.0.0.1 -p 35489 -c unix_socket_directories=''","start"],check=True)
atexit.register(subprocess.run,[bins/'pg_ctl','-D',data,"stop"])
def local():
    return psycopg.connect(host="127.0.0.1",port=35489,user="postgres",password=pw,dbname="postgres")
with ExitStack() as e:
    for module in [a,api]:
        e.enter_context(patch.object(module,'connect',local))
        e.enter_context(patch.object(module,'plan',lambda _:'Enterprise'))
    state,revision,_=a.read('unit','one@example.invalid')
    site=dict(name='Site A',id='example',lat=37.,lon=-121.)
    a.save('unit',dict(sites=[site],alerts=True,alerts_since=(datetime.now(timezone.utc)-timedelta(minutes=5)).isoformat(),radius=5),revision)
    assert a.read('other','two@example.invalid')[0]=={}
    try:a.save('unit',{},revision)
    except ValueError:pass
    else:raise AssertionError()
    a.provision_team('unit',['two@example.invalid'])
    assert a.shared_with('two@example.invalid')['one@example.invalid']==[site]
    a.provision_team('unit',[])
    assert not a.shared_with('two@example.invalid')
    with TestClient(api.app) as client:
        headers={'Authorization':'Bearer '+a.api_key('unit',True)}
        assert client.get('/v1/properties',headers=headers).json()=={'properties':[site]}
        a.api_key('unit',False)
        assert client.get('/v1/properties',headers=headers).status_code==403
    e.enter_context(patch.dict(os.environ,dict(ENABLE_MONITOR_WORKER='yes',DATABASE_URL='test',ENABLE_EMAIL='yes',SMTP_FROM='a@example.invalid',APP_URL='https://example.invalid',SMTP_USER='a',SMTP_HOST='localhost',SMTP_PASSWORD='dummy')))
    e.enter_context(patch.object(feed,'incidents',return_value=([dict(site,discovered=datetime.now(timezone.utc).isoformat()),dict(site,lat=39,id='elsewhere',discovered=datetime.now(timezone.utc).isoformat())],'test')))
    smtp=e.enter_context(patch.object(monitor.smtplib,'SMTP_SSL'))
    a.monitor() # legacy invocation remains a no-send dry run
    monitor.run_monitor(deliver=True)
    monitor.run_monitor(deliver=True)
    assert smtp.return_value.__enter__.return_value.send_message.call_count==1
    print('Isolation, stale writes, team access, API revocation, incident radius and duplicate suppression passed')
