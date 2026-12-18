"""Flujo de vacaciones, permisos y días de descanso obligatorio. Se ejecuta dentro de make probar-web."""
from datetime import datetime, timedelta
import re
from uuid import uuid4
from zoneinfo import ZoneInfo

import psycopg
import pyotp

from app.bootstrap import create_company
from app.leave import count_workdays, legal_holidays
from app.security import tenant
from app.workday import record_mark
from tests.browser import UUID, Browser, location, password

MX = ZoneInfo("America/Mexico_City")


def hire(admin, name, curp, hired_on):
    person = dict(name=name, curp=curp, position="Operación", hired_on=str(hired_on), notice_version="v1",
                  delivered_on=str(hired_on), evidence_ref="acuse-" + curp[-2:])
    return re.search(UUID, location(admin.post("/empleados", person)[0])).group(0)


def invite(admin, employee, user, role, site=None):
    _, text = admin.post("/usuarios", {"empleado": employee, "usuario": user, "rol": role,
                                       **({"centro": site} if site else {})}, 200)
    code = re.search(r"Código de invitación: <code>([^<]+)</code>", text).group(1)
    browser = Browser()
    _, text = browser.go("/activar", dict(empresa="ausencia-a", usuario=user, codigo=code, password=password,
                                          password2=password))
    browser.login("ausencia-a", user, re.search(r"<p><code>([A-Z2-7]+)</code></p>", text).group(1))
    browser.go("/mi")
    return browser


def requests_of(text):
    return re.findall(rf'/ausencias/({UUID})/decidir', text)


def run():
    seeds = [pyotp.random_base32() for _ in range(2)]
    with psycopg.connect() as db:
        company = create_company(db, "Ausencia A", "DEMO", "root", password, seeds[0], code="ausencia-a")
        create_company(db, "Ausencia B", "DEMO", "root", password, seeds[1], code="ausencia-b")
        today = db.execute("SELECT (now() AT TIME ZONE 'America/Mexico_City')::date").fetchone()[0]
    admin, other = Browser(), Browser()
    admin.login("ausencia-a", "root", seeds[0])
    other.login("ausencia-b", "root", seeds[1])
    admin.go("/")
    other.go("/")

    admin.post("/centros", {"nombre": "Planta Sur", "tipo": "planta", "zona": "America/Mexico_City"})
    _, text = admin.go("/organizacion")
    site = re.search(rf'name="centros" value="({UUID})"> Planta Sur', text).group(1)
    since = today - timedelta(days=30)
    senior = hire(admin, "Persona Antigua", "AAAA010101HABCDE20", since.replace(year=since.year - 3))
    junior = hire(admin, "Persona Nueva", "AAAA010101HABCDE21", since)
    staff = hire(admin, "Persona Personal", "AAAA010101HABCDE22", since.replace(year=since.year - 1))
    chief = hire(admin, "Persona Jefa", "AAAA010101HABCDE23", since)
    for e in (senior, junior, staff, chief):
        admin.post(f"/empleados/{e}/asignaciones",
                   {"planificacion": "libre", "modalidad": "presencial", "centro": site, "desde": str(since)})
    worker, rookie = invite(admin, senior, "antigua", "empleado"), invite(admin, junior, "nueva", "empleado")
    hr, boss = invite(admin, staff, "personal", "rh"), invite(admin, chief, "jefa", "supervisor", site)

    _, text = worker.go("/mi")
    assert "Vacaciones y permisos" in text and "Días disponibles" in text and "Vencido" in text
    available = 12 + 14 + 16
    assert f"<b>{available}</b>Días disponibles" in text, "saldo inicial"
    monday = today + timedelta(days=14 - today.weekday())
    saturday = monday + timedelta(days=5)
    holidays = legal_holidays(monday.year) | legal_holidays(saturday.year)
    days = count_workdays(monday, saturday, holidays, lambda d: d.isoweekday() != 7)
    ask = {"tipo": "vacaciones", "desde": str(monday), "hasta": str(saturday), "motivo": ""}
    response, _ = worker.post("/mi/ausencias", ask)
    assert location(response) == "/mi?ok=ausencia#ausencias"
    _, text = worker.go("/mi?ok=ausencia")
    assert "Solicitud enviada a Recursos humanos" in text and "Pendiente" in text
    assert f"<b>{available - days}</b>Días disponibles" in text and f"<b>{days}</b>En solicitudes pendientes" in text
    _, text = worker.post("/mi/ausencias", ask, 422)
    assert "Ya tienes una solicitud pendiente o aprobada" in text
    _, text = worker.post("/mi/ausencias", {**ask, "desde": str(today - timedelta(days=1))}, 422)
    assert "desde hoy" in text
    far = monday + timedelta(days=7)
    _, text = worker.post("/mi/ausencias", {**ask, "desde": str(far), "hasta": str(far + timedelta(days=120))}, 422)
    assert "días disponibles y pides" in text
    _, text = worker.post("/mi/ausencias", {**ask, "hasta": str(monday - timedelta(days=1))}, 422)
    assert "posterior a la inicial" in text
    _, text = worker.post("/mi/ausencias", {**ask, "tipo": "permiso", "desde": str(far), "hasta": str(far)}, 422)
    assert "motivo del permiso" in text
    _, text = rookie.post("/mi/ausencias", ask, 422)
    assert "tienes 0 días disponibles" in text
    permit = {"tipo": "permiso", "desde": str(far), "hasta": str(far), "motivo": "Trámite escolar"}
    worker.post("/mi/ausencias", permit)
    with tenant(company) as db:
        stored = db.execute("SELECT reason_ciphertext FROM hora.leave_request WHERE kind='permiso'").fetchone()
        assert b"escolar" not in bytes(stored["reason_ciphertext"])
    print("OK · solicitud con saldo del art. 76, días laborables sin festivos, traslapes y motivo cifrado", flush=True)

    _, text = boss.go("/ausencias")
    assert "Persona Antigua" in text and "Reservado" in text and "Trámite escolar" not in text
    assert not requests_of(text)
    _, text = admin.go("/ausencias")
    assert "Trámite escolar" not in text and not requests_of(text)
    _, text = hr.go("/ausencias")
    with tenant(company) as db:
        ids = {r["kind"]: str(r["id"]) for r in db.execute("SELECT id,kind FROM hora.leave_request").fetchall()}
    vacation, permission = ids["vacaciones"], ids["permiso"]
    assert set(requests_of(text)) == {vacation, permission}
    assert "Trámite escolar" in text and "Vacaciones sin disfrutar fuera de plazo" in text
    for browser in (boss, admin, worker):
        browser.post(f"/ausencias/{vacation}/decidir", {"decision": "aprobada"}, 403)
    _, text = hr.post(f"/ausencias/{permission}/decidir", {"decision": "rechazada", "nota": ""}, 422)
    assert "motivo de la decisión" in text
    hr.post(f"/ausencias/{permission}/decidir", {"decision": "rechazada", "nota": "Falta comprobante"})
    response, _ = hr.post(f"/ausencias/{vacation}/decidir", {"decision": "aprobada", "nota": ""})
    assert location(response) == "/ausencias?ok=decidida"
    _, text = hr.post(f"/ausencias/{vacation}/decidir", {"decision": "rechazada", "nota": "x"}, 422)
    assert "ya fue decidida" in text
    _, text = worker.go("/mi")
    assert "Aprobada" in text and "Rechazada" in text and "Falta comprobante" in text and "personal ·" in text
    assert f"<b>{available - days}</b>Días disponibles" in text and "<b>0</b>En solicitudes pendientes" in text
    _, text = worker.post(f"/mi/ausencias/{vacation}/cancelar", status=422)
    assert "Solo se cancelan solicitudes pendientes" in text
    hr.post("/mi/ausencias", {**permit, "motivo": "Cita"})
    _, text = hr.go("/mi")
    own = re.search(rf'/mi/ausencias/({UUID})/cancelar', text).group(1)
    _, text = hr.post(f"/ausencias/{own}/decidir", {"decision": "aprobada"}, 422)
    assert "Otra persona de Recursos humanos" in text
    worker.post(f"/mi/ausencias/{own}/cancelar", status=422)
    response, _ = hr.post(f"/mi/ausencias/{own}/cancelar")
    assert location(response) == "/mi?ok=ausencia_cancelada#ausencias"
    _, text = hr.post(f"/ausencias/{vacation}/decidir", {"decision": "revocada", "nota": ""}, 422)
    hr.post(f"/ausencias/{vacation}/decidir", {"decision": "revocada", "nota": "Cierre anual"})
    _, text = worker.go("/mi")
    assert "Revocada" in text and "Cierre anual" in text and f"<b>{available}</b>Días disponibles" in text
    hr.post(f"/ausencias/{vacation}/decidir", {"decision": "revocada", "nota": "Otra"}, 422)
    with tenant(company) as db:
        statuses = [r["status"] for r in db.execute("""SELECT d.status FROM hora.leave_decision d
            WHERE d.request_id=%s ORDER BY d.recorded_at""", (vacation,)).fetchall()]
        assert statuses == ["aprobada", "revocada"], statuses
    print("OK · decisión solo de RH, sin decidir lo propio, cancelación, revocación previa e historial", flush=True)

    with tenant(company) as db:
        actor = db.execute("SELECT id FROM hora.account WHERE login_ref='root'").fetchone()["id"]
        assignment = db.execute("SELECT id FROM hora.assignment WHERE employment_id=%s", (junior,)).fetchone()["id"]
        u = {"company_id": company, "employment_id": None, "id": actor}
        start = today - timedelta(days=8)
        for n in range(7):
            day = start + timedelta(days=n)
            for action, hour in (("entrada", 9), ("salida", 17)):
                record_mark(db, u, junior, action, str(uuid4()), assignment,
                            datetime(day.year, day.month, day.day, hour, tzinfo=MX))
    worked = start + timedelta(days=3)
    rookie.post("/mi/ausencias", {"tipo": "permiso", "desde": str(worked), "hasta": str(worked), "motivo": "Consulta"})
    _, text = hr.go("/ausencias")
    hr.post(f"/ausencias/{set(requests_of(text)).pop()}/decidir", {"decision": "aprobada"})
    _, text = boss.go("/")
    assert "7 días seguidos trabajados" in text and "art. 69" in text
    assert f"Trabajó el {worked:%d/%m} con una ausencia aprobada" in text
    print("OK · avisos a supervisión: siete días seguidos sin descanso y trabajo durante ausencia aprobada",
          flush=True)

    extra = next(start + timedelta(days=n) for n in range(7) if start + timedelta(days=n) not in
                 legal_holidays((start + timedelta(days=n)).year))
    response, _ = admin.post("/festivos", {"fecha": str(extra), "tipo": "empresa", "nombre": "Aniversario"})
    assert location(response) == f"/ausencias?mes={extra:%Y-%m}&ok=festivo"
    _, text = admin.go(f"/ausencias?mes={extra:%Y-%m}")
    assert "Aniversario" in text and "Navidad" in text and "Día adicional de la empresa" in text
    _, text = admin.post("/festivos", {"fecha": str(extra), "tipo": "empresa", "nombre": "Otro"}, 422)
    assert "ya está registrado" in text
    _, text = admin.post("/festivos", {"fecha": f"{today.year}-12-25", "tipo": "eleccion", "nombre": "X"}, 422)
    assert "por ley" in text
    _, text = boss.go(f"/jornadas?semana={extra}")
    assert 'title="Aniversario">Festivo</span>' in text
    sunday = next(start + timedelta(days=n) for n in range(7) if (start + timedelta(days=n)).isoweekday() == 7)
    _, text = boss.go(f"/jornadas?semana={sunday}")
    assert '<span class="tag">Domingo</span>' in text
    boss.post("/festivos", {"fecha": str(extra), "tipo": "empresa", "nombre": "Y"}, 403)
    _, text = admin.go(f"/ausencias?mes={extra:%Y-%m}")
    holiday = re.search(rf'/festivos/({UUID})/quitar', text).group(1)
    other.post(f"/festivos/{holiday}/quitar", status=422)
    response, _ = admin.post(f"/festivos/{holiday}/quitar")
    assert location(response) == f"/ausencias?mes={extra:%Y-%m}&ok=festivo_quitado"
    _, text = admin.go(f"/ausencias?mes={extra:%Y-%m}")
    assert "Aniversario" not in text
    print("OK · días de descanso obligatorio del art. 74, días agregados y marcas de festivo y domingo", flush=True)

    worker.go("/ausencias", status=403)
    worker.post("/festivos", {"fecha": str(far), "tipo": "empresa", "nombre": "Z"}, 403)
    _, text = other.go("/ausencias")
    assert "Persona" not in text
    _, text = other.go(f"/empleados/{senior}", status=404)
    _, text = admin.go("/")
    assert "Vacaciones y permisos por decidir" in text
    print("OK · permisos por rol y aislamiento de ausencias entre empresas", flush=True)
