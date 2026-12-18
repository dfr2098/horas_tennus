"""Ejecutar con make probar-acceso. Solo admite bases de prueba generadas localmente."""
import json
import os
import re
import subprocess
import sys
import time
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
from uuid import uuid4

import psycopg
import pyotp

from app.bootstrap import create_company
from app.security import cipher, tenant

if not re.fullmatch(r"hora_test_[0-9a-f]{32}",os.environ["PGDATABASE"]):
    sys.exit("Se requiere una base temporal")

password = uuid4().hex
url = "http://127.0.0.1:8901/api/"


def api(path, status=200, data=None, token=None):
    req = Request(url+path, json.dumps(data).encode() if data is not None else None,
                  {"Content-Type":"application/json"})
    if token:
        req.add_header("Authorization","Bearer "+token)
    try:
        response = urlopen(req,timeout=8)
    except HTTPError as error:
        response = error
    with response:
        result = json.load(response)
        assert response.status==status,(path,status,response.status)
        assert password not in str(result)
        return result


def auth(company,login,seed):
    params = dict(company_id=str(company),login=login,password=password,otp=pyotp.TOTP(seed).now())
    token = api("login",data=params)["access_token"]
    if login=="root":
        api("login",401,params)
    return token


def run():
    seeds = [pyotp.random_base32() for _ in range(2)]
    with psycopg.connect() as db:
        a,b = [create_company(db,"Demo","DEMO","root",password,seed) for seed in seeds]
    one,two = auth(a,"root",seeds[0]),auth(b,"root",seeds[1])
    api("employees",401)
    api("me",401,token=str(b)+"."+one.split(".")[1])
    api("login",422,{"private":password})
    api("login",413,{"private":"x"*17000})
    assert api("company",token=one)["id"]==str(a)
    payload = dict(name="Demo",curp="AAAA010101HABCDE00",hired_on="2020-01-01",
                   position="Prueba",notice_version="v1",delivered_on="2020-01-01",evidence_ref="demo")
    api("employees",422,{**payload,"notice_version":""},one)
    api("employees",422,{**payload,"transfer_recipient":"unknown"},one)
    eid = api("employees",201,payload,one)["employment_id"]
    api("employees",409,payload,one)
    api("employees/"+eid,404,token=two)
    api("employees/"+eid+"/end",404,{"reason":"prueba"},two)
    api("employees/"+eid+"/end",422,{},one)
    api("employees",201,payload,two)
    with tenant(a) as db:
        check = db.execute("SELECT current_user,rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user").fetchone()
        assert check==dict(current_user="attendance_app",rolsuper=False,rolbypassrls=False)
        records = db.execute("SELECT curp_ciphertext FROM hora.person").fetchall()
        assert len(records)==1 and cipher().decrypt(records[0]["curp_ciphertext"]).decode()==payload["curp"]
    assert payload["curp"] not in str(api("employees",token=one))
    print("OK · MFA, repetición, RLS, roles de BD, altas y cifrado",flush=True)
    def invite(login,role,**scope):
        reply = api("invitations",201,dict(login=login,role=role,employment_id=eid,**scope),one)
        params = dict(company_id=str(a),login=login,password=password,code=reply["code"])
        seed = api("activate",data=params)["totp_secret"]
        api("activate",401,params)
        return auth(a,login,seed),reply["account_id"]

    employee,account = invite("persona","empleado")
    api("employees",403,payload,employee)
    api("invitations",403,dict(login="test",role="rh",employment_id=eid),employee)
    api("accounts/"+account+"/disable",404,{},two)
    api("accounts/"+account+"/disable",200,{},one)
    api("me",401,token=employee)
    auditor,_ = invite("audit","auditor")
    api("employees",403,payload,auditor)
    hr,_ = invite("recursos","rh")
    api("employees",201,{**payload,"curp":"AAAA010101HABCDE01"},hr)
    emp,_ = invite("persona2","empleado")
    assert len(api("employees",token=emp))==1
    with psycopg.connect() as db:
        site = db.execute("""INSERT INTO hora.site(company_id,name,timezone,kind)
            VALUES (%s,'Demo','UTC','test') RETURNING id""",(a,)).fetchone()[0]
        db.execute("""INSERT INTO hora.assignment(company_id,employment_id,site_id,modality,schedule,valid,planning)
            VALUES (%s,%s,%s,'test','{}',daterange(current_date,NULL),'libre')""",(a,eid,site))
    supervisor,_ = invite("jefe","supervisor",site_id=str(site))
    assert len(api("employees",token=supervisor))==1
    multi,multi_account = invite("multi","auditor")
    scope = {"role":"supervisor","site_id":str(site)}
    gid = api(f"accounts/{multi_account}/grants",201,scope,one)["grant_id"]
    api(f"accounts/{multi_account}/grants",409,scope,one)
    api(f"accounts/{multi_account}/grants",422,{"role":"rh","site_id":str(site)},one)
    api(f"accounts/{multi_account}/grants",404,{"role":"rh"},two)
    api(f"accounts/{api('me',token=one)['id']}/grants",403,{"role":"rh"},one)
    assert api("me",token=multi)["roles"]==["auditor","supervisor"]
    api(f"grants/{gid}/revoke",404,{},two)
    api(f"grants/{gid}/revoke",200,{},one)
    assert api("me",token=multi)["roles"]==["auditor"]
    print("OK · varios roles por cuenta, duplicado, ámbito y revocación",flush=True)
    request_id = api("privacy/requests",201,{"kind":"acceso"},emp)["id"]
    resolve = "privacy/requests/"+request_id+"/resolve"
    api(resolve,404,{"decision_ref":"test"},two)
    api(resolve,403,{"decision_ref":"test"},emp)
    api(resolve,200,{"decision_ref":"test"},one)
    assert api("privacy/requests",token=emp)[0]["resolved_at"]
    assert not api("privacy/requests",token=two)
    for _ in range(4):
        api("login",401,dict(company_id=str(a),login="persona2",password=password+"x",otp="000000"))
    api("login",429,dict(company_id=str(a),login="persona2",password=password+"x",otp="000000"))
    api("login",429,dict(company_id=str(a),login="persona2",password=password,otp="000000"))
    with tenant(a) as scoped:
        from app.directory import unlock_account
        admin_id = scoped.execute("SELECT id FROM hora.account WHERE login_ref='root'").fetchone()["id"]
        locked = scoped.execute(
            "SELECT id,otp_key FROM hora.account WHERE login_ref='persona2'").fetchone()
        unlock_account(scoped, {"company_id": a, "id": admin_id}, locked["id"])
        seed = cipher().decrypt(locked["otp_key"]).decode()
    api("login",200,dict(company_id=str(a),login="persona2",password=password,otp=pyotp.TOTP(seed).now()))
    api("employees/"+eid+"/end",data={"reason":"prueba"},token=one)
    for token in (emp,hr,auditor,multi):
        api("me",401,token=token)
    api("logout",data={},token=one)
    api("me",401,token=one)
    print("OK · invitaciones, permisos, bloqueo, revocación, baja y cierre de sesión")


process = subprocess.Popen([sys.executable,"-m","uvicorn","app.main:app","--port","8901","--no-access-log"])
try:
    for _ in range(60):
        try:
            with urlopen("http://127.0.0.1:8901/health",timeout=2):
                break
        except URLError:
            time.sleep(.2)
    run()
finally:
    process.terminate()
    process.wait(timeout=10)
