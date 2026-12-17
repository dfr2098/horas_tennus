"""Ejecutar con make probar-web. Solo admite bases de prueba generadas localmente."""
from datetime import timedelta
import os
import re
import subprocess
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen
from uuid import uuid4

import psycopg
import pyotp

from app.bootstrap import create_company

if not re.fullmatch(r"hora_test_[0-9a-f]{32}", os.environ["PGDATABASE"]):
    sys.exit("Se requiere una base temporal")

BASE = "http://127.0.0.1:8902"
UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
password = uuid4().hex


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


opener = build_opener(NoRedirect)


class Browser:
    def __init__(self):
        self.cookie = None
        self.csrf = None

    def go(self, path, data=None, status=200, upload=None, headers=None):
        head = dict(headers or {})
        body = None
        if upload is not None:
            boundary = uuid4().hex
            parts = [f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'
                     for k, v in (data or {}).items()]
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="archivo"; filename="e.csv"\r\n'
                         f'Content-Type: text/csv\r\n\r\n{upload}\r\n--{boundary}--\r\n')
            body = "".join(parts).encode()
            head["Content-Type"] = "multipart/form-data; boundary=" + boundary
        elif data is not None:
            body = urlencode(data, doseq=True).encode()
            head["Content-Type"] = "application/x-www-form-urlencoded"
        if body is not None:
            head.setdefault("Origin", BASE)
        if self.cookie:
            head["Cookie"] = self.cookie
        try:
            response = opener.open(Request(BASE + path, body, head), timeout=10)
        except HTTPError as error:
            response = error
        with response:
            text = response.read().decode()
            assert response.status == status, (path, status, response.status, text[:400])
            assert password not in text
            cookie = response.headers.get("Set-Cookie")
            if cookie:
                pair = cookie.split(";")[0]
                self.cookie = None if pair.endswith("=") or pair.endswith('=""') else pair
                assert "HttpOnly" in cookie and "SameSite=strict" in cookie and "Secure" in cookie
            found = re.search(r'name="csrf" value="([0-9a-f]{64})"', text)
            if found:
                self.csrf = found.group(1)
            return response, text

    def post(self, path, data=None, status=303, **kw):
        return self.go(path, {"csrf": self.csrf, **(data or {})}, status, **kw)

    def login(self, company, user, seed, status=303):
        return self.go("/entrar", dict(empresa=company, usuario=user, password=password,
                                       otp=pyotp.TOTP(seed).now()), status)


def location(response):
    return response.headers["Location"]


def option(text, label):
    return re.search(rf'<option value="({UUID})">{re.escape(label)}', text).group(1)


def run():
    seeds = [pyotp.random_base32() for _ in range(2)]
    with psycopg.connect() as db:
        for seed, code in zip(seeds, ("demo-a", "demo-b")):
            create_company(db, "Demo " + code, "DEMO", "root", password, seed, code=code)
        today = db.execute("SELECT (now() AT TIME ZONE 'America/Mexico_City')::date").fetchone()[0]

    admin, other, guest = Browser(), Browser(), Browser()
    response, _ = guest.go("/", status=303)
    assert location(response) == "/entrar"
    response, text = guest.go("/entrar")
    assert "script-src 'self'" in response.headers["Content-Security-Policy"] and "<script>" not in text
    guest.go("/entrar", dict(empresa="no-existe", usuario="root", password=password, otp="000000"), 401)
    guest.go("/entrar", dict(empresa="demo-a", usuario="root", password=password, otp="000000"), 401)
    guest.go("/entrar", dict(empresa="demo-a"), 401)
    guest.go("/entrar", dict(empresa="no-existe"), 401)
    answers = {guest.go("/activar", dict(empresa=code, usuario="nadie", codigo="x", password="corta",
                                         password2="corta"), 422)[1].replace(code, "")
               for code in ("demo-a", "no-existe")}
    assert len(answers) == 1
    guest.go("/entrar", {"empresa": "demo-a"}, 403, headers={"Origin": "http://evil.example"})
    guest.go("/entrar", {"empresa": "demo-a"}, 403, headers={"Origin": "null"})
    assert response.headers["Referrer-Policy"] == "same-origin"
    response, _ = admin.login("demo-a", "root", seeds[0])
    assert admin.cookie.startswith("__Host-hora=")
    other.login("demo-b", "root", seeds[1])
    other.go("/")
    _, text = admin.go("/")
    assert "Tablero" in text and today.strftime("%d/%m/%Y") in text
    admin.go("/clientes", {"nombre": "Cliente"}, 403)
    admin.go("/clientes", {"csrf": "0" * 64, "nombre": "Cliente"}, 403)
    admin.go("/clientes", {"csrf": admin.csrf, "nombre": "x" * 20000}, 413)
    print("OK · acceso por código, cookie segura, CSP, CSRF, origen y límite de carga", flush=True)

    admin.post("/clientes", {"nombre": "Cliente Norte"})
    _, text = admin.go("/organizacion")
    client = option(text, "Cliente Norte")
    admin.post("/centros", {"nombre": "Planta A", "tipo": "planta", "zona": "America/Monterrey", "cliente": client})
    admin.post("/centros", {"nombre": "Oficina B", "tipo": "oficina", "zona": "America/Mexico_City"})
    _, text = admin.post("/centros", {"nombre": "Mal", "tipo": "planta", "zona": "Marte/Base"}, 422)
    assert "Zona horaria IANA no reconocida" in text
    _, text = admin.go("/organizacion")
    site_a, site_b = (re.search(rf'name="centros" value="({UUID})"> {name}', text).group(1)
                      for name in ("Planta A", "Oficina B"))
    admin.post("/proyectos", {"nombre": "Mantenimiento", "cliente": client, "centros": [site_a]})
    _, text = admin.go("/organizacion")
    assert "Planta A" in text and "Mantenimiento" in text

    week = {f"d{n}": "1" for n in range(1, 6)}
    week.update({f"start{n}": "08:00" for n in range(1, 8)})
    week.update({f"end{n}": "17:00" for n in range(1, 8)})
    week.update({f"break{n}": "60" for n in range(1, 8)})
    _, text = admin.post("/horarios", {"clave": "VACIO", "nombre": "Sin días"}, 422)
    assert "al menos un día" in text
    admin.post("/horarios", {"clave": "mat-01", "nombre": "Matutino", **week})
    admin.post("/horarios", {"clave": "MAT-01", "nombre": "Repetido", **week}, 422)
    night = {**week, **{f"start{n}": "22:00" for n in range(1, 8)}, **{f"end{n}": "06:00" for n in range(1, 8)},
             **{f"break{n}": "30" for n in range(1, 8)}}
    admin.post("/horarios", {"clave": "NOC-01", "nombre": "Nocturno", **night})
    admin.post("/horarios", {"clave": "MAL", "nombre": "Mal", **{**week, "break1": "600"}}, 422)
    _, text = admin.go("/horarios")
    assert "40 h por semana" in text and "37 h 30 min por semana" in text and "(día siguiente)" in text
    schedule = re.search(rf'/horarios/({UUID})/versiones', text).group(1)
    admin.post(f"/horarios/{schedule}/versiones", {**week, "d6": "1"})
    _, text = admin.go("/horarios")
    assert "v2" in text and "48 h por semana" in text
    print("OK · clientes, centros con zona IANA, proyectos vinculados y horarios versionados", flush=True)

    person = dict(name="Persona Uno", curp="AAAA010101HABCDE00", position="Técnico", hired_on="2024-01-15",
                  notice_version="v1", delivered_on="2024-01-15", evidence_ref="acuse-1")
    _, text = admin.post("/empleados", {**person, "curp": "INVALIDA"}, 422)
    assert "Revisa: CURP" in text and "INVALIDA" not in text
    _, text = admin.post("/empleados", {**person, "hired_on": str(today + timedelta(days=2))}, 422)
    assert "no pueden ser futuras" in text
    response, _ = admin.post("/empleados", person)
    emp1 = re.search(UUID, location(response)).group(0)

    header = "nombre,curp,puesto,fecha_ingreso,version_aviso,fecha_entrega_aviso,referencia_evidencia\r\n"
    rows = ["Persona Dos,AAAA010101HABCDE01,Supervisor,2024-02-01,v1,2024-02-01,acuse-2",
            "Persona Mala,NO-ES-CURP,Puesto,2024-02-01,v1,2024-02-01,acuse-3",
            "Persona Doble,AAAA010101HABCDE01,Puesto,2024-02-01,v1,2024-02-01,acuse-4",
            f"Persona Futura,AAAA010101HABCDE02,Puesto,{today + timedelta(days=3)},v1,2024-02-01,acuse-5",
            "Persona Corta,AAAA010101HABCDE03"]
    csv = header + "\r\n".join(rows) + "\r\n"
    admin.post("/empleados/importar", {"modo": "importar"}, 422, upload="a,b\r\n1,2\r\n")
    _, text = admin.post("/empleados/importar", {"modo": "validar"}, 200, upload=csv)
    assert "1 de 5 filas válidas" in text and "CURP repetida dentro del archivo" in text
    assert "Número de columnas" in text and "NO-ES-CURP" not in text and "HABCDE01" not in text
    _, text = admin.go("/empleados?estado=todos")
    assert "Persona Dos" not in text
    _, text = admin.post("/empleados/importar", {"modo": "importar"}, 200, upload=csv)
    assert "1 de 5 filas registradas" in text and "4 con error" in text
    _, text = admin.post("/empleados/importar", {"modo": "importar"}, 200, upload=header + rows[0] + "\r\n")
    assert "0 de 1 filas registradas" in text and "Revisar identidad" in text
    _, text = admin.go("/empleados?q=dos")
    emp2 = re.search(rf'/empleados/({UUID})">Persona Dos', text).group(1)
    assert "Persona Uno" not in text
    print("OK · alta individual, importación con errores por fila sin eco de datos y búsqueda", flush=True)

    _, text = admin.go(f"/empleados/{emp1}")
    project, mat = option(text, "Mantenimiento"), re.search(rf'<option value="({UUID})">MAT-01 v2', text).group(1)
    base = {"modalidad": "presencial", "horario": mat, "desde": str(today), "proyecto": project}
    _, text = admin.post(f"/empleados/{emp1}/asignaciones", base, 422)
    assert "requiere centro" in text
    _, text = admin.post(f"/empleados/{emp1}/asignaciones", {**base, "centro": site_b}, 422)
    assert "no está vinculado" in text
    admin.post(f"/empleados/{emp1}/asignaciones", {**base, "desde": "2020-01-01", "centro": site_a}, 422)
    admin.post(f"/empleados/{emp1}/asignaciones", {**base, "centro": site_a})
    _, text = admin.post(f"/empleados/{emp1}/asignaciones", {**base, "centro": site_a}, 422)
    assert "Ya existe una asignación" in text
    admin.post(f"/empleados/{emp1}/asignaciones", {"modalidad": "teletrabajo", "horario": mat, "desde": str(today),
                                                   "hasta": str(today + timedelta(days=30))})
    _, text = admin.go(f"/empleados/{emp1}")
    assert text.count("Vigente") == 2 and "MAT-01 v2" in text and "Teletrabajo" in text
    remote = re.findall(rf'/asignaciones/({UUID})/terminar', text)
    print("OK · asignación por centro, proyecto vinculado, horario versionado y teletrabajo", flush=True)

    _, text = admin.post("/usuarios", {"empleado": emp2, "usuario": "jefe", "rol": "supervisor"}, 422)
    assert "Solo el supervisor" in text
    _, text = admin.post("/usuarios", {"empleado": emp2, "usuario": "jefe", "rol": "supervisor", "centro": site_a}, 200)
    code = re.search(r"Código de invitación: <code>([^<]+)</code>", text).group(1)
    assert "<code>demo-a</code>" in text
    boss = Browser()
    _, text = boss.go("/activar", dict(empresa="demo-a", usuario="jefe", codigo=code, password=password,
                                       password2=password + "x"), 422)
    _, text = boss.go("/activar", dict(empresa="demo-a", usuario="jefe", codigo=code, password=password,
                                       password2=password))
    seed = re.search(r"<p><code>([A-Z2-7]+)</code></p>", text).group(1)
    boss.go("/activar", dict(empresa="demo-a", usuario="jefe", codigo=code, password=password,
                             password2=password), 401)
    boss.login("demo-a", "jefe", seed)
    _, text = boss.go("/")
    assert "Mi equipo asignado hoy" in text and "Persona Uno" in text
    _, text = boss.go("/empleados")
    assert "Persona Uno" in text and "Persona Dos" in text
    boss.go(f"/empleados/{emp1}")
    for path in ("/usuarios", "/organizacion", "/horarios", "/empleados/importar"):
        boss.go(path, status=403)
    boss.post("/clientes", {"nombre": "No"}, 403)
    boss.post(f"/empleados/{emp1}/baja", {"fecha": str(today), "motivo": "No"}, 403)

    _, text = admin.go("/usuarios")
    account = re.search(rf'/usuarios/({UUID})/roles', text).group(1)
    admin.post(f"/usuarios/{account}/roles", {"rol": "auditor"})
    _, text = admin.post(f"/usuarios/{account}/roles", {"rol": "auditor"}, 422)
    assert "ya tiene ese rol" in text
    _, text = boss.go("/")
    assert "Empleados activos" in text and "Auditoría" in text and "Supervisión" in text
    boss.go("/horarios")
    boss.post("/horarios", {"clave": "NO", "nombre": "No", **week}, 403)
    _, text = admin.go("/usuarios")
    grant = re.findall(rf'/roles/({UUID})/revocar', text)
    assert len(grant) == 2
    print("OK · invitación web, activación TOTP, supervisor acotado y varios roles por cuenta", flush=True)

    other.go(f"/empleados/{emp1}", status=404)
    other.post(f"/empleados/{emp1}/baja", {"fecha": str(today), "motivo": "x"}, 404)
    other.post(f"/empleados/{emp1}/asignaciones", base, 404)
    other.post(f"/usuarios/{account}/roles", {"rol": "rh"}, 422)
    other.post(f"/roles/{grant[0]}/revocar", status=422)
    _, text = other.go("/empleados?estado=todos")
    assert "Persona" not in text
    print("OK · aislamiento entre empresas en lectura y escritura", flush=True)

    admin.post(f"/asignaciones/{remote[0]}/terminar", {"ultimo": str(today)})
    _, text = admin.post(f"/empleados/{emp2}/baja", {"fecha": str(today + timedelta(days=1)), "motivo": "x"}, 422)
    assert "entre el ingreso y hoy" in text
    admin.post(f"/empleados/{emp2}/baja", {"fecha": str(today), "motivo": ""}, 422)
    admin.post(f"/empleados/{emp2}/baja", {"fecha": str(today), "motivo": "Renuncia voluntaria"})
    _, text = admin.go(f"/empleados/{emp2}")
    assert "Renuncia voluntaria" in text and f"Baja {today.strftime('%d/%m/%Y')}" in text
    boss.go("/", status=303)
    _, text = admin.go("/empleados/plantilla.csv")
    assert text.startswith("nombre,curp,")
    _, text = admin.go("/mi")
    assert "no está vinculada" in text
    admin.post("/salir")
    assert admin.cookie is None
    admin.go("/", status=303)
    print("OK · cierre de asignación, baja con fecha local y motivo, revocación y cierre de sesión")


process = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", "8902", "--no-access-log"])
try:
    for _ in range(60):
        try:
            with urlopen(BASE + "/health", timeout=2):
                break
        except URLError:
            time.sleep(.2)
    run()
finally:
    process.terminate()
    process.wait(timeout=10)
