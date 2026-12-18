"""Geocercas y marca con ubicación opcional. Se ejecuta dentro de make probar-web."""
from datetime import timedelta
import json
import re
from uuid import uuid4

import psycopg
import pyotp

from app.security import tenant
from app.territory import evaluate_location
from app.workday import record_mark
from tests.browser import UUID, Browser, location, password

SQUARE = {"type": "Polygon", "coordinates": [[
    [-99.14, 19.42], [-99.14, 19.43], [-99.13, 19.43], [-99.13, 19.42], [-99.14, 19.42]
]]}
OTHER = {"type": "Polygon", "coordinates": [[
    [-99.20, 19.50], [-99.20, 19.51], [-99.19, 19.51], [-99.19, 19.50], [-99.20, 19.50]
]]}
HOLE = {"type": "Polygon", "coordinates": [[
    [-99.136, 19.424], [-99.136, 19.426], [-99.134, 19.426], [-99.134, 19.424], [-99.136, 19.424]
]]}


def hire(admin, name, curp, hired_on):
    person = dict(name=name, curp=curp, position="Operación", hired_on=str(hired_on), notice_version="v1",
                  delivered_on=str(hired_on), evidence_ref="acuse-" + curp[-2:])
    return re.search(UUID, location(admin.post("/empleados", person)[0])).group(0)


def invite(admin, company_code, employee, user, role, site=None):
    _, text = admin.post("/usuarios", {"empleado": employee, "usuario": user, "rol": role,
                                       **({"centro": site} if site else {})}, 200)
    code = re.search(r"Código de invitación: <code>([^<]+)</code>", text).group(1)
    browser = Browser()
    _, text = browser.go("/activar", dict(empresa=company_code, usuario=user, codigo=code, password=password,
                                          password2=password))
    browser.login(company_code, user, re.search(r"<p><code>([A-Z2-7]+)</code></p>", text).group(1))
    return browser


def run():
    seeds = [pyotp.random_base32() for _ in range(2)]
    with psycopg.connect() as db:
        from app.bootstrap import create_company
        company = create_company(db, "Geo A", "DEMO", "root", password, seeds[0], code="geo-a")
        create_company(db, "Geo B", "DEMO", "root", password, seeds[1], code="geo-b")
        today = db.execute("SELECT (now() AT TIME ZONE 'America/Mexico_City')::date").fetchone()[0]

    admin = Browser()
    admin.login("geo-a", "root", seeds[0])
    admin.go("/")
    admin.post("/centros", {"nombre": "Planta Geo", "tipo": "planta", "zona": "America/Mexico_City"})
    admin.post("/centros", {"nombre": "Patio Geo", "tipo": "campo", "zona": "America/Mexico_City"})
    _, text = admin.go("/organizacion")
    site = re.search(rf'data-label="Centro">Planta Geo</td>.*?href="/centros/({UUID})/zona"', text, re.S).group(1)
    other = re.search(rf'data-label="Centro">Patio Geo</td>.*?href="/centros/({UUID})/zona"', text, re.S).group(1)
    since = today - timedelta(days=40)
    worker_id = hire(admin, "Persona Geo", "AAAA010101HABCDE90", since)
    staff_id = hire(admin, "Persona RH Geo", "AAAA010101HABCDE91", since)
    chief_id = hire(admin, "Persona Jefa Geo", "AAAA010101HABCDE92", since)
    for e in (worker_id, staff_id, chief_id):
        admin.post(f"/empleados/{e}/asignaciones",
                   {"planificacion": "libre", "modalidad": "presencial", "centro": site, "desde": str(since)})
    emp = invite(admin, "geo-a", worker_id, "empgeo", "empleado")
    rh = invite(admin, "geo-a", staff_id, "rhgeo", "rh")
    jefe = invite(admin, "geo-a", chief_id, "jefegeo", "supervisor", site)

    with tenant(company) as db:
        u = {"company_id": company, "id": db.execute(
            "SELECT id FROM hora.account WHERE login_ref='root'").fetchone()["id"],
             "employment_id": None}
        from app.territory import publish_fence
        publish_fence(db, u, site, SQUARE, HOLE, 80)
        publish_fence(db, u, other, OTHER, None, 0)
        samples = {
            "exclusion": evaluate_location(db, -99.135, 19.425, 20, site),
            "tolerancia": evaluate_location(db, -99.1405, 19.425, 20, site),
            "interior": evaluate_location(db, -99.135, 19.422, 20, site),
            "exterior": evaluate_location(db, -99.0, 19.0, 20, site),
            "precision_baja": evaluate_location(db, -99.135, 19.422, 250, site),
            "ambiguo": evaluate_location(db, -99.195, 19.505, 20, site),
            "sin_ubicacion": evaluate_location(db, None, None, None, site),
        }
        for expected, got in samples.items():
            assert got["validation"] == expected, (expected, got)

    _, text = rh.go(f"/centros/{site}/zona")
    assert "Geocerca" in text and "Publicar geocerca" in text
    rh.post(f"/centros/{site}/zona", {
        "area": json.dumps(SQUARE), "exclusion": json.dumps(HOLE), "tolerancia": "40", "resolucion": "9"})
    _, text = rh.go(f"/centros/{site}/zona?ok=geocerca")
    assert "Geocerca publicada" in text

    _, text = emp.go("/mi")
    assert "ubicación es opcional" in text.lower()
    op = re.search(r'name="op" value="([^"]+)"', text).group(1)
    with tenant(company) as db:
        assignment = db.execute("SELECT id FROM hora.assignment WHERE employment_id=%s",
                                (worker_id,)).fetchone()["id"]
    emp.post("/marcar", {"accion": "entrada", "op": op, "asignacion": assignment,
                         "lat": "19.422", "lon": "-99.135", "precision": "15"})
    with tenant(company) as db:
        row = db.execute("""SELECT validation, location IS NOT NULL has_loc FROM hora.event
            WHERE employment_id=%s ORDER BY occurred_at DESC LIMIT 1""", (worker_id,)).fetchone()
        assert row["validation"] == "interior" and row["has_loc"], row
        account = db.execute("SELECT id FROM hora.account WHERE login_ref='empgeo'").fetchone()["id"]
        record_mark(db, {"company_id": company, "id": account, "employment_id": worker_id},
                    worker_id, "pausa", uuid4())
        assert db.execute("""SELECT validation FROM hora.event WHERE employment_id=%s
            ORDER BY occurred_at DESC LIMIT 1""", (worker_id,)).fetchone()["validation"] == "sin_ubicacion"

    _, text = jefe.go(f"/centros/{site}/zona")
    assert "Geocerca" in text and "Publicar" in text
    _, text = jefe.go("/")
    assert "Marcas con ubicación a revisar" in text or "Tablero" in text
    print("OK · geocercas versionadas, clasificación espacial y marca con ubicación opcional", flush=True)
