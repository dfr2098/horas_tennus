"""Vacaciones, permisos y días de descanso obligatorio. La web y los canales llaman a estas funciones."""
from datetime import date, timedelta

from fastapi import HTTPException

from .security import audit, cipher, has

LEAVE_KINDS = {"vacaciones": "Vacaciones", "permiso": "Permiso"}
STATUS = {"pendiente": "Pendiente", "aprobada": "Aprobada", "rechazada": "Rechazada", "cancelada": "Cancelada",
          "revocada": "Revocada"}
HOLIDAY_KINDS = {"ley": "Ley (art. 74)", "eleccion": "Jornada electoral (art. 74 IX)",
                 "empresa": "Día adicional de la empresa"}
MAX_DAYS = 180
REST_RUN = 7


# Cálculo puro


def nth_monday(year, month, n):
    first = date(year, month, 1)
    return first + timedelta(days=(7 - first.weekday()) % 7 + 7 * (n - 1))


def legal_holidays(year):
    """Días de descanso obligatorio del art. 74 I a VIII. La fracción IX la agrega la empresa."""
    days = {date(year, 1, 1): "Año Nuevo", nth_monday(year, 2, 1): "Día de la Constitución",
            nth_monday(year, 3, 3): "Natalicio de Benito Juárez", date(year, 5, 1): "Día del Trabajo",
            date(year, 9, 16): "Día de la Independencia", nth_monday(year, 11, 3): "Día de la Revolución",
            date(year, 12, 25): "Navidad"}
    if (year - 2024) % 6 == 0:
        days[date(year, 10, 1) if year >= 2024 else date(year, 12, 1)] = "Transmisión del Poder Ejecutivo Federal"
    return days


def entitlement(year):
    """Días de vacaciones del año de servicio cumplido número year (art. 76)."""
    return 10 + 2 * year if year <= 5 else 20 + 2 * ((year - 1) // 5)


def anniversary(hired, years):
    try:
        return hired.replace(year=hired.year + years)
    except ValueError:
        return date(hired.year + years, 2, 28)


def add_months(day, months):
    month = day.month - 1 + months
    year, month = day.year + month // 12, month % 12 + 1
    following = date(year + month // 12, month % 12 + 1, 1)
    return date(year, month, min(day.day, (following - timedelta(days=1)).day))


def periods(hired, until, used):
    """Periodos ganados hasta until con los días usados aplicados del más antiguo al más reciente."""
    found, year = [], 1
    while (earned := anniversary(hired, year)) <= until:
        days = entitlement(year)
        take = min(days, used)
        used -= take
        found.append(dict(year=year, earned=earned, deadline=add_months(earned, 6), days=days, used=take,
                          remaining=days - take))
        year += 1
    return found


def count_workdays(first, last, holidays, working):
    """Días laborables del periodo: sin días de descanso obligatorio ni días que la persona no trabaja."""
    total, day = 0, first
    while day <= last:
        if day not in holidays and working(day):
            total += 1
        day += timedelta(days=1)
    return total


def longest_run(days):
    """Racha más larga de fechas consecutivas: (inicio, fin, número de días)."""
    best, start, prev = None, None, None
    for day in sorted(set(days)):
        start = day if prev is None or day != prev + timedelta(days=1) else start
        prev = day
        length = (day - start).days + 1
        if not best or length > best[2]:
            best = (start, day, length)
    return best


# Días de descanso obligatorio


def holidays(db, first, last):
    found = {}
    for year in range(first.year, last.year + 1):
        for day, name in legal_holidays(year).items():
            if first <= day <= last:
                found[day] = dict(id=None, day=day, name=name, kind="ley")
    for r in db.execute("""SELECT id,day,name,kind FROM hora.holiday WHERE day BETWEEN %s AND %s
            AND removed_at IS NULL""", (first, last)).fetchall():
        found.setdefault(r["day"], r)
    return [found[d] for d in sorted(found)]


def holiday_days(db, first, last):
    return {h["day"]: h["name"] for h in holidays(db, first, last)}


def add_holiday(db, u, day, kind, name):
    if kind not in ("eleccion", "empresa"):
        raise HTTPException(422, "Tipo de día no válido")
    if day in legal_holidays(day.year):
        raise HTTPException(409, "Ese día ya es de descanso obligatorio por ley")
    if db.execute("SELECT 1 FROM hora.holiday WHERE day=%s AND removed_at IS NULL", (day,)).fetchone():
        raise HTTPException(409, "Ese día ya está registrado")
    row = db.execute("""INSERT INTO hora.holiday(company_id,day,kind,name,actor_ref) VALUES (%s,%s,%s,%s,%s)
        RETURNING id""", (u["company_id"], day, kind, name, str(u["id"]))).fetchone()
    audit(db, u["company_id"], u["id"], "holiday.added", row["id"])
    return row["id"]


def remove_holiday(db, u, holiday_id):
    row = db.execute("""UPDATE hora.holiday SET removed_at=clock_timestamp(),removed_by=%s
        WHERE id=%s AND removed_at IS NULL RETURNING day""", (str(u["id"]), holiday_id)).fetchone()
    if not row:
        raise HTTPException(404, "Día no disponible")
    audit(db, u["company_id"], u["id"], "holiday.removed", holiday_id)
    return row["day"]


# Saldo y días laborables


def working_days(db, employment_id, first, last):
    """Con horario semanal cuentan sus días; con rol o sin horario fijo, de lunes a sábado (arts. 69 y 71)."""
    rows = db.execute("""SELECT lower(a.valid) low,upper(a.valid) high,a.planning,v.days FROM hora.assignment a
        LEFT JOIN hora.schedule_version v ON (v.company_id,v.id)=(a.company_id,a.schedule_version_id)
        WHERE a.employment_id=%s AND a.valid && daterange(%s,%s,'[]')""", (employment_id, first, last)).fetchall()

    def working(day):
        weekdays = set()
        for r in rows:
            if r["planning"] == "horario" and r["low"] <= day and (r["high"] is None or day < r["high"]):
                weekdays.update(d["day"] for d in r["days"] or [])
        return day.isoweekday() in weekdays if weekdays else day.isoweekday() != 7
    return count_workdays(first, last, holiday_days(db, first, last), working)


def vacation_days(db, employment_id, statuses):
    return db.execute(f"""SELECT coalesce(sum(r.days),0) n FROM hora.leave_request r WHERE r.employment_id=%s
        AND r.kind='vacaciones' AND {STATE} = ANY(%s)""", (employment_id, list(statuses))).fetchone()["n"]


def balance(db, employment_id, today):
    hired = db.execute("SELECT hired_on FROM hora.employment WHERE id=%s", (employment_id,)).fetchone()["hired_on"]
    used = vacation_days(db, employment_id, ["aprobada"])
    pending = vacation_days(db, employment_id, ["pendiente"])
    rows = periods(hired, today, used)
    year = len(rows) + 1
    return dict(periods=rows, available=sum(r["remaining"] for r in rows), pending=pending,
                used_beyond=max(0, used - sum(r["days"] for r in rows)),
                next=anniversary(hired, year), next_days=entitlement(year), hired_on=hired)


# Solicitudes


STATE = """coalesce((SELECT d.status FROM hora.leave_decision d WHERE (d.company_id,d.request_id)=(r.company_id,r.id)
    ORDER BY d.status='revocada' DESC LIMIT 1),'pendiente')"""


def locked_request(db, request_id):
    row = db.execute(f"SELECT r.*,{STATE} status FROM hora.leave_request r WHERE r.id=%s", (request_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Solicitud no disponible")
    db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", ("leave:" + str(row["employment_id"]),))
    return db.execute(f"SELECT r.*,{STATE} status FROM hora.leave_request r WHERE r.id=%s", (request_id,)).fetchone()


def overlapping(db, employment_id, first, last, statuses, skip=None):
    return db.execute(f"""SELECT 1 FROM hora.leave_request r WHERE r.employment_id=%s AND r.id IS DISTINCT FROM %s
        AND daterange(r.first_day,r.last_day,'[]') && daterange(%s,%s,'[]') AND {STATE} = ANY(%s)""",
                      (employment_id, skip, first, last, list(statuses))).fetchone()


def request_leave(db, u, kind, first, last, reason=None):
    """La persona titular solicita vacaciones o un permiso. Solo Recursos humanos decide."""
    employment_id, co = u["employment_id"], u["company_id"]
    if not employment_id:
        raise HTTPException(403, "Tu cuenta no está vinculada a una relación laboral")
    if kind not in LEAVE_KINDS:
        raise HTTPException(422, "Tipo de ausencia no válido")
    if last < first:
        raise HTTPException(422, "La fecha final debe ser igual o posterior a la inicial")
    if (last - first).days >= MAX_DAYS:
        raise HTTPException(422, f"Solicita periodos de hasta {MAX_DAYS} días")
    earliest = u["today"] if kind == "vacaciones" else u["today"] - timedelta(days=30)
    if first < earliest:
        raise HTTPException(422, "Las vacaciones se solicitan desde hoy" if kind == "vacaciones"
                            else "Los permisos se registran hasta 30 días hacia atrás")
    if kind == "permiso" and not reason:
        raise HTTPException(422, "Escribe el motivo del permiso")
    db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", ("leave:" + str(employment_id),))
    if not db.execute("SELECT 1 FROM hora.employment WHERE id=%s AND ended_on IS NULL", (employment_id,)).fetchone():
        raise HTTPException(404, "Relación no disponible")
    if overlapping(db, employment_id, first, last, ["pendiente", "aprobada"]):
        raise HTTPException(409, "Ya tienes una solicitud pendiente o aprobada en esas fechas")
    days = working_days(db, employment_id, first, last)
    if kind == "vacaciones":
        if not days:
            raise HTTPException(422, "El periodo no tiene días laborables")
        state = balance(db, employment_id, first)
        free = state["available"] - state["pending"]
        if days > free:
            raise HTTPException(422, f"Para esa fecha tienes {max(0, free)} días disponibles y pides {days}")
    secret = cipher().encrypt(reason.encode()) if reason else None
    row = db.execute("""INSERT INTO hora.leave_request(company_id,employment_id,kind,first_day,last_day,days,
        reason_ciphertext,actor_ref) VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
        (co, employment_id, kind, first, last, days, secret, str(u["id"]))).fetchone()
    audit(db, co, u["id"], "leave.requested", row["id"])
    return row["id"]


def decide(db, u, request_id, status, note=None):
    co = u["company_id"]
    row = locked_request(db, request_id)
    if status == "cancelada":
        if row["employment_id"] != u["employment_id"]:
            raise HTTPException(403, "Solo la persona titular cancela su solicitud")
        if row["status"] != "pendiente":
            raise HTTPException(409, "Solo se cancelan solicitudes pendientes")
    elif status in ("aprobada", "rechazada", "revocada"):
        if not has(u, "rh"):
            raise HTTPException(403, "Solo Recursos humanos decide las ausencias")
        if row["employment_id"] == u["employment_id"]:
            raise HTTPException(403, "Otra persona de Recursos humanos debe decidir tu solicitud")
        if status == "revocada":
            if row["status"] != "aprobada":
                raise HTTPException(409, "Solo se revoca una ausencia aprobada")
            if row["first_day"] <= u["today"]:
                raise HTTPException(409, "La ausencia ya empezó. Registra el ajuste como incidencia")
        elif row["status"] != "pendiente":
            raise HTTPException(409, "La solicitud ya fue decidida")
        if status in ("rechazada", "revocada") and not note:
            raise HTTPException(422, "Escribe el motivo de la decisión")
        if status == "aprobada":
            if not db.execute("SELECT 1 FROM hora.employment WHERE id=%s AND ended_on IS NULL",
                              (row["employment_id"],)).fetchone():
                raise HTTPException(409, "La relación laboral terminó")
            if overlapping(db, row["employment_id"], row["first_day"], row["last_day"], ["aprobada"], row["id"]):
                raise HTTPException(409, "Se encima con otra ausencia aprobada")
            if row["kind"] == "vacaciones":
                state = balance(db, row["employment_id"], row["first_day"])
                if row["days"] > state["available"]:
                    raise HTTPException(422, f"La persona tiene {state['available']} días disponibles para esa fecha")
    else:
        raise HTTPException(422, "Decisión no válida")
    db.execute("""INSERT INTO hora.leave_decision(company_id,request_id,status,note,actor_ref)
        VALUES (%s,%s,%s,%s,%s)""", (co, request_id, status, note or None, str(u["id"])))
    audit(db, co, u["id"], "leave." + status, request_id)
    return row["employment_id"]


def requests(db, u, employment_ids=None, first=None, last=None, status=None):
    """Solicitudes visibles. El motivo solo lo ven Recursos humanos y la persona titular."""
    from .workday import visible
    scope = visible(db, u)
    if scope is not None:
        scope = scope + [u["employment_id"]] if u["employment_id"] else scope
    ids = employment_ids if scope is None else [i for i in (employment_ids or scope) if i in scope]
    rows = db.execute(f"""SELECT * FROM (SELECT r.id,r.employment_id,r.kind,r.first_day,r.last_day,r.days,
            r.reason_ciphertext,r.recorded_at,p.name,{STATE} status,d.note,d.recorded_at decided_at,
            coalesce(ac.login_ref,d.actor_ref) decided_by
        FROM hora.leave_request r JOIN hora.employment e ON (e.company_id,e.id)=(r.company_id,r.employment_id)
        JOIN hora.person p ON (p.company_id,p.id)=(e.company_id,e.person_id)
        LEFT JOIN LATERAL (SELECT * FROM hora.leave_decision x WHERE (x.company_id,x.request_id)=(r.company_id,r.id)
            ORDER BY x.status='revocada' DESC LIMIT 1) d ON true
        LEFT JOIN hora.account ac ON ac.company_id=d.company_id AND ac.id::text=d.actor_ref
        WHERE (%(all)s OR r.employment_id = ANY(%(ids)s))
          AND (%(first)s::date IS NULL OR r.last_day >= %(first)s) AND (%(last)s::date IS NULL OR r.first_day <= %(last)s)
        ) q WHERE %(status)s::text IS NULL OR q.status = %(status)s
        ORDER BY q.first_day DESC,q.recorded_at DESC LIMIT 500""",
        {"all": ids is None, "ids": ids or [], "first": first, "last": last, "status": status}).fetchall()
    shown = False
    for r in rows:
        secret = r.pop("reason_ciphertext")
        readable = secret and (has(u, "rh") or r["employment_id"] == u["employment_id"])
        r["reason"] = cipher().decrypt(bytes(secret)).decode() if readable else None
        shown = shown or (readable and r["employment_id"] != u["employment_id"])
    if shown:
        audit(db, u["company_id"], u["id"], "leave.read", "page")
    return rows


def overdue(db, u, today):
    """Periodos con días sin disfrutar después de los seis meses del art. 81."""
    from .directory import employees
    found = []
    for e in employees(db, u, limit=500, status="activos"):
        for p in balance(db, e["employment_id"], today)["periods"]:
            if p["remaining"] and p["deadline"] < today:
                found.append(dict(name=e["name"], employment_id=e["employment_id"], **p))
    return found


def approved_days(db, employment_ids, first, last):
    """Fechas con ausencia aprobada por relación, para avisos de supervisión."""
    found = {}
    for r in db.execute(f"""SELECT r.employment_id,greatest(r.first_day,%s) a,least(r.last_day,%s) b
            FROM hora.leave_request r WHERE r.employment_id = ANY(%s) AND r.first_day <= %s AND r.last_day >= %s
            AND {STATE}='aprobada'""", (first, last, list(employment_ids), last, first)).fetchall():
        day = r["a"]
        while day <= r["b"]:
            found.setdefault(r["employment_id"], set()).add(day)
            day += timedelta(days=1)
    return found
