"""Organización, horarios y asignaciones. La web y futuras APIs llaman a estas funciones."""
from datetime import date, time, timedelta
import re

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from .security import audit

SITE_KINDS = {"planta": "Planta", "oficina": "Oficina", "instalacion_cliente": "Instalación de cliente",
              "obra": "Obra", "campo": "Campo"}
MODALITIES = {"presencial": "Presencial", "hibrida": "Híbrida", "teletrabajo": "Teletrabajo",
              "campo": "Campo o itinerante"}
WEEKDAYS = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
ZONES = ["America/Mexico_City", "America/Monterrey", "America/Merida", "America/Cancun",
         "America/Matamoros", "America/Chihuahua", "America/Ciudad_Juarez", "America/Ojinaga",
         "America/Mazatlan", "America/Bahia_Banderas", "America/Hermosillo", "America/Tijuana"]


def clean(value, label, limit=160):
    value = (value or "").strip()
    if not value or len(value) > limit:
        raise HTTPException(422, f"{label}: requerido, hasta {limit} caracteres")
    return value


def clients(db):
    return db.execute("SELECT id,name FROM hora.client ORDER BY name,id").fetchall()


def create_client(db, u, name):
    row = db.execute("INSERT INTO hora.client(company_id,name) VALUES (%s,%s) RETURNING id",
                     (u["company_id"], clean(name, "Nombre del cliente"))).fetchone()
    audit(db, u["company_id"], u["id"], "client.created", row["id"])
    return row["id"]


def sites(db):
    return db.execute("""SELECT s.id,s.name,s.kind,s.timezone,
            string_agg(c.name, ', ' ORDER BY c.name) clients,
            (SELECT f.id FROM hora.fence f WHERE (f.company_id,f.site_id)=(s.company_id,s.id)
             AND upper_inf(f.valid) LIMIT 1) fence_id
        FROM hora.site s LEFT JOIN hora.client_site cs ON (cs.company_id,cs.site_id)=(s.company_id,s.id)
        LEFT JOIN hora.client c ON (c.company_id,c.id)=(cs.company_id,cs.client_id)
        GROUP BY s.company_id,s.id ORDER BY s.name,s.id""").fetchall()


def valid_zone(db, zone):
    if not db.execute("SELECT 1 FROM pg_timezone_names WHERE name=%s", (zone,)).fetchone():
        raise HTTPException(422, "Zona horaria IANA no reconocida")
    return zone


def create_site(db, u, name, kind, zone, client_id):
    if kind not in SITE_KINDS:
        raise HTTPException(422, "Tipo de centro no válido")
    if client_id and not db.execute("SELECT 1 FROM hora.client WHERE id=%s", (client_id,)).fetchone():
        raise HTTPException(404, "Cliente no disponible")
    site = db.execute("""INSERT INTO hora.site(company_id,name,timezone,kind) VALUES (%s,%s,%s,%s)
        RETURNING id""", (u["company_id"], clean(name, "Nombre del centro"), valid_zone(db, zone), kind)
    ).fetchone()["id"]
    if client_id:
        db.execute("INSERT INTO hora.client_site(company_id,client_id,site_id) VALUES (%s,%s,%s)",
                   (u["company_id"], client_id, site))
    audit(db, u["company_id"], u["id"], "site.created", site)
    return site


def projects(db):
    return db.execute("""SELECT p.id,p.name,
            (SELECT string_agg(c.name, ', ' ORDER BY c.name) FROM hora.client_project cp
             JOIN hora.client c ON (c.company_id,c.id)=(cp.company_id,cp.client_id)
             WHERE (cp.company_id,cp.project_id)=(p.company_id,p.id)) clients,
            (SELECT string_agg(s.name, ', ' ORDER BY s.name) FROM hora.project_site ps
             JOIN hora.site s ON (s.company_id,s.id)=(ps.company_id,ps.site_id)
             WHERE (ps.company_id,ps.project_id)=(p.company_id,p.id)) sites
        FROM hora.project p ORDER BY p.name,p.id""").fetchall()


def create_project(db, u, name, client_id, site_ids):
    co = u["company_id"]
    if not client_id or not db.execute("SELECT 1 FROM hora.client WHERE id=%s", (client_id,)).fetchone():
        raise HTTPException(422, "Selecciona el cliente del proyecto")
    site_ids = sorted(set(site_ids))
    if len(db.execute("SELECT id FROM hora.site WHERE id = ANY(%s)", (site_ids,)).fetchall()) != len(site_ids):
        raise HTTPException(404, "Centro no disponible")
    project = db.execute("INSERT INTO hora.project(company_id,name) VALUES (%s,%s) RETURNING id",
                         (co, clean(name, "Nombre del proyecto"))).fetchone()["id"]
    db.execute("INSERT INTO hora.client_project(company_id,client_id,project_id) VALUES (%s,%s,%s)",
               (co, client_id, project))
    for site in site_ids:
        db.execute("INSERT INTO hora.project_site(company_id,project_id,site_id) VALUES (%s,%s,%s)",
                   (co, project, site))
    audit(db, co, u["id"], "project.created", project)
    return project


def parse_days(form):
    """Un bloque por día. Si la salida no es posterior a la entrada, termina al día siguiente."""
    days = []
    for number in range(1, 8):
        if not form.get(f"d{number}"):
            continue
        try:
            start = time.fromisoformat(form.get(f"start{number}", ""))
            end = time.fromisoformat(form.get(f"end{number}", ""))
            pause = int(form.get(f"break{number}") or 0)
        except ValueError:
            raise HTTPException(422, f"{WEEKDAYS[number-1]}: revisa entrada, salida y descanso") from None
        minutes = (end.hour * 60 + end.minute - start.hour * 60 - start.minute) % 1440 or 1440
        if not 0 <= pause < minutes or start.second or end.second:
            raise HTTPException(422, f"{WEEKDAYS[number-1]}: el descanso debe ser menor al bloque")
        days.append({"day": number, "start": start.strftime("%H:%M"), "end": end.strftime("%H:%M"),
                     "break": pause})
    if not days:
        raise HTTPException(422, "Marca al menos un día laborable")
    return days


def planned_minutes(day):
    start, end = (int(x[:2]) * 60 + int(x[3:]) for x in (day["start"], day["end"]))
    return ((end - start) % 1440 or 1440) - day["break"]


def schedules(db):
    rows = db.execute("""SELECT s.id,s.code,s.name,v.id version_id,v.version,v.days,v.recorded_at
        FROM hora.schedule s JOIN LATERAL (SELECT * FROM hora.schedule_version x
            WHERE (x.company_id,x.schedule_id)=(s.company_id,s.id) ORDER BY version DESC LIMIT 1) v ON true
        ORDER BY s.code""").fetchall()
    for row in rows:
        row["weekly_minutes"] = sum(planned_minutes(d) for d in row["days"])
    return rows


def create_schedule(db, u, code, name, days):
    code = (code or "").strip().upper()
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9_-]{0,19}", code):
        raise HTTPException(422, "Clave: letras, números, guion o guion bajo, hasta 20")
    if db.execute("SELECT 1 FROM hora.schedule WHERE code=%s", (code,)).fetchone():
        raise HTTPException(409, "Ya existe un horario con esa clave")
    schedule = db.execute("INSERT INTO hora.schedule(company_id,code,name) VALUES (%s,%s,%s) RETURNING id",
                          (u["company_id"], code, clean(name, "Nombre del horario"))).fetchone()["id"]
    add_version(db, u, schedule, days)
    return schedule


def add_version(db, u, schedule_id, days):
    if not db.execute("SELECT 1 FROM hora.schedule WHERE id=%s", (schedule_id,)).fetchone():
        raise HTTPException(404, "Horario no disponible")
    row = db.execute("""INSERT INTO hora.schedule_version(company_id,schedule_id,version,days,actor_ref)
        SELECT %s,%s,coalesce(max(version),0)+1,%s,%s FROM hora.schedule_version WHERE schedule_id=%s
        RETURNING id,version""", (u["company_id"], schedule_id, Jsonb(days), str(u["id"]), schedule_id)).fetchone()
    audit(db, u["company_id"], u["id"], "schedule.versioned", row["id"])
    return row


def assignments(db, u, employment_id):
    return db.execute("""SELECT a.id,a.modality,lower(a.valid) valid_from,upper(a.valid)-1 valid_to,
            a.valid @> %s::date current,s.name site,p.name project,h.code schedule,v.version,a.planning
        FROM hora.assignment a
        LEFT JOIN hora.site s ON (s.company_id,s.id)=(a.company_id,a.site_id)
        LEFT JOIN hora.project p ON (p.company_id,p.id)=(a.company_id,a.project_id)
        LEFT JOIN hora.schedule h ON (h.company_id,h.id)=(a.company_id,a.schedule_id)
        LEFT JOIN hora.schedule_version v ON (v.company_id,v.id)=(a.company_id,a.schedule_version_id)
        WHERE a.employment_id=%s ORDER BY lower(a.valid) DESC,a.id""", (u["today"], employment_id)).fetchall()


def create_assignment(db, u, employment_id, site_id, project_id, modality, schedule_id, valid_from, valid_to,
                      planning="horario"):
    co = u["company_id"]
    if employment_id == u["employment_id"]:
        raise HTTPException(403, "Otra persona debe registrar tus asignaciones")
    if modality not in MODALITIES:
        raise HTTPException(422, "Modalidad no válida")
    if planning not in ("horario", "rol", "libre"):
        raise HTTPException(422, "Planificación no válida")
    if not site_id and modality in ("presencial", "hibrida"):
        raise HTTPException(422, "La modalidad presencial o híbrida requiere centro de trabajo")
    employment = db.execute("SELECT hired_on FROM hora.employment WHERE id=%s AND ended_on IS NULL FOR SHARE",
                            (employment_id,)).fetchone()
    if not employment:
        raise HTTPException(404, "Relación no disponible")
    if valid_from < employment["hired_on"] or (valid_to and valid_to < valid_from):
        raise HTTPException(422, "Revisa las fechas: inicio desde el ingreso y fin posterior al inicio")
    if site_id and not db.execute("SELECT 1 FROM hora.site WHERE id=%s", (site_id,)).fetchone():
        raise HTTPException(404, "Centro no disponible")
    if project_id and not db.execute("SELECT 1 FROM hora.project WHERE id=%s", (project_id,)).fetchone():
        raise HTTPException(404, "Proyecto no disponible")
    if site_id and project_id and not db.execute(
            "SELECT 1 FROM hora.project_site WHERE project_id=%s AND site_id=%s", (project_id, site_id)).fetchone():
        raise HTTPException(422, "El proyecto no está vinculado a ese centro de trabajo")
    version = None
    if planning == "horario":
        version = db.execute("""SELECT id FROM hora.schedule_version WHERE schedule_id=%s
            ORDER BY version DESC LIMIT 1""", (schedule_id,)).fetchone()
        if not version:
            raise HTTPException(422, "Selecciona un horario")
    else:
        schedule_id = None
    upper = valid_to + timedelta(days=1) if valid_to else None
    if db.execute("""SELECT 1 FROM hora.assignment WHERE employment_id=%s
        AND site_id IS NOT DISTINCT FROM %s AND project_id IS NOT DISTINCT FROM %s
        AND valid && daterange(%s,%s)""", (employment_id, site_id, project_id, valid_from, upper)).fetchone():
        raise HTTPException(409, "Ya existe una asignación al mismo centro y proyecto en esas fechas")
    row = db.execute("""INSERT INTO hora.assignment(company_id,employment_id,project_id,site_id,modality,
            schedule,valid,schedule_id,schedule_version_id,actor_ref,planning)
        VALUES (%s,%s,%s,%s,%s,'{}',daterange(%s,%s),%s,%s,%s,%s) RETURNING id""",
        (co, employment_id, project_id, site_id, modality, valid_from, upper, schedule_id,
         version["id"] if version else None, str(u["id"]), planning)).fetchone()
    audit(db, co, u["id"], "assignment.created", row["id"])
    return row["id"]


def end_assignment(db, u, assignment_id, last_day: date):
    row = db.execute("""SELECT employment_id,lower(valid) start,upper(valid) upper FROM hora.assignment
        WHERE id=%s""", (assignment_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Asignación no disponible")
    if row["employment_id"] == u["employment_id"]:
        raise HTTPException(403, "Otra persona debe cerrar tus asignaciones")
    upper = last_day + timedelta(days=1)
    if last_day < row["start"] or (row["upper"] and upper >= row["upper"]):
        raise HTTPException(422, "El último día debe estar dentro de la vigencia actual")
    db.execute("UPDATE hora.assignment SET valid=daterange(lower(valid),%s) WHERE id=%s", (upper, assignment_id))
    audit(db, u["company_id"], u["id"], "assignment.ended", assignment_id)
    return row["employment_id"]
