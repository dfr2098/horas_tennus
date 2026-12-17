from datetime import date
from secrets import token_urlsafe
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, SecretStr, field_validator

from .security import allowed, audit, authenticate, cipher, current, digest, index

router = APIRouter(prefix="/api")
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
LoginName = Annotated[str, StringConstraints(pattern=r"^[a-z0-9._@+-]{3,80}$")]
directory_admin = allowed("admin", "rh")


class Form(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Credentials(Form):
    company_id: UUID
    login: LoginName
    password: SecretStr = Field(min_length=15, max_length=128)

    @field_validator("password")
    @classmethod
    def valid_password(cls, value):
        if not value.get_secret_value().strip():
            raise ValueError("Contraseña vacía")
        return value


class Login(Credentials):
    otp: str = Field(pattern=r"^[0-9]{6}$")


class Activate(Credentials):
    code: str = Field(min_length=30, max_length=80)


class Employee(Form):
    name: Text
    curp: str = Field(pattern=r"^[A-Z][AEIOUX][A-Z]{2}[0-9]{6}[HM][A-Z]{5}[A-Z0-9][0-9]$")
    position: Text
    hired_on: date
    notice_version: Text
    delivered_on: date
    evidence_ref: Text


class Invitation(Form):
    login: LoginName
    role: Literal["empleado", "rh", "supervisor", "auditor"]
    employment_id: UUID
    site_id: UUID | None = None
    project_id: UUID | None = None


@router.post("/login")
def login(data: Login):
    return authenticate(data)


@router.post("/activate")
def activate(data: Activate):
    return authenticate(data, activate=True)


@router.post("/logout")
def logout(ctx=Depends(current)):
    db, u = ctx
    db.execute("UPDATE hora.session SET revoked_at=now() WHERE id=%s", (u["session_id"],))
    audit(db,u["company_id"],u["id"],"session.closed",u["session_id"])
    return {"revoked": True}


@router.get("/me")
def me(ctx=Depends(current)):
    return ctx[1]


@router.get("/company")
def company(ctx=Depends(current)):
    db, u = ctx
    return db.execute("SELECT id,legal_name,rfc,employer_number FROM hora.company WHERE id=%s",
                      (u["company_id"],)).fetchone()


@router.post("/employees", status_code=201)
def hire(data: Employee, ctx=Depends(directory_admin)):
    db, u = ctx
    co = u["company_id"]
    if max(data.hired_on,data.delivered_on) > date.today():
        raise HTTPException(422, "Revisa las fechas")
    token = index(co,data.curp)
    person = db.execute("""INSERT INTO hora.person(company_id,name,curp_ciphertext,curp_token)
        VALUES (%s,%s,%s,%s) ON CONFLICT (company_id,curp_token) DO NOTHING RETURNING id""",
        (co,data.name,cipher().encrypt(data.curp.encode()),token)).fetchone()
    if not person:
        person = db.execute("SELECT id,name FROM hora.person WHERE curp_token=%s",
                            (token,)).fetchone()
        if person["name"] != data.name or db.execute("""SELECT 1 FROM hora.employment
            WHERE person_id=%s AND (ended_on IS NULL OR ended_on >= %s)""",
            (person["id"],data.hired_on)).fetchone():
            raise HTTPException(409,"Revisar identidad o relación anterior")
    emp = db.execute("""INSERT INTO hora.employment(company_id,person_id,hired_on)
        VALUES (%s,%s,%s) RETURNING id""",(co,person["id"],data.hired_on)).fetchone()["id"]
    db.execute("""INSERT INTO hora.terms(company_id,employment_id,valid,position,regime)
        VALUES (%s,%s,daterange(%s,NULL),%s,'pending_review')""",(co,emp,data.hired_on,data.position))
    db.execute("""INSERT INTO hora.privacy_record(company_id,employment_id,notice_version,
        delivered_on,evidence_ref) VALUES (%s,%s,%s,%s,%s)""",
        (co,emp,data.notice_version,data.delivered_on,data.evidence_ref))
    audit(db,co,u["id"],"employment.created",emp)
    return {"employment_id":emp}


def employees(ctx, employee_id, limit, offset):
    db,u = ctx
    sql = """SELECT e.id employment_id,p.name,e.hired_on,e.ended_on,t.position
        FROM hora.employment e JOIN hora.person p ON (p.company_id,p.id)=(e.company_id,e.person_id)
        JOIN hora.terms t ON (t.company_id,t.employment_id)=(e.company_id,e.id)
          AND t.valid @> coalesce(e.ended_on,current_date) WHERE e.company_id=%s"""
    args = [u["company_id"]]
    if employee_id:
        sql += " AND e.id=%s"
        args.append(employee_id)
    if u["role_name"] == "empleado":
        sql += " AND e.id=%s"
        args.append(u["employment_id"])
    if u["role_name"] == "supervisor":
        sql += """ AND e.ended_on IS NULL AND EXISTS (SELECT FROM hora.assignment x
            WHERE x.employment_id=e.id AND x.company_id=e.company_id AND x.valid @> current_date
              AND (%s::uuid IS NOT NULL OR %s::uuid IS NOT NULL)
              AND (%s::uuid IS NULL OR x.site_id=%s) AND (%s::uuid IS NULL OR x.project_id=%s))"""
        site, project = u["site_id"], u["project_id"]
        args.extend([site,project,site,site,project,project])
    rows = db.execute(sql+" ORDER BY e.id LIMIT %s OFFSET %s", [*args,limit,offset]).fetchall()
    audit(db,u["company_id"],u["id"],"directory.read",employee_id or "page")
    return rows


read_access = allowed("admin","rh","supervisor","empleado","auditor")


@router.get("/employees")
def directory(limit:int=Query(50,ge=1,le=100),offset:int=Query(0,ge=0),ctx=Depends(read_access)):
    return employees(ctx,None,limit,offset)


@router.get("/employees/{employee_id}")
def employee(employee_id:UUID,ctx=Depends(read_access)):
    rows = employees(ctx,employee_id,1,0)
    if not rows:
        raise HTTPException(404,"Registro no disponible")
    return rows[0]


@router.post("/invitations",status_code=201)
def invite(data: Invitation,ctx=Depends(allowed("admin"))):
    db,u = ctx
    co = u["company_id"]
    if (data.role=="supervisor") != bool(data.site_id or data.project_id):
        raise HTTPException(422,"El supervisor requiere sitio o proyecto")
    if not db.execute("SELECT id FROM hora.employment WHERE id=%s AND ended_on IS NULL FOR SHARE",
                      (data.employment_id,)).fetchone():
        raise HTTPException(404,"Relación no disponible")
    code = token_urlsafe(32)
    account = db.execute("""INSERT INTO hora.account(company_id,login_ref,employment_id,
        invitation_hash,invitation_until) VALUES (%s,%s,%s,%s,now()+interval '15 minutes')
        RETURNING id""",(co,data.login,data.employment_id,digest(code))).fetchone()["id"]
    db.execute("""INSERT INTO hora.role_grant(company_id,account_id,role_name,valid,site_id,project_id)
        VALUES (%s,%s,%s,tstzrange(now(),NULL),%s,%s)""",
        (co,account,data.role,data.site_id,data.project_id))
    audit(db,co,u["id"],"account.invited",account)
    return {"account_id":account,"code":code}


def revoke(db,co,actor,account):
    db.execute("""UPDATE hora.account SET disabled_at=now(),invitation_hash=NULL,
        invitation_until=NULL WHERE id=%s""",(account,))
    db.execute("UPDATE hora.session SET revoked_at=now() WHERE account_id=%s AND revoked_at IS NULL",
               (account,))
    audit(db,co,actor,"account.disabled",account)


@router.post("/accounts/{account_id}/disable")
def disable(account_id:UUID,ctx=Depends(allowed("admin"))):
    db,u = ctx
    if account_id==u["id"] or not db.execute("SELECT id FROM hora.account WHERE id=%s",
                                              (account_id,)).fetchone():
        raise HTTPException(404,"Cuenta no disponible")
    revoke(db,u["company_id"],u["id"],account_id)
    return {"disabled":True}


@router.post("/employees/{employee_id}/end")
def terminate(employee_id:UUID,ctx=Depends(directory_admin)):
    db,u = ctx
    if employee_id==u["employment_id"]:
        raise HTTPException(403,"Se requiere otro responsable")
    row = db.execute("""UPDATE hora.employment SET ended_on=current_date
        WHERE id=%s AND ended_on IS NULL RETURNING ended_on""",(employee_id,)).fetchone()
    if not row:
        raise HTTPException(404,"Relación no disponible")
    for account in db.execute("SELECT id FROM hora.account WHERE employment_id=%s AND disabled_at IS NULL",
                              (employee_id,)).fetchall():
        revoke(db,u["company_id"],u["id"],account["id"])
    db.execute("""UPDATE hora.channel_link SET revoked_at=now()
                  WHERE employment_id=%s AND revoked_at IS NULL""",(employee_id,))
    audit(db,u["company_id"],u["id"],"employment.ended",employee_id)
    return row


class PrivacyRequest(Form):
    kind: Literal["acceso","rectificacion","cancelacion","oposicion"]


class Resolution(Form):
    decision_ref: Text


@router.post("/privacy/requests",status_code=201)
def request_privacy(data: PrivacyRequest,ctx=Depends(current)):
    db,u = ctx
    if not u["employment_id"]:
        raise HTTPException(403,"Se requiere una relación laboral")
    row = db.execute("""INSERT INTO hora.privacy_request(company_id,employment_id,kind)
        VALUES (%s,%s,%s) RETURNING id,requested_at""",
        (u["company_id"],u["employment_id"],data.kind)).fetchone()
    audit(db,u["company_id"],u["id"],"privacy.requested",row["id"])
    return row


@router.get("/privacy/requests")
def list_privacy(offset:int=Query(0,ge=0),ctx=Depends(current)):
    db,u = ctx
    admin = u["role_name"] in ("admin","rh") and not (u["site_id"] or u["project_id"])
    rows = db.execute("""SELECT id,employment_id,kind,requested_at,resolved_at
        FROM hora.privacy_request WHERE %s OR employment_id=%s
        ORDER BY requested_at,id LIMIT 50 OFFSET %s""",
        (admin,u["employment_id"],offset)).fetchall()
    audit(db,u["company_id"],u["id"],"privacy.read","page")
    return rows


@router.post("/privacy/requests/{request_id}/resolve")
def resolve_privacy(request_id:UUID,data:Resolution,ctx=Depends(directory_admin)):
    db,u = ctx
    row = db.execute("""UPDATE hora.privacy_request SET decision_ref=%s,resolved_at=now()
        WHERE id=%s AND resolved_at IS NULL AND employment_id IS DISTINCT FROM %s
        RETURNING id,resolved_at""",(data.decision_ref,request_id,u["employment_id"])).fetchone()
    if not row:
        raise HTTPException(404,"Solicitud no disponible")
    audit(db,u["company_id"],u["id"],"privacy.resolved",request_id)
    return row
