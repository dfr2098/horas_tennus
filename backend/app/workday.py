"""Marcas, cálculo de jornada y horas extra. La web y los canales llaman a estas funciones."""
from datetime import date, datetime, time, timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from .leave import REST_RUN, approved_days, holiday_days, longest_run
from .security import audit, has

H = 3600
ACTIONS = {"entrada": "shift.started", "pausa": "break.started", "regreso": "break.ended", "salida": "shift.ended"}
DONE = {"entrada": "Entrada registrada", "pausa": "Pausa iniciada", "regreso": "Pausa terminada",
        "salida": "Salida registrada"}
DAY_TYPES = {"diurna": "Diurna", "nocturna": "Nocturna", "mixta": "Mixta"}
OVERTIME = {"doble": "Dobles", "triple": "Triples", "exceso": "Exceso legal", "emergencia": "Siniestro"}
PLANNING = {"horario": "Horario semanal", "rol": "Rol de turnos", "libre": "Sin horario fijo"}
AUTH_KINDS = {"extra": "Horas extra", "siniestro": "Siniestro o riesgo inminente (art. 65)"}


def week_start(day):
    return day - timedelta(days=day.weekday())


# Cálculo puro


def night_seconds(spans, zone):
    """Tiempo trabajado entre 20:00 y 06:00 locales (art. 60)."""
    total = 0
    for start, end in spans:
        day = start.astimezone(zone).date() - timedelta(days=1)
        while day <= end.astimezone(zone).date():
            low = datetime.combine(day, time(20), zone)
            high = datetime.combine(day + timedelta(days=1), time(6), zone)
            total += max(0, (min(end, high) - max(start, low)).total_seconds())
            day += timedelta(days=1)
    return int(total)


def day_type(night, threshold=3.5):
    return "nocturna" if night >= threshold * H else "mixta" if night > 0 else "diurna"


def policy_at(policies, day, fallback=None):
    for low, high, params, policy_id in policies:
        if low <= day and (high is None or day < high):
            return params, policy_id
    if fallback:
        return fallback
    raise HTTPException(422, f"No hay política de jornada vigente para {day:%d/%m/%Y}")


def week_limits(policies, work_date):
    """Prorratea por días si la semana cruza un cambio anual de límites."""
    current = policy_at(policies, work_date)
    days = [policy_at(policies, week_start(work_date) + timedelta(days=i), current)[0] for i in range(7)]
    return dict(params=current[0], policy_id=current[1], weekly=sum(d["weekly"] for d in days) * H / 7,
                extra_weekly=sum(d["extra_weekly"] for d in days) * H / 7)


def classify(worked, night, work_date, prior, limits, emergency=False):
    """Reparte el tiempo trabajado de una jornada en ordinario y tipos de tiempo extraordinario.

    prior resume jornadas anteriores de la misma semana: ordinary, worked y overtime por tipo,
    con day_* para la misma fecha laboral y doble_dates con las fechas que ya tienen dobles.
    """
    p = limits["params"]
    kind = day_type(night, p.get("mixed_night", 3.5))
    daily = p["daily"][kind] * H
    ordinary = max(0, min(worked, daily - prior["day_ordinary"], limits["weekly"] - prior["ordinary"]))
    extra = worked - ordinary
    result = dict(day_type=kind, ordinary=int(ordinary), doble=0, triple=0, exceso=0, emergencia=0)
    if emergency:
        result["emergencia"] = int(extra)
        return result
    over_day = max(0, worked - max(0, p["daily_total"] * H - prior["day_worked"]))
    exceso = min(extra, over_day)
    rest = extra - exceso
    days = prior["doble_dates"]
    doble = 0
    if work_date in days or len(days) < p["extra_days"]:
        doble = max(0, min(rest, p["extra_daily"] * H - prior["day_doble"], limits["extra_weekly"] - prior["doble"]))
    triple = max(0, min(rest - doble, p["triple_weekly"] * H - prior["triple"]))
    result.update(doble=int(doble), triple=int(triple), exceso=int(exceso + rest - doble - triple))
    return result


def spans_of(events, end):
    """Intervalos de trabajo y pausa a partir de las marcas ordenadas de una jornada."""
    start = events[0]["occurred_at"]
    work, pauses, paused = [], [], None
    cursor = start
    for event in events[1:]:
        at = event["occurred_at"]
        if event["kind"] == "break.started" and paused is None:
            work.append((cursor, at))
            paused = at
        elif event["kind"] == "break.ended" and paused is not None:
            pauses.append((paused, at))
            cursor, paused = at, None
    if paused is not None:
        pauses.append((paused, end))
    else:
        work.append((cursor, end))
    return [s for s in work if s[1] > s[0]], [s for s in pauses if s[1] > s[0]]


# Datos


def policies(db):
    return [(r["low"], r["high"], r["parameters"], r["id"]) for r in db.execute(
        """SELECT lower(valid) low,upper(valid) high,parameters,id FROM hora.policy
           WHERE code='mx-jornada' ORDER BY lower(valid)""").fetchall()]


def zone_for(db, assignment_id):
    row = db.execute("""SELECT coalesce(s.timezone,c.timezone) tz FROM hora.assignment a
        JOIN hora.company c ON c.id=a.company_id
        LEFT JOIN hora.site s ON (s.company_id,s.id)=(a.company_id,a.site_id) WHERE a.id=%s""",
                     (assignment_id,)).fetchone()
    return row["tz"]


def open_shift(db, employment_id):
    start = db.execute("""SELECT e.id,e.occurred_at,e.work_date,e.timezone,e.site_id,e.details FROM hora.event e
        WHERE e.employment_id=%s AND e.kind='shift.started' AND NOT EXISTS (
            SELECT FROM hora.event x WHERE (x.company_id,x.employment_id)=(e.company_id,e.employment_id)
              AND x.kind='shift.ended' AND x.details->>'shift'=e.id::text)
        ORDER BY e.occurred_at DESC LIMIT 1""", (employment_id,)).fetchone()
    if not start:
        return None
    last = db.execute("""SELECT kind,occurred_at FROM hora.event WHERE employment_id=%s AND details->>'shift'=%s
        AND kind IN ('break.started','break.ended') ORDER BY occurred_at DESC,recorded_at DESC LIMIT 1""",
                      (employment_id, str(start["id"]))).fetchone()
    start["paused"] = bool(last and last["kind"] == "break.started")
    return start


def active_assignments(db, employment_id, day):
    return db.execute("""SELECT a.id,a.modality,a.planning,s.name site,p.name project FROM hora.assignment a
        LEFT JOIN hora.site s ON (s.company_id,s.id)=(a.company_id,a.site_id)
        LEFT JOIN hora.project p ON (p.company_id,p.id)=(a.company_id,a.project_id)
        WHERE a.employment_id=%s AND a.valid @> %s::date ORDER BY s.name NULLS LAST,p.name,a.id""",
                      (employment_id, day)).fetchall()


def record_mark(db, u, employment_id, action, operation_id, assignment_id=None, at=None,
                lon=None, lat=None, accuracy_m=None):
    """Registra una marca con hora del servidor. La ubicación es opcional y nunca bloquea el registro."""
    from . import territory
    if action not in ACTIONS:
        raise HTTPException(422, "Marca no válida")
    if employment_id != u["employment_id"] and at is None:
        raise HTTPException(403, "Solo la persona titular registra sus marcas")
    co, kind = u["company_id"], ACTIONS[action]
    db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (str(employment_id),))
    same = db.execute("SELECT id,folio,employment_id,occurred_at FROM hora.event WHERE operation_id=%s AND kind=%s",
                      (operation_id, kind)).fetchone()
    if same:
        if same["employment_id"] != employment_id:
            raise HTTPException(409, "Operación no válida, recarga la página")
        return {**same, "repeated": True}
    if not db.execute("SELECT 1 FROM hora.employment WHERE id=%s AND ended_on IS NULL", (employment_id,)).fetchone():
        raise HTTPException(404, "Relación no disponible")
    now = at or db.execute("SELECT clock_timestamp() t").fetchone()["t"]
    last = db.execute("SELECT max(occurred_at) t FROM hora.event WHERE employment_id=%s", (employment_id,)).fetchone()["t"]
    if last and now < last:
        raise HTTPException(409, "La marca es anterior a la última registrada")
    shift = open_shift(db, employment_id)
    if action == "entrada":
        if shift:
            raise HTTPException(409, "Ya tienes una jornada abierta. Registra la salida primero")
        if not assignment_id:
            raise HTTPException(422, "Selecciona la asignación")
        zone = zone_for(db, assignment_id)
        work_date = now.astimezone(ZoneInfo(zone)).date()
        assigned = db.execute("""SELECT site_id FROM hora.assignment WHERE id=%s AND employment_id=%s
            AND valid @> %s::date""", (assignment_id, employment_id, work_date)).fetchone()
        if not assigned:
            raise HTTPException(422, "No tienes esa asignación vigente hoy")
        site, details = assigned["site_id"], {"assignment": str(assignment_id)}
    else:
        if not shift:
            raise HTTPException(409, "No tienes una jornada abierta")
        if action == "pausa" and shift["paused"]:
            raise HTTPException(409, "Ya estás en pausa")
        if action == "regreso" and not shift["paused"]:
            raise HTTPException(409, "No tienes una pausa abierta")
        zone, work_date, site = shift["timezone"], shift["work_date"], shift["site_id"]
        details = {"shift": str(shift["id"]), "assignment": shift["details"].get("assignment")}
    spatial = territory.evaluate_location(db, lon, lat, accuracy_m, site, now)
    details["spatial"] = spatial["spatial"]
    policy = policy_at(policies(db), work_date)[1]
    row = db.execute("""WITH n AS (SELECT hora.uuid_v7() id)
        INSERT INTO hora.event(company_id,id,employment_id,operation_id,kind,folio,actor_ref,channel,policy_id,
            site_id,fence_id,location,h3,validation,occurred_at,received_at,work_date,timezone,details)
        SELECT %s,n.id,%s,%s,%s,'W-'||upper(replace(n.id::text,'-','')),%s,'web',%s,%s,%s,%s,%s,%s,
            %s,%s,%s,%s,%s FROM n RETURNING id,folio,occurred_at,validation""",
        (co, employment_id, operation_id, kind, str(u["id"]), policy, spatial["site_id"], spatial["fence_id"],
         spatial["location"], spatial["h3"], spatial["validation"], now, now, work_date, zone,
         Jsonb(details))).fetchone()
    if action == "salida":
        close_shift(db, co, employment_id, shift["id"], str(u["id"]))
    return {**row, "repeated": False}


def prior_week(db, employment_id, work_date, started_at):
    ws = week_start(work_date)
    rows = db.execute("""WITH r AS (SELECT DISTINCT ON (shift_id) * FROM hora.shift_revision
            WHERE employment_id=%s AND work_date >= %s AND work_date < %s AND started_at < %s
            ORDER BY shift_id,revision DESC)
        SELECT r.id,r.work_date,r.ordinary_seconds,r.worked_seconds,o.kind,o.seconds FROM r
        LEFT JOIN hora.overtime o ON (o.company_id,o.revision_id)=(r.company_id,r.id)""",
        (employment_id, ws, ws + timedelta(days=7), started_at)).fetchall()
    prior = dict(ordinary=0, doble=0, triple=0, day_ordinary=0, day_worked=0, day_doble=0, doble_dates=set())
    seen = set()
    for r in rows:
        if r["id"] not in seen:
            seen.add(r["id"])
            prior["ordinary"] += r["ordinary_seconds"]
            if r["work_date"] == work_date:
                prior["day_ordinary"] += r["ordinary_seconds"]
                prior["day_worked"] += r["worked_seconds"]
        if r["kind"] in ("doble", "triple"):
            prior[r["kind"]] += r["seconds"]
        if r["kind"] == "doble":
            prior["doble_dates"].add(r["work_date"])
            if r["work_date"] == work_date:
                prior["day_doble"] += r["seconds"]
    return prior


def close_shift(db, co, employment_id, shift_id, actor):
    events = db.execute("""SELECT id,kind,occurred_at,work_date,timezone FROM hora.event WHERE employment_id=%s
        AND (id=%s OR details->>'shift'=%s) ORDER BY occurred_at,recorded_at""",
                        (employment_id, shift_id, str(shift_id))).fetchall()
    start, end = events[0], events[-1]
    work, pauses = spans_of(events[:-1], end["occurred_at"])
    worked = int(sum((b - a).total_seconds() for a, b in work))
    paused = int(sum((b - a).total_seconds() for a, b in pauses))
    night = night_seconds(work, ZoneInfo(start["timezone"]))
    limits = week_limits(policies(db), start["work_date"])
    emergency = bool(db.execute("""SELECT 1 FROM hora.overtime_authorization WHERE employment_id=%s
        AND work_date=%s AND kind='siniestro' AND recorded_at <= %s""",
        (employment_id, start["work_date"], end["occurred_at"])).fetchone())
    result = classify(worked, night, start["work_date"], prior_week(db, employment_id, start["work_date"],
                      start["occurred_at"]), limits, emergency)
    extra = sum(result[k] for k in OVERTIME)
    revision = db.execute("""INSERT INTO hora.shift_revision(company_id,employment_id,shift_id,revision,policy_id,
            started_at,ended_at,ordinary_seconds,extra_seconds,work_date,timezone,day_type,worked_seconds,
            break_seconds,night_seconds,actor_ref)
        SELECT %s,%s,%s,coalesce(max(revision),0)+1,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s
        FROM hora.shift_revision WHERE employment_id=%s AND shift_id=%s RETURNING id""",
        (co, employment_id, shift_id, limits["policy_id"], start["occurred_at"], end["occurred_at"],
         result["ordinary"], extra, start["work_date"], start["timezone"], result["day_type"], worked, paused,
         night, actor, employment_id, shift_id)).fetchone()["id"]
    for event in events:
        db.execute("INSERT INTO hora.shift_event(company_id,employment_id,revision_id,event_id) VALUES (%s,%s,%s,%s)",
                   (co, employment_id, revision, event["id"]))
    for kind, spans in (("trabajo", work), ("pausa", pauses)):
        for a, b in spans:
            db.execute("INSERT INTO hora.segment(company_id,revision_id,kind,span) VALUES (%s,%s,%s,tstzrange(%s,%s))",
                       (co, revision, kind, a, b))
    for kind in OVERTIME:
        if result[kind]:
            db.execute("""INSERT INTO hora.overtime(company_id,employment_id,revision_id,policy_id,work_date,
                week_start,kind,seconds) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                (co, employment_id, revision, limits["policy_id"], start["work_date"],
                 week_start(start["work_date"]), kind, result[kind]))
    return revision


# Consulta


def visible(db, u):
    """None si la persona ve toda la empresa, o la lista de relaciones de su ámbito."""
    if has(u, "admin", "rh", "auditor"):
        return None
    from .directory import employees
    return [r["employment_id"] for r in employees(db, u, limit=500, status="activos")]


def in_scope(db, u, employment_id, allow_self=False):
    ids = visible(db, u)
    if employment_id == u["employment_id"] and not allow_self:
        raise HTTPException(403, "Otra persona debe registrar esta operación sobre ti")
    if ids is not None and employment_id not in ids:
        raise HTTPException(404, "Empleado no disponible")
    if not db.execute("SELECT 1 FROM hora.employment WHERE id=%s AND ended_on IS NULL", (employment_id,)).fetchone():
        raise HTTPException(404, "Empleado no disponible")


def shifts(db, u, week, employment_ids=None):
    """Jornadas cerradas de la semana con horas extra y estado de autorización."""
    scope = visible(db, u)
    ids = employment_ids if scope is None else [i for i in (employment_ids or scope) if i in scope]
    rows = db.execute("""WITH r AS (SELECT DISTINCT ON (shift_id) * FROM hora.shift_revision
            WHERE work_date >= %(w)s AND work_date < %(w)s::date + 7
              AND (%(all)s OR employment_id = ANY(%(ids)s)) ORDER BY shift_id,revision DESC)
        SELECT r.*,p.name,
            coalesce(sum(o.seconds) FILTER (WHERE o.kind='doble'),0) doble,
            coalesce(sum(o.seconds) FILTER (WHERE o.kind='triple'),0) triple,
            coalesce(sum(o.seconds) FILTER (WHERE o.kind='exceso'),0) exceso,
            coalesce(sum(o.seconds) FILTER (WHERE o.kind='emergencia'),0) emergencia,
            (SELECT coalesce(sum(max_minutes),0)*60 FROM hora.overtime_authorization a
             WHERE (a.company_id,a.employment_id,a.work_date)=(r.company_id,r.employment_id,r.work_date)
               AND a.kind='extra' AND a.recorded_at <= r.ended_at) authorized,
            EXISTS (SELECT FROM hora.overtime_authorization a
             WHERE (a.company_id,a.employment_id,a.work_date)=(r.company_id,r.employment_id,r.work_date)
               AND a.recorded_at > r.ended_at) late
        FROM r JOIN hora.employment e ON (e.company_id,e.id)=(r.company_id,r.employment_id)
        JOIN hora.person p ON (p.company_id,p.id)=(e.company_id,e.person_id)
        LEFT JOIN hora.overtime o ON (o.company_id,o.revision_id)=(r.company_id,r.id)
        GROUP BY r.company_id,r.id,r.employment_id,r.shift_id,r.revision,r.policy_id,r.started_at,r.ended_at,
            r.ordinary_seconds,r.extra_seconds,r.work_date,r.timezone,r.day_type,r.worked_seconds,r.break_seconds,
            r.night_seconds,r.actor_ref,r.recorded_at,p.name
        ORDER BY r.work_date DESC,r.started_at DESC""",
        {"w": week, "all": ids is None, "ids": ids or []}).fetchall()
    days = holiday_days(db, week, week + timedelta(days=6))
    for r in rows:
        r["holiday"] = days.get(r["work_date"])
        r["sunday"] = r["work_date"].isoweekday() == 7
    return rows


def auth_status(row):
    extra = row["doble"] + row["triple"] + row["exceso"]
    if not extra:
        return None
    if row["authorized"] >= extra:
        return "autorizada"
    return "parcial" if row["authorized"] else "sin autorizar"


def open_shifts(db, u, employment_ids=None):
    scope = visible(db, u)
    ids = employment_ids if scope is None else [i for i in (employment_ids or scope) if i in scope]
    return db.execute("""SELECT e.employment_id,e.occurred_at,e.work_date,p.name,
            extract(epoch FROM clock_timestamp()-e.occurred_at)::int elapsed
        FROM hora.event e JOIN hora.employment m ON (m.company_id,m.id)=(e.company_id,e.employment_id)
        JOIN hora.person p ON (p.company_id,p.id)=(m.company_id,m.person_id)
        WHERE e.kind='shift.started' AND (%(all)s OR e.employment_id = ANY(%(ids)s)) AND NOT EXISTS (
            SELECT FROM hora.event x WHERE (x.company_id,x.employment_id)=(e.company_id,e.employment_id)
              AND x.kind='shift.ended' AND x.details->>'shift'=e.id::text)
        ORDER BY e.occurred_at""", {"all": ids is None, "ids": ids or []}).fetchall()


def week_summary(db, employment_id, day):
    ws = week_start(day)
    limits = week_limits(policies(db), day)
    row = db.execute("""WITH r AS (SELECT DISTINCT ON (shift_id) * FROM hora.shift_revision
            WHERE employment_id=%s AND work_date >= %s AND work_date < %s ORDER BY shift_id,revision DESC)
        SELECT coalesce(sum(worked_seconds),0) worked,coalesce(sum(ordinary_seconds),0) ordinary,
               coalesce(sum(extra_seconds),0) extra FROM r""",
        (employment_id, ws, ws + timedelta(days=7))).fetchone()
    return dict(row, week=ws, limit=int(limits["weekly"]), extra_limit=int(limits["extra_weekly"]))


def alerts(db, u, day):
    """Avisos de límites para supervisión, solo dentro de su ámbito."""
    if not has(u, "supervisor"):
        return []
    from .directory import employees
    people = {r["employment_id"]: r["name"] for r in employees(db, u, limit=500, status="activos")}
    people.pop(u["employment_id"], None)
    if not people:
        return []
    found = []
    for r in shifts(db, u, week_start(day), list(people)):
        if auth_status(r) in ("sin autorizar", "parcial"):
            found.append((r["name"], f"Horas extra sin autorización el {r['work_date']:%d/%m}", "off"))
        if r["triple"]:
            found.append((r["name"], f"Superó el tope de horas dobles el {r['work_date']:%d/%m}", "off"))
        if r["exceso"]:
            found.append((r["name"], f"Exceso sobre el máximo legal el {r['work_date']:%d/%m}", "off"))
    for employment_id, name in people.items():
        summary = week_summary(db, employment_id, day)
        if summary["extra"] == 0 and summary["worked"] >= 0.8 * summary["limit"]:
            found.append((name, f"Cerca del límite semanal: {summary['worked'] / H:.1f} h de "
                                f"{summary['limit'] / H:.1f} h", ""))
    zone = ZoneInfo(u["timezone"])
    for s in open_shifts(db, u, list(people)):
        if s["elapsed"] > 12 * H:
            found.append((s["name"], f"Jornada abierta desde el {s['occurred_at'].astimezone(zone):%d/%m %H:%M}", "off"))
    since = day - timedelta(days=2 * REST_RUN - 1)
    worked = {}
    for r in db.execute("""SELECT DISTINCT employment_id,work_date FROM hora.event WHERE kind='shift.started'
            AND employment_id = ANY(%s) AND work_date BETWEEN %s AND %s""", (list(people), since, day)).fetchall():
        worked.setdefault(r["employment_id"], set()).add(r["work_date"])
    away = approved_days(db, list(worked), since, day)
    for employment_id, dates in worked.items():
        run = longest_run(dates)
        if run[2] >= REST_RUN:
            found.append((people[employment_id], f"{run[2]} días seguidos trabajados, del {run[0]:%d/%m} al "
                                                 f"{run[1]:%d/%m}, sin día de descanso (art. 69)", "off"))
        for d in sorted(dates & away.get(employment_id, set())):
            found.append((people[employment_id], f"Trabajó el {d:%d/%m} con una ausencia aprobada", "off"))
    return found


# Autorizaciones


def authorize(db, u, employment_id, work_date, minutes, kind, reason):
    if kind not in AUTH_KINDS:
        raise HTTPException(422, "Tipo de autorización no válido")
    if not 1 <= minutes <= 720:
        raise HTTPException(422, "Autoriza de 1 minuto a 12 horas")
    in_scope(db, u, employment_id)
    if work_date < u["today"] - timedelta(days=7):
        raise HTTPException(422, "Solo se autorizan fechas de los últimos siete días o futuras")
    row = db.execute("""INSERT INTO hora.overtime_authorization(company_id,employment_id,work_date,kind,max_minutes,
        reason,actor_ref) VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
        (u["company_id"], employment_id, work_date, kind, minutes, reason, str(u["id"]))).fetchone()
    audit(db, u["company_id"], u["id"], "overtime.authorized", row["id"])
    return row["id"]


def authorizations(db, u, week):
    scope = visible(db, u)
    return db.execute("""SELECT a.*,p.name,coalesce(ac.login_ref,a.actor_ref) actor FROM hora.overtime_authorization a
        JOIN hora.employment e ON (e.company_id,e.id)=(a.company_id,a.employment_id)
        JOIN hora.person p ON (p.company_id,p.id)=(e.company_id,e.person_id)
        LEFT JOIN hora.account ac ON ac.company_id=a.company_id AND ac.id::text=a.actor_ref
        WHERE a.work_date >= %(w)s AND a.work_date < %(w)s::date + 7 AND (%(all)s OR a.employment_id = ANY(%(ids)s))
        ORDER BY a.work_date DESC,a.recorded_at DESC""",
        {"w": week, "all": scope is None, "ids": scope or []}).fetchall()


# Rol de turnos


def local_span(zone, day, start, end):
    tz = ZoneInfo(zone)
    begin = datetime.combine(day, start, tz)
    finish = datetime.combine(day if end > start else day + timedelta(days=1), end, tz)
    return begin, finish


def add_roster(db, u, employment_id, work_date, start: time, end: time, pause):
    in_scope(db, u, employment_id)
    assigned = db.execute("""SELECT a.site_id,coalesce(s.timezone,c.timezone) tz FROM hora.assignment a
        JOIN hora.company c ON c.id=a.company_id LEFT JOIN hora.site s ON (s.company_id,s.id)=(a.company_id,a.site_id)
        WHERE a.employment_id=%s AND a.valid @> %s::date ORDER BY a.planning <> 'rol',a.id LIMIT 1""",
                          (employment_id, work_date)).fetchone()
    if not assigned:
        raise HTTPException(422, "La persona no tiene asignación vigente en esa fecha")
    begin, finish = local_span(assigned["tz"], work_date, start, end)
    if not 0 <= pause < (finish - begin).total_seconds() / 60:
        raise HTTPException(422, "La pausa debe ser menor al turno")
    if db.execute("""SELECT 1 FROM hora.roster_shift r WHERE r.employment_id=%s AND NOT r.cancelled
        AND NOT EXISTS (SELECT FROM hora.roster_shift x WHERE (x.company_id,x.replaces_id)=(r.company_id,r.id))
        AND tstzrange(r.starts_at,r.ends_at) && tstzrange(%s,%s)""", (employment_id, begin, finish)).fetchone():
        raise HTTPException(409, "Se encima con otro turno programado")
    row = db.execute("""INSERT INTO hora.roster_shift(company_id,employment_id,work_date,starts_at,ends_at,
        break_minutes,site_id,actor_ref) VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
        (u["company_id"], employment_id, work_date, begin, finish, pause, assigned["site_id"], str(u["id"]))).fetchone()
    audit(db, u["company_id"], u["id"], "roster.added", row["id"])
    return row["id"]


def cancel_roster(db, u, roster_id):
    row = db.execute("""SELECT r.* FROM hora.roster_shift r WHERE r.id=%s AND NOT r.cancelled AND NOT EXISTS (
        SELECT FROM hora.roster_shift x WHERE (x.company_id,x.replaces_id)=(r.company_id,r.id))""",
                     (roster_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Turno no disponible")
    in_scope(db, u, row["employment_id"])
    db.execute("""INSERT INTO hora.roster_shift(company_id,employment_id,work_date,starts_at,ends_at,break_minutes,
        site_id,replaces_id,cancelled,actor_ref) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,true,%s)""",
        (row["company_id"], row["employment_id"], row["work_date"], row["starts_at"], row["ends_at"],
         row["break_minutes"], row["site_id"], roster_id, str(u["id"])))
    audit(db, u["company_id"], u["id"], "roster.cancelled", roster_id)


def roster(db, u, week, employment_ids=None):
    scope = visible(db, u)
    ids = employment_ids if scope is None else [i for i in (employment_ids or scope) if i in scope]
    return db.execute("""SELECT r.id,r.employment_id,r.work_date,r.starts_at,r.ends_at,r.break_minutes,p.name,
            coalesce(s.timezone,c.timezone) tz
        FROM hora.roster_shift r JOIN hora.company c ON c.id=r.company_id
        JOIN hora.employment e ON (e.company_id,e.id)=(r.company_id,r.employment_id)
        JOIN hora.person p ON (p.company_id,p.id)=(e.company_id,e.person_id)
        LEFT JOIN hora.site s ON (s.company_id,s.id)=(r.company_id,r.site_id)
        WHERE r.work_date >= %(w)s AND r.work_date < %(w)s::date + 7 AND NOT r.cancelled
          AND NOT EXISTS (SELECT FROM hora.roster_shift x WHERE (x.company_id,x.replaces_id)=(r.company_id,r.id))
          AND (%(all)s OR r.employment_id = ANY(%(ids)s))
        ORDER BY p.name,r.starts_at""", {"w": week, "all": ids is None, "ids": ids or []}).fetchall()


def planned(db, employment_id, day):
    """Turno programado del día: rol si existe, si no el horario semanal vigente."""
    rows = roster_for(db, employment_id, day)
    if rows:
        return [f"{r['starts_at'].astimezone(ZoneInfo(r['tz'])):%H:%M}–{r['ends_at'].astimezone(ZoneInfo(r['tz'])):%H:%M}"
                for r in rows]
    found = []
    for a in db.execute("""SELECT a.planning,v.days FROM hora.assignment a
        LEFT JOIN hora.schedule_version v ON (v.company_id,v.id)=(a.company_id,a.schedule_version_id)
        WHERE a.employment_id=%s AND a.valid @> %s::date""", (employment_id, day)).fetchall():
        for d in (a["days"] or []):
            if d["day"] == day.isoweekday():
                found.append(f"{d['start']}–{d['end']}")
    return found


def roster_for(db, employment_id, day):
    return db.execute("""SELECT r.starts_at,r.ends_at,coalesce(s.timezone,c.timezone) tz FROM hora.roster_shift r
        JOIN hora.company c ON c.id=r.company_id LEFT JOIN hora.site s ON (s.company_id,s.id)=(r.company_id,r.site_id)
        WHERE r.employment_id=%s AND r.work_date=%s AND NOT r.cancelled AND NOT EXISTS (
            SELECT FROM hora.roster_shift x WHERE (x.company_id,x.replaces_id)=(r.company_id,r.id))
        ORDER BY r.starts_at""", (employment_id, day)).fetchall()


def parse_week(value, today):
    try:
        day = date.fromisoformat(value) if value else today
    except ValueError:
        day = today
    return week_start(day)


def operation():
    return str(uuid4())


def as_uuid(value):
    try:
        return UUID(str(value))
    except ValueError:
        raise HTTPException(422, "Operación no válida, recarga la página") from None
