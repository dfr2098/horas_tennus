"""Flujo de jornadas, horas extra y rol de turnos. Se ejecuta dentro de make probar-web."""
from datetime import date, datetime, timedelta
import re
from uuid import uuid4
from zoneinfo import ZoneInfo

import psycopg
import pyotp

from app.bootstrap import create_company
from app.security import tenant
from app.workday import H, record_mark
from tests.browser import UUID, Browser, location, password

MX = ZoneInfo("America/Mexico_City")
WEEK = date(2026, 12, 7)


def at(day, hour, minute=0):
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=MX)


def hire(admin, name, curp):
    person = dict(name=name, curp=curp, position="Operación", hired_on="2024-03-01", notice_version="v1",
                  delivered_on="2024-03-01", evidence_ref="acuse-" + curp[-2:])
    return re.search(UUID, location(admin.post("/empleados", person)[0])).group(0)


def invite(admin, employee, user, role, site=None):
    _, text = admin.post("/usuarios", {"empleado": employee, "usuario": user, "rol": role,
                                       **({"centro": site} if site else {})}, 200)
    code = re.search(r"Código de invitación: <code>([^<]+)</code>", text).group(1)
    browser = Browser()
    _, text = browser.go("/activar", dict(empresa="jornada-a", usuario=user, codigo=code, password=password,
                                          password2=password))
    browser.login("jornada-a", user, re.search(r"<p><code>([A-Z2-7]+)</code></p>", text).group(1))
    browser.go("/mi")
    return browser


def marks(company, actor, employment, assignment, *steps):
    """Marcas con hora fija para reconstruir una semana pasada; la web siempre usa la hora del servidor."""
    with tenant(company) as db:
        u = {"company_id": company, "employment_id": None, "id": actor}
        for action, when in steps:
            record_mark(db, u, employment, action, str(uuid4()), assignment, when)


def run():
    seeds = [pyotp.random_base32() for _ in range(2)]
    with psycopg.connect() as db:
        company = create_company(db, "Jornada A", "DEMO", "root", password, seeds[0], code="jornada-a")
        create_company(db, "Jornada B", "DEMO", "root", password, seeds[1], code="jornada-b")
        today = db.execute("SELECT (now() AT TIME ZONE 'America/Mexico_City')::date").fetchone()[0]
    admin, other = Browser(), Browser()
    admin.login("jornada-a", "root", seeds[0])
    other.login("jornada-b", "root", seeds[1])
    admin.go("/")
    other.go("/")

    admin.post("/centros", {"nombre": "Planta Norte", "tipo": "planta", "zona": "America/Mexico_City"})
    _, text = admin.go("/organizacion")
    site = re.search(rf'name="centros" value="({UUID})"> Planta Norte', text).group(1)
    shifted, free, chief, plant = (hire(admin, name, f"AAAA010101HABCDE{n}") for n, name in
                                   ((10, "Persona Turno"), (11, "Persona Libre"), (12, "Persona Jefa"),
                                    (13, "Persona Planta")))
    since = "2026-12-01"
    _, text = admin.post(f"/empleados/{shifted}/asignaciones",
                         {"planificacion": "horario", "modalidad": "presencial", "centro": site, "desde": since}, 422)
    assert "Selecciona un horario" in text
    admin.post(f"/empleados/{shifted}/asignaciones",
               {"planificacion": "rol", "modalidad": "presencial", "centro": site, "desde": since})
    admin.post(f"/empleados/{free}/asignaciones", {"planificacion": "libre", "modalidad": "teletrabajo", "desde": since})
    admin.post(f"/empleados/{plant}/asignaciones",
               {"planificacion": "libre", "modalidad": "presencial", "centro": site, "desde": since})
    _, text = admin.go(f"/empleados/{shifted}")
    assert "Rol de turnos" in text
    _, text = admin.go(f"/empleados/{free}")
    assert "Sin horario fijo" in text and "Teletrabajo" in text
    print("OK · asignaciones con horario semanal, rol de turnos y sin horario fijo", flush=True)

    worker = invite(admin, shifted, "turno", "empleado")
    _, text = worker.go("/mi")
    assert "Registrar entrada" in text and "Programado: sin turno programado" in text
    op = re.search(rf'name="op" value="({UUID})"', text).group(1)
    assignment = re.search(rf'name="asignacion" value="({UUID})"', text).group(1)
    for _ in range(2):
        response, _ = worker.post("/marcar", {"accion": "entrada", "op": op, "asignacion": assignment})
        assert location(response) == "/mi?ok=entrada"
    _, text = worker.go("/mi?ok=entrada")
    assert "Entrada registrada" in text and "Jornada abierta desde" in text and "Trabajando" in text
    _, text = worker.post("/marcar", {"accion": "entrada", "op": str(uuid4()), "asignacion": assignment}, 409)
    assert "Ya tienes una jornada abierta" in text
    for action, label in (("pausa", "En pausa"), ("regreso", "Trabajando")):
        _, text = worker.go("/mi")
        worker.post("/marcar", {"accion": action, "op": re.search(rf'name="op" value="({UUID})"', text).group(1)})
        _, text = worker.go("/mi")
        assert label in text
    worker.post("/marcar", {"accion": "salida", "op": str(uuid4())})
    _, text = worker.go("/mi?ok=salida")
    assert "Salida registrada" in text and "Registrar entrada" in text and "<th>Ordinario</th>" in text
    _, text = worker.post("/marcar", {"accion": "salida", "op": str(uuid4())}, 409)
    assert "No tienes una jornada abierta" in text
    _, text = worker.post("/marcar", {"accion": "entrada", "op": "x", "asignacion": assignment}, 409)
    assert "Operación no válida" in text
    admin.post("/marcar", {"accion": "entrada", "op": str(uuid4())}, 403)
    with tenant(company) as db:
        kinds = [r["kind"] for r in db.execute("""SELECT kind FROM hora.event WHERE employment_id=%s
            ORDER BY occurred_at""", (shifted,)).fetchall()]
        assert kinds == ["shift.started", "break.started", "break.ended", "shift.ended"], kinds
        assert db.execute("""SELECT count(*) n FROM hora.event WHERE employment_id=%s AND channel='web'
            AND validation='sin_ubicacion' AND location IS NULL AND folio LIKE 'W-%%'""", (shifted,)).fetchone()["n"] == 4
        actor = db.execute("SELECT id FROM hora.account WHERE login_ref='root'").fetchone()["id"]
        free_assignment, plant_assignment = (db.execute(
            "SELECT id FROM hora.assignment WHERE employment_id=%s", (e,)).fetchone()["id"] for e in (free, plant))
        db.execute("""INSERT INTO hora.overtime_authorization(company_id,employment_id,work_date,kind,max_minutes,
            reason,actor_ref,recorded_at) VALUES (%s,%s,%s,'extra',120,'Cierre de mes',%s,%s),
            (%s,%s,%s,'siniestro',600,'Fuga en planta',%s,%s)""",
            (company, free, WEEK, str(actor), at(WEEK - timedelta(days=1), 12),
             company, free, WEEK + timedelta(days=6), str(actor), at(WEEK + timedelta(days=6), 7)))
    print("OK · marcaje web con hora del servidor, pausas, idempotencia y máquina de estados", flush=True)

    day = [WEEK + timedelta(days=i) for i in range(8)]
    marks(company, actor, free, free_assignment, ("entrada", at(day[0], 22)), ("pausa", at(day[1], 2)),
          ("regreso", at(day[1], 2, 30)), ("salida", at(day[1], 7)))
    for n, start, end in ((1, 14, 23), (2, 7, 20), (3, 8, 19), (4, 8, 18), (5, 8, 18), (6, 8, 19)):
        marks(company, actor, free, free_assignment, ("entrada", at(day[n], start)), ("salida", at(day[n], end)))
    with tenant(company) as db:
        rows = db.execute("""SELECT r.work_date,r.day_type,r.ordinary_seconds,r.break_seconds,
                coalesce(jsonb_object_agg(o.kind,o.seconds) FILTER (WHERE o.kind IS NOT NULL),'{}') extra
            FROM hora.shift_revision r LEFT JOIN hora.overtime o ON (o.company_id,o.revision_id)=(r.company_id,r.id)
            WHERE r.employment_id=%s GROUP BY 1,2,3,4 ORDER BY 1""", (free,)).fetchall()
    found = [(r["day_type"], r["ordinary_seconds"] / H, {k: v / H for k, v in r["extra"].items()}) for r in rows]
    assert found == [("nocturna", 7, {"doble": 1.5}), ("mixta", 7.5, {"doble": 1.5}),
                     ("diurna", 8, {"doble": 4, "exceso": 1}), ("diurna", 8, {"doble": 2, "triple": 1}),
                     ("diurna", 8, {"triple": 2}), ("diurna", 8, {"triple": 1, "exceso": 1}),
                     ("diurna", 1.5, {"emergencia": 9.5})], found
    assert rows[0]["break_seconds"] == 1800
    print("OK · semana sintética: nocturna, mixta, dobles, triples, exceso de 12 h, regla de 4 días y siniestro",
          flush=True)

    _, text = admin.go(f"/jornadas?semana={WEEK}")
    assert all(k in text for k in ("Persona Libre", "Nocturna", "Mixta", "Diurna", "Límite semanal 48 h ·"))
    _, text = admin.go(f"/jornadas?semana={WEEK}&empleado={shifted}")
    assert '<td data-label="Empleado">Persona Libre' not in text and "Sin jornadas cerradas" in text
    _, text = admin.go(f"/horas-extra?semana={WEEK}")
    missing = [k for k in ("Autorizada", "Sin autorizar", "Siniestro 9:30", "Cierre de mes",
                           "Fuga en planta", "dobles hasta 9 h") if k not in text]
    assert not missing, missing
    _, text = admin.go("/")
    assert "Avisos de límites" not in text
    print("OK · jornadas y horas extra por semana con estado de autorización previa", flush=True)

    marks(company, actor, plant, plant_assignment, ("entrada", datetime.now(MX) - timedelta(hours=13)))
    boss = invite(admin, chief, "jefa", "supervisor", site)
    _, text = boss.go("/")
    assert "Avisos de límites" in text and "Persona Planta" in text and "Jornada abierta desde" in text
    _, text = boss.go(f"/jornadas?semana={WEEK}")
    assert "Persona Libre" not in text
    _, text = boss.go("/jornadas")
    assert "Persona Planta" in text
    ask = {"fecha": str(today), "horas": "2", "tipo": "extra", "motivo": "Inventario"}
    _, text = boss.post("/horas-extra", {**ask, "empleado": free}, 422)
    assert "Empleado no disponible" in text
    _, text = boss.post("/horas-extra", {**ask, "empleado": chief}, 422)
    assert "Otra persona" in text
    _, text = boss.post("/horas-extra", {**ask, "empleado": plant, "fecha": str(today - timedelta(days=8))}, 422)
    assert "siete días" in text
    boss.post("/horas-extra", {**ask, "empleado": plant, "horas": "13"}, 422)
    boss.post("/horas-extra", {**ask, "empleado": plant, "horas": "1,5"})
    _, text = boss.go(f"/horas-extra?semana={today}")
    assert "Inventario" in text and "1 h 30 min" in text and "jefa" in text
    print("OK · supervisión: avisos solo de su ámbito, autorización previa acotada y sin autoautorizarse", flush=True)

    shift = {"empleado": shifted, "fecha": str(today), "entrada": "06:00", "salida": "14:00", "pausa": "30"}
    response, _ = boss.post("/rol", shift)
    assert location(response) == f"/rol?semana={today}&ok=turno"
    _, text = boss.post("/rol", {**shift, "entrada": "07:00", "salida": "08:00", "pausa": "0"}, 422)
    assert "Se encima" in text
    _, text = boss.post("/rol", {**shift, "empleado": free}, 422)
    assert "Empleado no disponible" in text
    boss.post("/rol", {**shift, "pausa": "600"}, 422)
    tomorrow = today + timedelta(days=1)
    boss.post("/rol", {**shift, "fecha": str(tomorrow), "entrada": "22:00", "salida": "06:00"})
    _, text = boss.go(f"/rol?semana={tomorrow}")
    assert "22:00–06:00" in text
    _, text = worker.go("/mi")
    assert "Programado: 06:00–14:00" in text
    with tenant(company) as db:
        night = db.execute("SELECT id FROM hora.roster_shift WHERE work_date=%s", (tomorrow,)).fetchone()["id"]
    boss.post(f"/rol/{night}/cancelar", {"semana": str(tomorrow)})
    _, text = boss.go(f"/rol?semana={tomorrow}&ok=turno_cancelado")
    assert "Turno cancelado" in text and "22:00–06:00" not in text
    boss.post(f"/rol/{night}/cancelar", {"semana": str(tomorrow)}, 422)
    print("OK · rol de turnos con cruce de medianoche, encimados, cancelación con historial y turno del día", flush=True)

    for path in ("/jornadas", "/horas-extra", "/rol"):
        worker.go(path, status=403)
    worker.post("/rol", shift, 403)
    worker.post("/horas-extra", {**ask, "empleado": plant}, 403)
    _, text = other.go(f"/jornadas?semana={WEEK}")
    assert "Persona" not in text
    _, text = other.go(f"/horas-extra?semana={WEEK}")
    assert "Cierre de mes" not in text
    other.post("/horas-extra", {**ask, "empleado": free}, 422)
    _, text = other.post(f"/rol/{night}/cancelar", {"semana": str(today)}, 422)
    assert "Turno no disponible" in text
    _, text = other.go(f"/rol?semana={today}")
    assert "Persona" not in text
    print("OK · permisos por rol y aislamiento de jornadas entre empresas", flush=True)

    phone = {"numero": "55 1234 5678", "tipo": "movil", "whatsapp": "1"}
    admin.post(f"/empleados/{shifted}/telefonos", phone)
    _, text = admin.go(f"/empleados/{shifted}?ok=telefono")
    assert "Teléfono registrado" in text and "+525512345678" in text and "Para marcar" in text
    _, text = admin.post(f"/empleados/{shifted}/telefonos", {**phone, "numero": "+52 1 55 1234 5678"}, 422)
    assert "ya está registrado para esta persona" in text
    _, text = admin.post(f"/empleados/{free}/telefonos", phone, 422)
    assert "WhatsApp ya está registrado para otra persona" in text
    admin.post(f"/empleados/{free}/telefonos", {**phone, "whatsapp": ""})
    _, text = admin.post(f"/empleados/{free}/telefonos", {**phone, "numero": "33 2222 1111", "tipo": "fijo"}, 422)
    assert "fijo no puede usarse para WhatsApp" in text
    _, text = admin.post(f"/empleados/{free}/telefonos", {**phone, "numero": "98765"}, 422)
    assert "Teléfono no válido" in text and "98765" not in text
    for n in range(4):
        admin.post(f"/empleados/{shifted}/telefonos", {"numero": f"81 2345 678{n}", "tipo": "trabajo"})
    _, text = admin.post(f"/empleados/{shifted}/telefonos", {"numero": "81 2345 6789", "tipo": "trabajo"}, 422)
    assert "Máximo 5 teléfonos" in text
    with tenant(company) as db:
        stored = db.execute("""SELECT number_ciphertext,last4 FROM hora.phone p JOIN hora.employment e
            ON (e.company_id,e.person_id)=(p.company_id,p.person_id) WHERE e.id=%s AND p.whatsapp""",
                            (shifted,)).fetchone()
        assert stored["last4"] == "5678" and b"5512345678" not in bytes(stored["number_ciphertext"])
    _, text = boss.go(f"/empleados/{shifted}")
    assert "•••• 5678" in text and "+525512345678" not in text and "Agregar teléfono" not in text
    boss.post(f"/empleados/{shifted}/telefonos", {**phone, "numero": "55 9999 0000"}, 403)
    _, text = worker.go("/mi")
    assert "Mis teléfonos" in text and "+525512345678" in text and "/quitar" not in text
    worker.post(f"/empleados/{shifted}/telefonos", {**phone, "numero": "55 9999 0000"}, 403)
    _, text = admin.go(f"/empleados/{shifted}")
    whatsapp = re.search(rf'/telefonos/({UUID})/quitar', text).group(1)
    other.post(f"/telefonos/{whatsapp}/quitar", status=422)
    response, _ = admin.post(f"/telefonos/{whatsapp}/quitar")
    assert location(response) == f"/empleados/{shifted}?ok=telefono_quitado"
    _, text = admin.go(f"/empleados/{shifted}")
    assert "+525512345678" not in text
    admin.post(f"/telefonos/{whatsapp}/quitar", status=422)
    admin.post(f"/empleados/{free}/telefonos", {**phone, "numero": "+52 55 1234 5678"}, 422)
    admin.post(f"/empleados/{free}/telefonos", {**phone, "numero": "55 1234 5600"})
    print("OK · teléfonos cifrados, WhatsApp único por persona, enmascarados fuera de RH y aislados")
