"""Plataforma web administrativa con Jinja2 y HTMX. Sin lógica de negocio propia."""
import csv
from datetime import date, time, timedelta
from hashlib import sha256
import hmac
import io
import os
from pathlib import Path
import re
from urllib.parse import quote
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError
import psycopg

from . import catalog, leave, territory, workday
from .directory import (PHONE_KINDS, Activate, Employee, Grant, Invitation, Login, add_grant, add_phone,
                        disable_account, employees, end_employment, hire_employee, invite_account, open_privacy,
                        phones, privacy_requests, remove_phone, resolve_request, revoke_grant, unlock_account)
from .security import audit, authenticate, burn_verification, company_by_code, has, session_scope, unauthorized

router = APIRouter(include_in_schema=False)
templates = Jinja2Templates(directory=Path(__file__).parent / "templates")
SECURE = os.environ.get("WEB_COOKIE_SECURE", "1") != "0"
COOKIE = "__Host-hora" if SECURE else "hora"
REMEMBER = COOKIE + "-recordar"
REMEMBER_DAYS = 180
CODE_RE = r"[a-z0-9][a-z0-9-]{2,31}"
LOGIN_RE = r"[a-z0-9._@+-]{3,80}"
SAFE = ("GET", "HEAD")
IMPORT_PATH = "/empleados/importar"
IMPORT_COLUMNS = ["nombre", "curp", "puesto", "fecha_ingreso", "version_aviso",
                  "fecha_entrega_aviso", "referencia_evidencia"]
IMPORT_FIELDS = dict(zip(IMPORT_COLUMNS, ["name", "curp", "position", "hired_on", "notice_version",
                                          "delivered_on", "evidence_ref"]))
LABELS = {"name": "nombre", "curp": "CURP", "position": "puesto", "hired_on": "fecha de ingreso",
          "notice_version": "versión del aviso", "delivered_on": "fecha de entrega del aviso",
          "evidence_ref": "referencia de evidencia", "login": "usuario", "role": "rol",
          "password": "contraseña", "otp": "código", "code": "código de invitación"}
ROLES = {"admin": "Administración", "rh": "Recursos humanos", "supervisor": "Supervisión",
         "auditor": "Auditoría", "empleado": "Empleado"}
NOTICES = {"alta": "Empleado registrado", "baja": "Baja registrada", "asignada": "Asignación registrada",
           "cerrada": "Asignación cerrada", "cliente": "Cliente registrado", "centro": "Centro registrado",
           "proyecto": "Proyecto registrado", "horario": "Horario registrado",
           "version": "Nueva versión del horario registrada", "rol": "Rol agregado", "revocado": "Rol revocado",
           "deshabilitada": "Cuenta deshabilitada", "reactivada": "Cuenta reactivada por administración",
           "solicitud": "Solicitud registrada",
           "resuelta": "Solicitud resuelta", "autorizada": "Autorización registrada",
           "turno": "Turno programado", "turno_cancelado": "Turno cancelado", "telefono": "Teléfono registrado",
           "telefono_quitado": "Teléfono quitado", "ausencia": "Solicitud enviada a Recursos humanos",
           "ausencia_cancelada": "Solicitud cancelada", "decidida": "Decisión registrada",
           "festivo": "Día de descanso registrado", "festivo_quitado": "Día de descanso quitado",
           "geocerca": "Geocerca publicada", **workday.DONE}
MONTHS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
          "noviembre", "diciembre"]
KINDS = {"acceso": "Acceso", "rectificacion": "Rectificación", "cancelacion": "Cancelación",
         "oposicion": "Oposición"}


def hours(minutes):
    return f"{minutes // 60} h" + (f" {minutes % 60} min" if minutes % 60 else "")


def day_label(value):
    return value.strftime("%d/%m/%Y") if value else ""


def duration(seconds):
    minutes = round((seconds or 0) / 60)
    if minutes < 60:
        return f"{minutes} min"
    return f"{minutes // 60} h" + (f" {minutes % 60:02d} min" if minutes % 60 else "")


def clock(seconds):
    minutes = round((seconds or 0) / 60)
    return f"{minutes // 60}:{minutes % 60:02d}"


def local_time(value, zone, pattern="%H:%M"):
    return value.astimezone(ZoneInfo(zone)).strftime(pattern) if value else ""


STATIC = Path(__file__).parent / "static"
ASSETS = {f.name: f"/static/{f.name}?v={sha256(f.read_bytes()).hexdigest()[:12]}" for f in STATIC.iterdir()}
templates.env.globals.update(ASSETS=ASSETS, ROLES=ROLES, SITE_KINDS=catalog.SITE_KINDS, MODALITIES=catalog.MODALITIES,
                             WEEKDAYS=catalog.WEEKDAYS, ZONES=catalog.ZONES, KINDS=KINDS,
                             DAY_TYPES=workday.DAY_TYPES, OVERTIME=workday.OVERTIME, PLANNING=workday.PLANNING,
                             AUTH_KINDS=workday.AUTH_KINDS, PHONE_KINDS=PHONE_KINDS, auth_status=workday.auth_status,
                             LEAVE_KINDS=leave.LEAVE_KINDS, LEAVE_STATUS=leave.STATUS,
                             HOLIDAY_KINDS=leave.HOLIDAY_KINDS, VALIDATIONS=territory.VALIDATIONS,
                             MONTHS=MONTHS, timedelta=timedelta)
templates.env.filters.update(hours=hours, fecha=day_label, dur=duration, hm=clock, local=local_time)


async def posted(request: Request):
    if request.method in SAFE:
        return {}
    return await request.form(max_files=1, max_fields=120)


def web_user(request: Request, form=Depends(posted)):
    token = request.cookies.get(COOKIE)
    if not token:
        raise unauthorized()
    with session_scope(token) as (db, u):
        u["csrf"] = hmac.new(token.encode(), b"csrf", sha256).hexdigest()
        if request.method not in SAFE:
            sent = request.headers.get("x-csrf-token") or form.get("csrf") or ""
            if not hmac.compare_digest(str(sent), u["csrf"]):
                raise HTTPException(403, "El formulario venció. Recarga la página e inténtalo de nuevo")
        yield db, u


def need(u, *roles):
    if not has(u, *roles):
        raise HTTPException(403, "No tienes permiso para esta sección")


def page(request, name, u=None, status=200, **context):
    notice = NOTICES.get(request.query_params.get("ok", ""))
    return templates.TemplateResponse(request, name, {"u": u, "notice": notice, **context}, status_code=status)


def back(path, notice):
    return RedirectResponse(f"{path}?ok={notice}", 303)


def attempt(db, action):
    """Aplica la operación en un punto de guardado. Devuelve (resultado, error legible)."""
    try:
        with db.transaction():
            return action(), None
    except HTTPException as error:
        return None, error.detail
    except ValidationError as error:
        return None, invalid(error)
    except psycopg.IntegrityError:
        return None, "Conflicto de datos: el registro ya existe o hace referencia a datos no disponibles"


def invalid(error):
    fields = sorted({LABELS.get(str(e["loc"][0]), str(e["loc"][0])) for e in error.errors() if e["loc"]})
    return "Revisa: " + ", ".join(fields) if fields else "Datos inválidos"


def uuid_field(form, name, required=False):
    value = (form.get(name) or "").strip()
    if not value:
        if required:
            raise HTTPException(422, "Falta seleccionar un elemento")
        return None
    try:
        return UUID(value)
    except ValueError:
        raise HTTPException(422, "Selección no válida") from None


def uuid_list(form, name):
    try:
        return [UUID(value) for value in form.getlist(name)]
    except ValueError:
        raise HTTPException(422, "Selección no válida") from None


def date_field(form, name, required=True):
    value = (form.get(name) or "").strip()
    if not value and not required:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise HTTPException(422, "Fecha no válida, usa AAAA-MM-DD") from None


def float_field(form, name):
    value = (form.get(name) or "").strip()
    if not value:
        return None
    try:
        return float(value)
    except ValueError:
        raise HTTPException(422, f"{name}: número no válido") from None


# Acceso


def remembered(request):
    code, _, login = (request.cookies.get(REMEMBER) or "").partition("|")
    if re.fullmatch(CODE_RE, code) and re.fullmatch(LOGIN_RE, login):
        return code, login
    return None


@router.get("/entrar")
def login_page(request: Request, cambiar: bool = False):
    saved = None if cambiar else remembered(request)
    response = page(request, "login.html", saved=saved)
    if cambiar:
        response.delete_cookie(REMEMBER, path="/", secure=SECURE, httponly=True, samesite="lax")
    return response


@router.post("/entrar")
def login_submit(request: Request, form=Depends(posted)):
    code = (form.get("empresa") or "").strip().lower()
    login = (form.get("usuario") or "").strip().lower()
    try:
        data = Login(company_id=UUID(int=0), login=login,
                     password=form.get("password") or "", otp=(form.get("otp") or "").strip())
        company = company_by_code(code) if re.fullmatch(CODE_RE, code) else None
        if not company:
            burn_verification()
            raise unauthorized()
        token = authenticate(data.model_copy(update={"company_id": company}))["access_token"]
    except (HTTPException, ValidationError) as error:
        busy = getattr(error, "status_code", 401) == 429
        saved = remembered(request)
        detail = getattr(error, "detail", None)
        if busy and isinstance(detail, str):
            message = detail
        elif busy:
            message = "Demasiados intentos. Espera unos minutos"
        else:
            message = "Datos de acceso incorrectos"
        return page(request, "login.html", status=429 if busy else 401, empresa=code, usuario=login,
                    saved=saved if saved == (code, login) else None, error=message)
    response = RedirectResponse("/", 303)
    response.set_cookie(COOKIE, token, max_age=28800, httponly=True, secure=SECURE, samesite="strict", path="/")
    if form.get("recordar") and re.fullmatch(LOGIN_RE, login):
        response.set_cookie(REMEMBER, f"{code}|{login}", max_age=REMEMBER_DAYS * 86400, httponly=True,
                            secure=SECURE, samesite="lax", path="/")
    else:
        response.delete_cookie(REMEMBER, path="/", secure=SECURE, httponly=True, samesite="lax")
    return response


@router.post("/salir")
def logout(ctx=Depends(web_user)):
    db, u = ctx
    db.execute("UPDATE hora.session SET revoked_at=now() WHERE id=%s", (u["session_id"],))
    audit(db, u["company_id"], u["id"], "session.closed", u["session_id"])
    response = RedirectResponse("/entrar", 303)
    response.delete_cookie(COOKIE, path="/", secure=SECURE, httponly=True, samesite="strict")
    return response


@router.get("/activar")
def activate_page(request: Request):
    return page(request, "activate.html")


@router.post("/activar")
def activate_submit(request: Request, form=Depends(posted)):
    code = (form.get("empresa") or "").strip().lower()
    login = (form.get("usuario") or "").strip().lower()
    fail = dict(status=401, empresa=code, usuario=login)
    if (form.get("password") or "") != (form.get("password2") or ""):
        return page(request, "activate.html", error="Las contraseñas no coinciden", **{**fail, "status": 422})
    try:
        data = Activate(company_id=UUID(int=0), login=login, password=form.get("password") or "",
                        code=(form.get("codigo") or "").strip())
        company = company_by_code(code) if re.fullmatch(CODE_RE, code) else None
        if not company:
            burn_verification()
            raise unauthorized()
        result = authenticate(data.model_copy(update={"company_id": company}), activate=True)
    except ValidationError as error:
        return page(request, "activate.html", error=invalid(error) + ". La contraseña requiere de 15 a 128 caracteres",
                    **{**fail, "status": 422})
    except HTTPException:
        return page(request, "activate.html", error="Invitación no válida o vencida", **fail)
    uri = f"otpauth://totp/HORA:{quote(login)}?secret={result['totp_secret']}&issuer=HORA&digits=6&period=30"
    return page(request, "activate.html", secret=result["totp_secret"], uri=uri)


# Tablero y consulta propia


@router.get("/")
def home(request: Request, ctx=Depends(web_user)):
    db, u = ctx
    if not has(u, "admin", "rh", "auditor", "supervisor"):
        return RedirectResponse("/mi", 303)
    stats = team = None
    if has(u, "admin", "rh", "auditor"):
        stats = db.execute("""SELECT
            (SELECT count(*) FROM hora.employment WHERE ended_on IS NULL) active,
            (SELECT count(*) FROM hora.employment e WHERE ended_on IS NULL AND EXISTS (SELECT FROM hora.assignment a
                WHERE (a.company_id,a.employment_id)=(e.company_id,e.id) AND a.valid @> %(d)s::date)) assigned,
            (SELECT count(*) FROM hora.site) sites, (SELECT count(*) FROM hora.project) projects,
            (SELECT count(*) FROM hora.schedule) schedules,
            (SELECT count(*) FROM hora.account WHERE disabled_at IS NULL AND password_hash IS NOT NULL) accounts,
            (SELECT count(*) FROM hora.privacy_request WHERE resolved_at IS NULL) arco,
            (SELECT count(*) FROM hora.leave_request r WHERE NOT EXISTS (SELECT FROM hora.leave_decision d
                WHERE (d.company_id,d.request_id)=(r.company_id,r.id))) leave""",
            {"d": u["today"]}).fetchone()
    else:
        team = employees(db, u, limit=100, status="activos")
    week = workday.week_start(u["today"])
    spatial = territory.review_marks(db, u, week)[:20]
    return page(request, "home.html", u, stats=stats, team=team, alerts=workday.alerts(db, u, u["today"]),
                spatial=spatial)


def mine_page(request, db, u, status=200, **extra):
    me = assigned = shift = summary = None
    active, recent, plan = [], [], []
    if u["employment_id"]:
        rows = employees(db, u, u["employment_id"], 1)
        me = rows[0] if rows else None
        assigned = catalog.assignments(db, u, u["employment_id"])
        extra.setdefault("own_phones", phones(db, u, u["employment_id"]))
        active = workday.active_assignments(db, u["employment_id"], u["today"])
        shift = workday.open_shift(db, u["employment_id"])
        recent = workday.shifts(db, u, workday.week_start(u["today"]), [u["employment_id"]]) if me else []
        summary = workday.week_summary(db, u["employment_id"], u["today"]) if me else None
        plan = workday.planned(db, u["employment_id"], u["today"])
        if me:
            extra.update(balance=leave.balance(db, u["employment_id"], u["today"]),
                         own_leave=leave.requests(db, u, [u["employment_id"]]),
                         upcoming=leave.holidays(db, u["today"], u["today"] + timedelta(days=120))[:3])
    return page(request, "me.html", u, status, me=me, assigned=assigned, active=active, shift=shift,
                recent=recent, summary=summary, plan=plan, op=workday.operation(), **extra)


@router.get("/mi")
def mine(request: Request, ctx=Depends(web_user)):
    return mine_page(request, *ctx)


@router.post("/marcar")
def mark(request: Request, form=Depends(posted), ctx=Depends(web_user)):
    db, u = ctx
    action = form.get("accion")
    if not u["employment_id"]:
        raise HTTPException(403, "Tu cuenta no está vinculada a una relación laboral")
    _, error = attempt(db, lambda: workday.record_mark(
        db, u, u["employment_id"], action, workday.as_uuid(form.get("op")), uuid_field(form, "asignacion"),
        lon=float_field(form, "lon"), lat=float_field(form, "lat"), accuracy_m=float_field(form, "precision")))
    if error:
        return mine_page(request, db, u, 409, error=error)
    return back("/mi", action)


# Jornadas, horas extra y rol de turnos


def scoped_people(db, u):
    return employees(db, u, limit=500, status="activos")


@router.get("/jornadas")
def shifts_page(request: Request, semana: str = "", empleado: UUID | None = None, ctx=Depends(web_user)):
    db, u = ctx
    need(u, "admin", "rh", "auditor", "supervisor")
    week = workday.parse_week(semana, u["today"])
    ids = [empleado] if empleado else None
    return page(request, "shifts.html", u, week=week, rows=workday.shifts(db, u, week, ids),
                open=workday.open_shifts(db, u, ids), people=scoped_people(db, u), empleado=empleado,
                limits=workday.week_limits(workday.policies(db), week))


def overtime_page(request, db, u, semana="", status=200, **extra):
    week = workday.parse_week(semana, u["today"])
    rows = [r for r in workday.shifts(db, u, week) if r["extra_seconds"]]
    return page(request, "overtime.html", u, status, week=week, rows=rows,
                grants=workday.authorizations(db, u, week), people=scoped_people(db, u),
                limits=workday.week_limits(workday.policies(db), week), **extra)


@router.get("/horas-extra")
def overtime(request: Request, semana: str = "", ctx=Depends(web_user)):
    db, u = ctx
    need(u, "admin", "rh", "auditor", "supervisor")
    return overtime_page(request, db, u, semana)


@router.post("/horas-extra")
def overtime_authorize(request: Request, form=Depends(posted), ctx=Depends(web_user)):
    db, u = ctx
    need(u, "admin", "supervisor")

    def submit():
        try:
            minutes = round(float((form.get("horas") or "0").replace(",", ".")) * 60)
        except ValueError:
            raise HTTPException(422, "Horas no válidas") from None
        return workday.authorize(db, u, uuid_field(form, "empleado", True), date_field(form, "fecha"), minutes,
                                 form.get("tipo"), catalog.clean(form.get("motivo"), "Motivo", 300))
    _, error = attempt(db, submit)
    if error:
        return overtime_page(request, db, u, form.get("fecha") or "", 422, error=error)
    return back("/horas-extra", "autorizada")


def roster_page(request, db, u, semana="", status=200, **extra):
    week = workday.parse_week(semana, u["today"])
    return page(request, "roster.html", u, status, week=week, rows=workday.roster(db, u, week),
                people=scoped_people(db, u), days=[week + timedelta(days=i) for i in range(7)], **extra)


@router.get("/rol")
def roster(request: Request, semana: str = "", ctx=Depends(web_user)):
    db, u = ctx
    need(u, "admin", "rh", "supervisor")
    return roster_page(request, db, u, semana)


@router.post("/rol")
def roster_add(request: Request, form=Depends(posted), ctx=Depends(web_user)):
    db, u = ctx
    need(u, "admin", "rh", "supervisor")

    def submit():
        try:
            start, end = time.fromisoformat(form.get("entrada", "")), time.fromisoformat(form.get("salida", ""))
            pause = int(form.get("pausa") or 0)
        except ValueError:
            raise HTTPException(422, "Revisa entrada, salida y pausa") from None
        return workday.add_roster(db, u, uuid_field(form, "empleado", True), date_field(form, "fecha"),
                                  start, end, pause)
    _, error = attempt(db, submit)
    if error:
        return roster_page(request, db, u, form.get("fecha") or "", 422, error=error)
    return RedirectResponse(f"/rol?semana={form.get('fecha')}&ok=turno", 303)


@router.post("/rol/{roster_id}/cancelar")
def roster_cancel(request: Request, roster_id: UUID, form=Depends(posted), ctx=Depends(web_user)):
    db, u = ctx
    need(u, "admin", "rh", "supervisor")
    _, error = attempt(db, lambda: workday.cancel_roster(db, u, roster_id))
    if error:
        return roster_page(request, db, u, form.get("semana") or "", 422, error=error)
    return RedirectResponse(f"/rol?semana={form.get('semana') or ''}&ok=turno_cancelado", 303)


# Vacaciones, permisos y días de descanso obligatorio


def parse_month(value, today):
    try:
        return date.fromisoformat((value or "") + "-01")
    except ValueError:
        return today.replace(day=1)


def absences_page(request, db, u, mes="", status=200, **extra):
    month = parse_month(mes, u["today"])
    end = (month + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    return page(request, "absences.html", u, status, month=month,
                pending=leave.requests(db, u, status="pendiente"), rows=leave.requests(db, u, first=month, last=end),
                overdue=leave.overdue(db, u, u["today"]) if has(u, "admin", "rh", "auditor") else None,
                holidays=leave.holidays(db, date(month.year, 1, 1), date(month.year, 12, 31)),
                manage=has(u, "admin", "rh"), **extra)


@router.get("/ausencias")
def absences(request: Request, mes: str = "", ctx=Depends(web_user)):
    db, u = ctx
    need(u, "admin", "rh", "auditor", "supervisor")
    return absences_page(request, db, u, mes)


@router.post("/ausencias/{request_id}/decidir")
def absence_decide(request: Request, request_id: UUID, form=Depends(posted), ctx=Depends(web_user)):
    db, u = ctx
    need(u, "rh")
    note = (form.get("nota") or "").strip()[:300] or None
    _, error = attempt(db, lambda: leave.decide(db, u, request_id, form.get("decision"), note))
    if error:
        return absences_page(request, db, u, status=422, error=error)
    return back("/ausencias", "decidida")


@router.post("/festivos")
def holiday_add(request: Request, form=Depends(posted), ctx=Depends(web_user)):
    db, u = ctx
    need(u, "admin", "rh")
    _, error = attempt(db, lambda: leave.add_holiday(db, u, date_field(form, "fecha"), form.get("tipo"),
                                                     catalog.clean(form.get("nombre"), "Nombre", 120)))
    if error:
        return absences_page(request, db, u, (form.get("fecha") or "")[:7], 422, error=error)
    return RedirectResponse(f"/ausencias?mes={(form.get('fecha') or '')[:7]}&ok=festivo", 303)


@router.post("/festivos/{holiday_id}/quitar")
def holiday_remove(request: Request, holiday_id: UUID, form=Depends(posted), ctx=Depends(web_user)):
    db, u = ctx
    need(u, "admin", "rh")
    day, error = attempt(db, lambda: leave.remove_holiday(db, u, holiday_id))
    if error:
        return absences_page(request, db, u, status=422, error=error)
    return RedirectResponse(f"/ausencias?mes={day:%Y-%m}&ok=festivo_quitado", 303)


@router.post("/mi/ausencias")
def leave_request(request: Request, form=Depends(posted), ctx=Depends(web_user)):
    db, u = ctx
    draft = {k: (form.get(k) or "").strip()[:300] for k in ("tipo", "desde", "hasta", "motivo")}
    _, error = attempt(db, lambda: leave.request_leave(db, u, draft["tipo"], date_field(form, "desde"),
                                                       date_field(form, "hasta"), draft["motivo"] or None))
    if error:
        return mine_page(request, db, u, 422, error=error, leave_error=True, draft=draft)
    return RedirectResponse("/mi?ok=ausencia#ausencias", 303)


@router.post("/mi/ausencias/{request_id}/cancelar")
def leave_cancel(request: Request, request_id: UUID, form=Depends(posted), ctx=Depends(web_user)):
    db, u = ctx
    _, error = attempt(db, lambda: leave.decide(db, u, request_id, "cancelada"))
    if error:
        return mine_page(request, db, u, 422, error=error)
    return RedirectResponse("/mi?ok=ausencia_cancelada#ausencias", 303)


# Empleados


def employee_list(request, db, u, q="", estado="activos", pagina=0, status=200, **extra):
    rows = employees(db, u, limit=51, offset=pagina * 50, search=q[:80] or None,
                     status=estado if estado in ("activos", "bajas") else None)
    return page(request, "employees.html", u, status, rows=rows[:50], more=len(rows) > 50, q=q,
                estado=estado, pagina=pagina, **extra)


@router.get("/empleados")
def employees_page(request: Request, q: str = "", estado: str = "activos",
                   pagina: int = Query(0, ge=0, le=10000), ctx=Depends(web_user)):
    db, u = ctx
    need(u, "admin", "rh", "auditor", "supervisor")
    return employee_list(request, db, u, q, estado, pagina)


@router.post("/empleados")
def employee_create(request: Request, form=Depends(posted), ctx=Depends(web_user)):
    db, u = ctx
    need(u, "admin", "rh")
    fields = {k: (form.get(k) or "").strip() for k in IMPORT_FIELDS.values()}
    fields["curp"] = fields["curp"].upper()
    created, error = attempt(db, lambda: hire_employee(db, u, Employee(**fields)))
    if error:
        fields.pop("curp")
        return employee_list(request, db, u, status=422, error=error, draft=fields)
    return back(f"/empleados/{created}", "alta")


def employee_detail(request, db, u, employee_id, status=200, **extra):
    rows = employees(db, u, employee_id, 1)
    if not rows:
        raise HTTPException(404, "Empleado no disponible")
    options = {}
    if has(u, "admin", "rh"):
        options = dict(sites=catalog.sites(db), projects=catalog.projects(db), schedules=catalog.schedules(db))
    return page(request, "employee.html", u, status, e=rows[0], phones=phones(db, u, employee_id),
                assigned=catalog.assignments(db, u, employee_id), balance=leave.balance(db, employee_id, u["today"]),
                leave_rows=leave.requests(db, u, [employee_id]), **options, **extra)


@router.get("/empleados/plantilla.csv")
def import_template(ctx=Depends(web_user)):
    need(ctx[1], "admin", "rh")
    return Response(",".join(IMPORT_COLUMNS) + "\r\n", media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="plantilla_empleados.csv"'})


@router.get(IMPORT_PATH)
def import_page(request: Request, ctx=Depends(web_user)):
    need(ctx[1], "admin", "rh")
    return page(request, "import.html", ctx[1], columns=IMPORT_COLUMNS)


@router.post(IMPORT_PATH)
def import_submit(request: Request, form=Depends(posted), ctx=Depends(web_user)):
    db, u = ctx
    need(u, "admin", "rh")
    store = form.get("modo") == "importar"
    upload = form.get("archivo")
    errors, ok, seen = [], 0, set()
    try:
        text = upload.file.read(600_001).decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(text, newline=""))
        if reader.fieldnames != IMPORT_COLUMNS:
            raise ValueError
        rows = list(reader)
    except (AttributeError, UnicodeDecodeError, ValueError, csv.Error):
        return page(request, "import.html", u, 422, columns=IMPORT_COLUMNS,
                    error="El archivo debe ser CSV en UTF-8 con los encabezados de la plantilla, en ese orden")
    if not rows or len(rows) > 1000:
        return page(request, "import.html", u, 422, columns=IMPORT_COLUMNS, error="El archivo debe tener de 1 a 1000 filas")
    for line, row in enumerate(rows, 2):
        if None in row or any(v is None for v in row.values()):
            errors.append((line, "Número de columnas distinto al encabezado"))
            continue
        fields = {IMPORT_FIELDS[k]: (v or "").strip() for k, v in row.items()}
        fields["curp"] = fields["curp"].upper()
        try:
            data = Employee(**fields)
        except ValidationError as error:
            errors.append((line, invalid(error)))
            continue
        if max(data.hired_on, data.delivered_on) > u["today"]:
            errors.append((line, "Las fechas de ingreso y de aviso no pueden ser futuras"))
            continue
        if data.curp in seen:
            errors.append((line, "CURP repetida dentro del archivo"))
            continue
        seen.add(data.curp)
        if store:
            _, error = attempt(db, lambda: hire_employee(db, u, data))
            if error:
                errors.append((line, error))
                continue
        ok += 1
    if store:
        audit(db, u["company_id"], u["id"], "employment.imported", f"{ok}/{len(rows)}")
    return page(request, "import.html", u, columns=IMPORT_COLUMNS, result=dict(
        stored=store, ok=ok, total=len(rows), errors=errors))


@router.get("/empleados/{employee_id}")
def employee_page(request: Request, employee_id: UUID, ctx=Depends(web_user)):
    db, u = ctx
    need(u, "admin", "rh", "auditor", "supervisor")
    return employee_detail(request, db, u, employee_id)


@router.post("/empleados/{employee_id}/baja")
def employee_end(request: Request, employee_id: UUID, form=Depends(posted), ctx=Depends(web_user)):
    db, u = ctx
    need(u, "admin", "rh")
    _, error = attempt(db, lambda: end_employment(
        db, u, employee_id, date_field(form, "fecha"), catalog.clean(form.get("motivo"), "Motivo de la baja", 300)))
    if error:
        return employee_detail(request, db, u, employee_id, 422, error=error)
    return back(f"/empleados/{employee_id}", "baja")


@router.post("/empleados/{employee_id}/asignaciones")
def assignment_create(request: Request, employee_id: UUID, form=Depends(posted), ctx=Depends(web_user)):
    db, u = ctx
    need(u, "admin", "rh")
    _, error = attempt(db, lambda: catalog.create_assignment(
        db, u, employee_id, uuid_field(form, "centro"), uuid_field(form, "proyecto"), form.get("modalidad"),
        uuid_field(form, "horario"), date_field(form, "desde"), date_field(form, "hasta", False),
        form.get("planificacion") or "horario"))
    if error:
        return employee_detail(request, db, u, employee_id, 422, error=error)
    return back(f"/empleados/{employee_id}", "asignada")


@router.post("/empleados/{employee_id}/telefonos")
def phone_add(request: Request, employee_id: UUID, form=Depends(posted), ctx=Depends(web_user)):
    db, u = ctx
    need(u, "admin", "rh")
    _, error = attempt(db, lambda: add_phone(db, u, employee_id, form.get("numero"), form.get("tipo"),
                                             form.get("whatsapp") == "1"))
    if error:
        return employee_detail(request, db, u, employee_id, 422, error=error)
    return back(f"/empleados/{employee_id}", "telefono")


@router.post("/telefonos/{phone_id}/quitar")
def phone_remove(request: Request, phone_id: UUID, form=Depends(posted), ctx=Depends(web_user)):
    db, u = ctx
    need(u, "admin", "rh")
    employee_id, error = attempt(db, lambda: remove_phone(db, u, phone_id))
    if error:
        raise HTTPException(422, error)
    return back(f"/empleados/{employee_id}", "telefono_quitado")


@router.post("/asignaciones/{assignment_id}/terminar")
def assignment_end(request: Request, assignment_id: UUID, form=Depends(posted), ctx=Depends(web_user)):
    db, u = ctx
    need(u, "admin", "rh")
    employee_id, error = attempt(db, lambda: catalog.end_assignment(db, u, assignment_id, date_field(form, "ultimo")))
    if error:
        raise HTTPException(422, error)
    return back(f"/empleados/{employee_id}", "cerrada")


# Usuarios y roles


def users_page(request, db, u, status=200, **extra):
    accounts = db.execute("""SELECT a.id,a.login_ref,a.disabled_at,a.invitation_until>now() pending,
            a.password_hash IS NOT NULL activated,a.failures,a.blocked_until > now() locked,p.name,
            coalesce(json_agg(json_build_object('id',g.id,'role',g.role_name,'site',s.name,'project',pr.name)
                ORDER BY g.role_name) FILTER (WHERE g.id IS NOT NULL),'[]') grants
        FROM hora.account a
        LEFT JOIN hora.employment e ON (e.company_id,e.id)=(a.company_id,a.employment_id)
        LEFT JOIN hora.person p ON (p.company_id,p.id)=(e.company_id,e.person_id)
        LEFT JOIN hora.role_grant g ON (g.company_id,g.account_id)=(a.company_id,a.id) AND g.valid @> now()
        LEFT JOIN hora.site s ON (s.company_id,s.id)=(g.company_id,g.site_id)
        LEFT JOIN hora.project pr ON (pr.company_id,pr.id)=(g.company_id,g.project_id)
        GROUP BY a.company_id,a.id,p.name
        ORDER BY a.disabled_at IS NOT NULL, (a.blocked_until > now()) DESC NULLS LAST, a.login_ref""").fetchall()
    return page(request, "users.html", u, status, accounts=accounts,
                people=employees(db, u, limit=500, status="activos"),
                sites=catalog.sites(db), projects=catalog.projects(db), **extra)


def grant_fields(form):
    return dict(role=form.get("rol"), site_id=uuid_field(form, "centro"), project_id=uuid_field(form, "proyecto"))


@router.get("/usuarios")
def users(request: Request, ctx=Depends(web_user)):
    need(ctx[1], "admin")
    return users_page(request, *ctx)


@router.post("/usuarios")
def user_invite(request: Request, form=Depends(posted), ctx=Depends(web_user)):
    db, u = ctx
    need(u, "admin")
    result, error = attempt(db, lambda: invite_account(db, u, Invitation(
        login=(form.get("usuario") or "").strip().lower(), employment_id=uuid_field(form, "empleado", True),
        **grant_fields(form))))
    if error:
        return users_page(request, db, u, 422, error=error)
    return users_page(request, db, u, invitation=dict(code=result["code"], login=form.get("usuario", "").strip().lower(),
                                                      company=db.execute("SELECT code FROM hora.company").fetchone()["code"]))


@router.post("/usuarios/{account_id}/roles")
def user_grant(request: Request, account_id: UUID, form=Depends(posted), ctx=Depends(web_user)):
    db, u = ctx
    need(u, "admin")
    _, error = attempt(db, lambda: add_grant(db, u, account_id, Grant(**grant_fields(form))))
    return users_page(request, db, u, 422, error=error) if error else back("/usuarios", "rol")


@router.post("/roles/{grant_id}/revocar")
def user_ungrant(request: Request, grant_id: UUID, ctx=Depends(web_user)):
    db, u = ctx
    need(u, "admin")
    _, error = attempt(db, lambda: revoke_grant(db, u, grant_id))
    return users_page(request, db, u, 422, error=error) if error else back("/usuarios", "revocado")


@router.post("/usuarios/{account_id}/deshabilitar")
def user_disable(request: Request, account_id: UUID, ctx=Depends(web_user)):
    db, u = ctx
    need(u, "admin")
    _, error = attempt(db, lambda: disable_account(db, u, account_id))
    return users_page(request, db, u, 422, error=error) if error else back("/usuarios", "deshabilitada")


@router.post("/usuarios/{account_id}/reactivar")
def user_unlock(request: Request, account_id: UUID, ctx=Depends(web_user)):
    db, u = ctx
    need(u, "admin")
    _, error = attempt(db, lambda: unlock_account(db, u, account_id))
    return users_page(request, db, u, 422, error=error) if error else back("/usuarios", "reactivada")


# Organización y horarios


def organization_page(request, db, u, status=200, **extra):
    return page(request, "organization.html", u, status, clients=catalog.clients(db), sites=catalog.sites(db),
                projects=catalog.projects(db), **extra)


@router.get("/organizacion")
def organization(request: Request, ctx=Depends(web_user)):
    need(ctx[1], "admin", "rh", "auditor")
    return organization_page(request, *ctx)


@router.post("/clientes")
def client_create(request: Request, form=Depends(posted), ctx=Depends(web_user)):
    db, u = ctx
    need(u, "admin")
    _, error = attempt(db, lambda: catalog.create_client(db, u, form.get("nombre")))
    return organization_page(request, db, u, 422, error=error) if error else back("/organizacion", "cliente")


@router.post("/centros")
def site_create(request: Request, form=Depends(posted), ctx=Depends(web_user)):
    db, u = ctx
    need(u, "admin")
    _, error = attempt(db, lambda: catalog.create_site(db, u, form.get("nombre"), form.get("tipo"),
                                                        form.get("zona"), uuid_field(form, "cliente")))
    return organization_page(request, db, u, 422, error=error) if error else back("/organizacion", "centro")


def fence_page(request, db, u, site_id, status=200, **extra):
    site = territory.require_site(db, site_id)
    manage = territory.can_manage_site(db, u, site_id)
    if not manage and not has(u, "auditor"):
        raise HTTPException(403, "No puedes ver la geocerca de este centro")
    return page(request, "fence.html", u, status, site=site, fence=territory.current_fence(db, site_id),
                manage=manage, **extra)


@router.get("/geocercas")
def fences_index(request: Request, ctx=Depends(web_user)):
    db, u = ctx
    need(u, "admin", "rh", "auditor", "supervisor")
    rows = [s for s in catalog.sites(db) if territory.can_manage_site(db, u, s["id"]) or has(u, "auditor")]
    return page(request, "fences.html", u, sites=rows)


@router.get("/centros/{site_id}/zona")
def fence_view(request: Request, site_id: UUID, ctx=Depends(web_user)):
    need(ctx[1], "admin", "rh", "auditor", "supervisor")
    return fence_page(request, *ctx, site_id)


@router.post("/centros/{site_id}/zona")
def fence_publish(request: Request, site_id: UUID, form=Depends(posted), ctx=Depends(web_user)):
    db, u = ctx
    need(u, "admin", "rh", "supervisor")
    _, error = attempt(db, lambda: territory.publish_fence(
        db, u, site_id, form.get("area"), form.get("exclusion"), form.get("tolerancia"),
        form.get("resolucion")))
    if error:
        return fence_page(request, db, u, site_id, 422, error=error)
    return back(f"/centros/{site_id}/zona", "geocerca")


@router.post("/proyectos")
def project_create(request: Request, form=Depends(posted), ctx=Depends(web_user)):
    db, u = ctx
    need(u, "admin")
    _, error = attempt(db, lambda: catalog.create_project(
        db, u, form.get("nombre"), uuid_field(form, "cliente"), uuid_list(form, "centros")))
    return organization_page(request, db, u, 422, error=error) if error else back("/organizacion", "proyecto")


def schedules_page(request, db, u, status=200, **extra):
    return page(request, "schedules.html", u, status, schedules=catalog.schedules(db), **extra)


@router.get("/horarios")
def schedules(request: Request, ctx=Depends(web_user)):
    need(ctx[1], "admin", "rh", "auditor")
    return schedules_page(request, *ctx)


@router.post("/horarios")
def schedule_create(request: Request, form=Depends(posted), ctx=Depends(web_user)):
    db, u = ctx
    need(u, "admin", "rh")
    _, error = attempt(db, lambda: catalog.create_schedule(db, u, form.get("clave"), form.get("nombre"),
                                                            catalog.parse_days(form)))
    return schedules_page(request, db, u, 422, error=error) if error else back("/horarios", "horario")


@router.post("/horarios/{schedule_id}/versiones")
def schedule_version(request: Request, schedule_id: UUID, form=Depends(posted), ctx=Depends(web_user)):
    db, u = ctx
    need(u, "admin", "rh")
    _, error = attempt(db, lambda: catalog.add_version(db, u, schedule_id, catalog.parse_days(form)))
    return schedules_page(request, db, u, 422, error=error) if error else back("/horarios", "version")


# Privacidad


def privacy_page(request, db, u, status=200, **extra):
    return page(request, "privacy.html", u, status, requests=privacy_requests(db, u), **extra)


@router.get("/privacidad")
def privacy(request: Request, ctx=Depends(web_user)):
    return privacy_page(request, *ctx)


@router.post("/privacidad")
def privacy_create(request: Request, form=Depends(posted), ctx=Depends(web_user)):
    db, u = ctx

    def submit():
        if form.get("tipo") not in KINDS:
            raise HTTPException(422, "Tipo de solicitud no válido")
        return open_privacy(db, u, form.get("tipo"))
    _, error = attempt(db, submit)
    return privacy_page(request, db, u, 422, error=error) if error else back("/privacidad", "solicitud")


@router.post("/privacidad/{request_id}/resolver")
def privacy_resolve(request: Request, request_id: UUID, form=Depends(posted), ctx=Depends(web_user)):
    db, u = ctx
    need(u, "admin", "rh")
    _, error = attempt(db, lambda: resolve_request(
        db, u, request_id, catalog.clean(form.get("decision"), "Referencia de la decisión")))
    return privacy_page(request, db, u, 422, error=error) if error else back("/privacidad", "resuelta")
