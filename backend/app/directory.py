from datetime import date, timedelta
import re
from secrets import token_urlsafe
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, SecretStr, field_validator

from .security import allowed, audit, authenticate, cipher, current, digest, has, index

router = APIRouter(prefix="/api")
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
LoginName = Annotated[str, StringConstraints(pattern=r"^[a-z0-9._@+-]{3,80}$")]
Role = Literal["empleado", "rh", "supervisor", "auditor"]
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
    role: Role
    employment_id: UUID
    site_id: UUID | None = None
    project_id: UUID | None = None


class Grant(Form):
    role: Role
    site_id: UUID | None = None
    project_id: UUID | None = None


class Ending(Form):
    ended_on: date | None = None
    reason: Text


def hire_employee(db, u, data):
    co = u["company_id"]
    if max(data.hired_on, data.delivered_on) > u["today"]:
        raise HTTPException(422, "Las fechas de ingreso y de aviso no pueden ser futuras")
    token = index(co, data.curp)
    person = db.execute("""INSERT INTO hora.person(company_id,name,curp_ciphertext,curp_token)
        VALUES (%s,%s,%s,%s) ON CONFLICT (company_id,curp_token) DO NOTHING RETURNING id""",
        (co, data.name, cipher().encrypt(data.curp.encode()), token)).fetchone()
    if not person:
        person = db.execute("SELECT id,name FROM hora.person WHERE curp_token=%s",
                            (token,)).fetchone()
        if person["name"] != data.name or db.execute("""SELECT 1 FROM hora.employment
            WHERE person_id=%s AND (ended_on IS NULL OR ended_on >= %s)""",
            (person["id"], data.hired_on)).fetchone():
            raise HTTPException(409, "Revisar identidad o relación anterior")
    emp = db.execute("""INSERT INTO hora.employment(company_id,person_id,hired_on)
        VALUES (%s,%s,%s) RETURNING id""", (co, person["id"], data.hired_on)).fetchone()["id"]
    db.execute("""INSERT INTO hora.terms(company_id,employment_id,valid,position,regime)
        VALUES (%s,%s,daterange(%s,NULL),%s,'pending_review')""", (co, emp, data.hired_on, data.position))
    db.execute("""INSERT INTO hora.privacy_record(company_id,employment_id,notice_version,
        delivered_on,evidence_ref) VALUES (%s,%s,%s,%s,%s)""",
        (co, emp, data.notice_version, data.delivered_on, data.evidence_ref))
    audit(db, co, u["id"], "employment.created", emp)
    return emp


def employees(db, u, employee_id=None, limit=50, offset=0, search=None, status=None):
    sql = """SELECT e.id employment_id,p.name,e.hired_on,e.ended_on,e.end_reason,t.position
        FROM hora.employment e JOIN hora.person p ON (p.company_id,p.id)=(e.company_id,e.person_id)
        JOIN hora.terms t ON (t.company_id,t.employment_id)=(e.company_id,e.id)
          AND t.valid @> coalesce(e.ended_on,%s) WHERE e.company_id=%s"""
    args = [u["today"], u["company_id"]]
    if employee_id:
        sql += " AND e.id=%s"
        args.append(employee_id)
    if search:
        sql += " AND p.name ILIKE %s"
        args.append("%" + search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
    if status == "activos":
        sql += " AND e.ended_on IS NULL"
    elif status == "bajas":
        sql += " AND e.ended_on IS NOT NULL"
    if not has(u, "admin", "rh", "auditor"):
        sites = [s for s, _ in u["scopes"]]
        projects = [p for _, p in u["scopes"]]
        sql += """ AND (e.id IS NOT DISTINCT FROM %s OR (e.ended_on IS NULL AND EXISTS (
            SELECT FROM hora.assignment x, unnest(%s::uuid[],%s::uuid[]) s(site,project)
            WHERE x.company_id=e.company_id AND x.employment_id=e.id AND x.valid @> %s::date
              AND (s.site IS NOT NULL OR s.project IS NOT NULL)
              AND (s.site IS NULL OR x.site_id=s.site) AND (s.project IS NULL OR x.project_id=s.project))))"""
        args.extend([u["employment_id"], sites, projects, u["today"]])
    rows = db.execute(sql + " ORDER BY p.name,e.id LIMIT %s OFFSET %s", [*args, limit, offset]).fetchall()
    audit(db, u["company_id"], u["id"], "directory.read", employee_id or "page")
    return rows


def end_employment(db, u, employee_id, ended_on, reason):
    if employee_id == u["employment_id"]:
        raise HTTPException(403, "Se requiere otro responsable")
    ended_on = ended_on or u["today"]
    row = db.execute("""SELECT hired_on FROM hora.employment WHERE id=%s AND ended_on IS NULL
                        FOR UPDATE""", (employee_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Relación no disponible")
    if not row["hired_on"] <= ended_on <= u["today"]:
        raise HTTPException(422, "La baja debe ser entre el ingreso y hoy")
    db.execute("UPDATE hora.employment SET ended_on=%s,end_reason=%s WHERE id=%s",
               (ended_on, reason, employee_id))
    # Las asignaciones posteriores a la baja quedan inertes porque la relación terminó.
    db.execute("""UPDATE hora.assignment SET valid=daterange(lower(valid),%s)
        WHERE employment_id=%s AND lower(valid) <= %s
          AND (upper(valid) IS NULL OR upper(valid) > %s)""",
        (ended_on + timedelta(days=1), employee_id, ended_on, ended_on + timedelta(days=1)))
    for account in db.execute("SELECT id FROM hora.account WHERE employment_id=%s AND disabled_at IS NULL",
                              (employee_id,)).fetchall():
        revoke(db, u["company_id"], u["id"], account["id"])
    db.execute("""UPDATE hora.channel_link SET revoked_at=now()
                  WHERE employment_id=%s AND revoked_at IS NULL""", (employee_id,))
    audit(db, u["company_id"], u["id"], "employment.ended", employee_id)
    return {"ended_on": ended_on}


PHONE_KINDS = {"movil": "Móvil", "fijo": "Fijo", "trabajo": "Trabajo", "personal": "Personal"}
MAX_PHONES = 5


def phone_number(value):
    """Número mexicano normalizado a +52 y diez dígitos. Acepta espacios, guiones, paréntesis y 52 o 521."""
    found = re.fullmatch(r"(?:\+?521?)?([2-9][0-9]{9})", re.sub(r"[\s().-]", "", value or ""))
    if not found:
        raise HTTPException(422, "Teléfono no válido. Escribe 10 dígitos, con o sin +52")
    return "+52" + found.group(1)


def add_phone(db, u, employee_id, raw, kind, whatsapp=False):
    co = u["company_id"]
    if employee_id == u["employment_id"]:
        raise HTTPException(403, "Otra persona debe registrar tus teléfonos")
    if kind not in PHONE_KINDS:
        raise HTTPException(422, "Tipo de teléfono no válido")
    if whatsapp and kind == "fijo":
        raise HTTPException(422, "Un teléfono fijo no puede usarse para WhatsApp")
    number = phone_number(raw)
    row = db.execute("SELECT person_id FROM hora.employment WHERE id=%s AND ended_on IS NULL",
                     (employee_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Relación no disponible")
    person = row["person_id"]
    db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", ("phone:" + str(person),))
    token = index(co, "tel:" + number)
    taken = db.execute("""SELECT person_id,whatsapp FROM hora.phone WHERE number_token=%s AND removed_at IS NULL""",
                       (token,)).fetchall()
    if any(t["person_id"] == person for t in taken):
        raise HTTPException(409, "Ese teléfono ya está registrado para esta persona")
    if whatsapp and any(t["whatsapp"] for t in taken):
        raise HTTPException(409, "Ese número de WhatsApp ya está registrado para otra persona")
    if db.execute("SELECT count(*) n FROM hora.phone WHERE person_id=%s AND removed_at IS NULL",
                  (person,)).fetchone()["n"] >= MAX_PHONES:
        raise HTTPException(422, f"Máximo {MAX_PHONES} teléfonos por persona")
    phone = db.execute("""INSERT INTO hora.phone(company_id,person_id,kind,whatsapp,number_ciphertext,number_token,
        last4,actor_ref) VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
        (co, person, kind, whatsapp, cipher().encrypt(number.encode()), token, number[-4:], str(u["id"]))).fetchone()["id"]
    audit(db, co, u["id"], "phone.added", phone)
    return phone


def remove_phone(db, u, phone_id):
    row = db.execute("""SELECT p.person_id,(SELECT e.id FROM hora.employment e WHERE e.person_id=p.person_id
            ORDER BY e.ended_on IS NULL DESC,e.hired_on DESC LIMIT 1) employment_id
        FROM hora.phone p WHERE p.id=%s AND p.removed_at IS NULL""", (phone_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Teléfono no disponible")
    if u["employment_id"] and db.execute("SELECT 1 FROM hora.employment WHERE id=%s AND person_id=%s",
                                         (u["employment_id"], row["person_id"])).fetchone():
        raise HTTPException(403, "Otra persona debe quitar tus teléfonos")
    db.execute("UPDATE hora.phone SET removed_at=clock_timestamp(),removed_by=%s WHERE id=%s AND removed_at IS NULL",
               (str(u["id"]), phone_id))
    audit(db, u["company_id"], u["id"], "phone.removed", phone_id)
    return row["employment_id"]


def phones(db, u, employee_id):
    """Teléfonos vigentes. Número completo para administración, RH y la propia persona; enmascarado para el resto."""
    full = has(u, "admin", "rh") or employee_id == u["employment_id"]
    rows = db.execute("""SELECT p.id,p.kind,p.whatsapp,p.last4,p.number_ciphertext,p.recorded_at FROM hora.phone p
        JOIN hora.employment e ON (e.company_id,e.person_id)=(p.company_id,p.person_id)
        WHERE e.id=%s AND p.removed_at IS NULL ORDER BY p.whatsapp DESC,p.recorded_at""", (employee_id,)).fetchall()
    for r in rows:
        secret = r.pop("number_ciphertext")
        r["number"] = cipher().decrypt(bytes(secret)).decode() if full else "•••• " + r["last4"]
    if full and rows:
        audit(db, u["company_id"], u["id"], "phone.read", employee_id)
    return rows


def check_scope(db, role, site_id, project_id):
    if (role == "supervisor") != bool(site_id or project_id):
        raise HTTPException(422, "Solo el supervisor lleva centro o proyecto, y lo requiere")
    if site_id and not db.execute("SELECT 1 FROM hora.site WHERE id=%s", (site_id,)).fetchone():
        raise HTTPException(404, "Centro no disponible")
    if project_id and not db.execute("SELECT 1 FROM hora.project WHERE id=%s", (project_id,)).fetchone():
        raise HTTPException(404, "Proyecto no disponible")


def invite_account(db, u, data):
    co = u["company_id"]
    check_scope(db, data.role, data.site_id, data.project_id)
    if not db.execute("SELECT id FROM hora.employment WHERE id=%s AND ended_on IS NULL FOR SHARE",
                      (data.employment_id,)).fetchone():
        raise HTTPException(404, "Relación no disponible")
    code = token_urlsafe(32)
    account = db.execute("""INSERT INTO hora.account(company_id,login_ref,employment_id,
        invitation_hash,invitation_until) VALUES (%s,%s,%s,%s,now()+interval '15 minutes')
        RETURNING id""", (co, data.login, data.employment_id, digest(code))).fetchone()["id"]
    db.execute("""INSERT INTO hora.role_grant(company_id,account_id,role_name,valid,site_id,project_id)
        VALUES (%s,%s,%s,tstzrange(now(),NULL),%s,%s)""",
        (co, account, data.role, data.site_id, data.project_id))
    audit(db, co, u["id"], "account.invited", account)
    return {"account_id": account, "code": code}


def add_grant(db, u, account_id, data):
    if account_id == u["id"]:
        raise HTTPException(403, "Otro administrador debe cambiar tus roles")
    check_scope(db, data.role, data.site_id, data.project_id)
    if not db.execute("SELECT 1 FROM hora.account WHERE id=%s AND disabled_at IS NULL FOR SHARE",
                      (account_id,)).fetchone():
        raise HTTPException(404, "Cuenta no disponible")
    if db.execute("""SELECT 1 FROM hora.role_grant WHERE account_id=%s AND role_name=%s
        AND site_id IS NOT DISTINCT FROM %s AND project_id IS NOT DISTINCT FROM %s
        AND valid @> now()""", (account_id, data.role, data.site_id, data.project_id)).fetchone():
        raise HTTPException(409, "La cuenta ya tiene ese rol")
    grant = db.execute("""INSERT INTO hora.role_grant(company_id,account_id,role_name,valid,site_id,project_id)
        VALUES (%s,%s,%s,tstzrange(now(),NULL),%s,%s) RETURNING id""",
        (u["company_id"], account_id, data.role, data.site_id, data.project_id)).fetchone()["id"]
    audit(db, u["company_id"], u["id"], "grant.added", grant)
    return {"grant_id": grant}


def revoke_grant(db, u, grant_id):
    row = db.execute("""UPDATE hora.role_grant SET valid=tstzrange(lower(valid),now())
        WHERE id=%s AND account_id<>%s AND valid @> now() AND lower(valid) < now()
        RETURNING id""", (grant_id, u["id"])).fetchone()
    if not row:
        raise HTTPException(404, "Rol no disponible")
    audit(db, u["company_id"], u["id"], "grant.revoked", grant_id)
    return {"revoked": True}


def revoke(db, co, actor, account):
    db.execute("""UPDATE hora.account SET disabled_at=now(),invitation_hash=NULL,
        invitation_until=NULL WHERE id=%s""", (account,))
    db.execute("UPDATE hora.session SET revoked_at=now() WHERE account_id=%s AND revoked_at IS NULL",
               (account,))
    audit(db, co, actor, "account.disabled", account)


def disable_account(db, u, account_id):
    if account_id == u["id"] or not db.execute(
            "SELECT id FROM hora.account WHERE id=%s AND disabled_at IS NULL", (account_id,)).fetchone():
        raise HTTPException(404, "Cuenta no disponible")
    revoke(db, u["company_id"], u["id"], account_id)
    return {"disabled": True}


def unlock_account(db, u, account_id):
    """Administración reactiva el acceso tras el bloqueo por intentos fallidos."""
    if account_id == u["id"]:
        raise HTTPException(404, "Cuenta no disponible")
    row = db.execute("""UPDATE hora.account SET failures=0, blocked_until=NULL, otp_step=0
        WHERE id=%s AND disabled_at IS NULL AND blocked_until > now()
        RETURNING id""", (account_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Cuenta no bloqueada")
    audit(db, u["company_id"], u["id"], "account.unlocked", account_id)
    return {"unlocked": True}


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
    audit(db, u["company_id"], u["id"], "session.closed", u["session_id"])
    return {"revoked": True}


@router.get("/me")
def me(ctx=Depends(current)):
    return ctx[1]


@router.get("/company")
def company(ctx=Depends(current)):
    db, u = ctx
    return db.execute("SELECT id,legal_name,rfc,employer_number,code,timezone FROM hora.company WHERE id=%s",
                      (u["company_id"],)).fetchone()


@router.post("/employees", status_code=201)
def hire(data: Employee, ctx=Depends(directory_admin)):
    return {"employment_id": hire_employee(*ctx, data)}


read_access = allowed("admin", "rh", "supervisor", "empleado", "auditor")


@router.get("/employees")
def directory(limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0), ctx=Depends(read_access)):
    return employees(*ctx, None, limit, offset)


@router.get("/employees/{employee_id}")
def employee(employee_id: UUID, ctx=Depends(read_access)):
    rows = employees(*ctx, employee_id, 1, 0)
    if not rows:
        raise HTTPException(404, "Registro no disponible")
    return rows[0]


@router.post("/invitations", status_code=201)
def invite(data: Invitation, ctx=Depends(allowed("admin"))):
    return invite_account(*ctx, data)


@router.post("/accounts/{account_id}/grants", status_code=201)
def grant(account_id: UUID, data: Grant, ctx=Depends(allowed("admin"))):
    return add_grant(*ctx, account_id, data)


@router.post("/grants/{grant_id}/revoke")
def ungrant(grant_id: UUID, ctx=Depends(allowed("admin"))):
    return revoke_grant(*ctx, grant_id)


@router.post("/accounts/{account_id}/disable")
def disable(account_id: UUID, ctx=Depends(allowed("admin"))):
    return disable_account(*ctx, account_id)


@router.post("/employees/{employee_id}/end")
def terminate(employee_id: UUID, data: Ending, ctx=Depends(directory_admin)):
    return end_employment(*ctx, employee_id, data.ended_on, data.reason)


class PrivacyRequest(Form):
    kind: Literal["acceso", "rectificacion", "cancelacion", "oposicion"]


class Resolution(Form):
    decision_ref: Text


def open_privacy(db, u, kind):
    if not u["employment_id"]:
        raise HTTPException(403, "Se requiere una relación laboral")
    row = db.execute("""INSERT INTO hora.privacy_request(company_id,employment_id,kind)
        VALUES (%s,%s,%s) RETURNING id,requested_at""",
        (u["company_id"], u["employment_id"], kind)).fetchone()
    audit(db, u["company_id"], u["id"], "privacy.requested", row["id"])
    return row


def privacy_requests(db, u, offset=0):
    rows = db.execute("""SELECT r.id,r.employment_id,p.name,r.kind,r.requested_at,r.resolved_at,r.decision_ref
        FROM hora.privacy_request r
        JOIN hora.employment e ON (e.company_id,e.id)=(r.company_id,r.employment_id)
        JOIN hora.person p ON (p.company_id,p.id)=(e.company_id,e.person_id)
        WHERE %s OR r.employment_id=%s
        ORDER BY r.requested_at,r.id LIMIT 50 OFFSET %s""",
        (has(u, "admin", "rh"), u["employment_id"], offset)).fetchall()
    audit(db, u["company_id"], u["id"], "privacy.read", "page")
    return rows


def resolve_request(db, u, request_id, decision_ref):
    row = db.execute("""UPDATE hora.privacy_request SET decision_ref=%s,resolved_at=now()
        WHERE id=%s AND resolved_at IS NULL AND employment_id IS DISTINCT FROM %s
        RETURNING id,resolved_at""", (decision_ref, request_id, u["employment_id"])).fetchone()
    if not row:
        raise HTTPException(404, "Solicitud no disponible")
    audit(db, u["company_id"], u["id"], "privacy.resolved", request_id)
    return row


@router.post("/privacy/requests", status_code=201)
def request_privacy(data: PrivacyRequest, ctx=Depends(current)):
    return open_privacy(*ctx, data.kind)


@router.get("/privacy/requests")
def list_privacy(offset: int = Query(0, ge=0), ctx=Depends(current)):
    return [{k: v for k, v in row.items() if k in ("id", "employment_id", "kind", "requested_at", "resolved_at")}
            for row in privacy_requests(*ctx, offset)]


@router.post("/privacy/requests/{request_id}/resolve")
def resolve_privacy(request_id: UUID, data: Resolution, ctx=Depends(directory_admin)):
    return resolve_request(*ctx, request_id, data.decision_ref)
