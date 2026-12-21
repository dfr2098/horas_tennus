"""Clasificación espacial explicable. PostGIS decide; la coordenada nunca acredita identidad."""
import json
from datetime import datetime, timezone

from fastapi import HTTPException

from .security import audit

VALIDATIONS = {
    "sin_ubicacion": "Sin ubicación",
    "sin_geocerca": "Ubicación sin geocerca publicada",
    "interior": "Dentro del área",
    "tolerancia": "Dentro de la tolerancia",
    "exclusion": "En zona de exclusión",
    "exterior": "Fuera del área",
    "ambiguo": "Varias zonas plausibles",
    "precision_baja": "Precisión insuficiente",
}
PRECISION_LIMIT_M = 100.0


def _roles(db, u):
    if "roles" in u:
        return u["roles"]
    return {r["role_name"] for r in db.execute(
        "SELECT role_name FROM hora.role_grant WHERE account_id=%s AND valid @> now()", (u["id"],))}


def can_manage_site(db, u, site_id):
    roles = _roles(db, u)
    if "admin" in roles or "rh" in roles:
        return True
    if "supervisor" not in roles:
        return False
    return bool(db.execute("""SELECT 1 FROM hora.role_grant g
        WHERE g.account_id=%s AND g.role_name='supervisor' AND g.valid @> now()
          AND (g.site_id=%s OR EXISTS (
                SELECT 1 FROM hora.project_site ps
                WHERE (ps.company_id,ps.project_id,ps.site_id)=(g.company_id,g.project_id,%s)))""",
                           (u["id"], site_id, site_id)).fetchone())


def require_site(db, site_id):
    row = db.execute("SELECT id,name,timezone,kind FROM hora.site WHERE id=%s", (site_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Centro no disponible")
    return row


def current_fence(db, site_id, at=None):
    at = at or datetime.now(timezone.utc)
    return db.execute("""SELECT id,site_id,tolerance_m,h3_resolution,
            ST_AsGeoJSON(area)::json area, ST_AsGeoJSON(exclusion)::json exclusion,
            lower(valid) published_at, actor_ref
        FROM hora.fence WHERE site_id=%s AND valid @> %s::timestamptz""",
                      (site_id, at)).fetchone()


def fences_at(db, at=None):
    at = at or datetime.now(timezone.utc)
    return db.execute("""SELECT f.id,f.site_id,s.name site,f.tolerance_m,
            ST_AsGeoJSON(f.area)::json area, ST_AsGeoJSON(f.exclusion)::json exclusion
        FROM hora.fence f JOIN hora.site s ON (s.company_id,s.id)=(f.company_id,f.site_id)
        WHERE f.valid @> %s::timestamptz ORDER BY s.name,f.id""", (at,)).fetchall()


def _geojson(db, geojson, label, required=False):
    if geojson is None or geojson == "":
        if required:
            raise HTTPException(422, f"{label}: dibuja el polígono")
        return None
    if isinstance(geojson, (dict, list)):
        geojson = json.dumps(geojson)
    try:
        payload = json.loads(geojson)
    except json.JSONDecodeError as exc:
        raise HTTPException(422, f"{label}: GeoJSON no válido") from exc
    if payload.get("type") == "Feature":
        payload = payload.get("geometry") or {}
    if payload.get("type") == "FeatureCollection":
        feats = payload.get("features") or []
        payload = (feats[0] or {}).get("geometry") if feats else {}
    if payload.get("type") == "Polygon":
        payload = {"type": "MultiPolygon", "coordinates": [payload["coordinates"]]}
    if payload.get("type") != "MultiPolygon":
        raise HTTPException(422, f"{label}: usa un polígono")
    text = json.dumps(payload)
    row = db.execute("""SELECT ST_IsValid(ST_SetSRID(ST_GeomFromGeoJSON(%s),4326)) ok,
            ST_IsEmpty(ST_SetSRID(ST_GeomFromGeoJSON(%s),4326)) empty""", (text, text)).fetchone()
    if not row["ok"] or row["empty"]:
        raise HTTPException(422, f"{label}: geometría inválida o vacía")
    return text


def publish_fence(db, u, site_id, area_geojson, exclusion_geojson=None, tolerance_m=0, h3_resolution=None):
    if not can_manage_site(db, u, site_id):
        raise HTTPException(403, "No puedes publicar la geocerca de este centro")
    require_site(db, site_id)
    try:
        tolerance = float(tolerance_m or 0)
    except (TypeError, ValueError):
        raise HTTPException(422, "Tolerancia en metros no válida") from None
    if tolerance < 0 or tolerance > 5000:
        raise HTTPException(422, "Tolerancia entre 0 y 5000 metros")
    if h3_resolution in ("", None):
        h3_resolution = None
    else:
        try:
            h3_resolution = int(h3_resolution)
        except (TypeError, ValueError):
            raise HTTPException(422, "Resolución H3 no válida") from None
        if not 0 <= h3_resolution <= 15:
            raise HTTPException(422, "Resolución H3 entre 0 y 15")
    area = _geojson(db, area_geojson, "Área", required=True)
    exclusion = _geojson(db, exclusion_geojson, "Exclusión")
    now = db.execute("SELECT clock_timestamp() t").fetchone()["t"]
    db.execute("""UPDATE hora.fence SET valid=tstzrange(lower(valid),%s,'[)')
        WHERE site_id=%s AND upper_inf(valid)""", (now, site_id))
    if exclusion:
        row = db.execute("""INSERT INTO hora.fence(company_id,site_id,valid,area,exclusion,tolerance_m,
                h3_resolution,actor_ref,recorded_at)
            VALUES (%s,%s,tstzrange(%s,NULL),ST_Multi(ST_SetSRID(ST_GeomFromGeoJSON(%s),4326)),
                ST_Multi(ST_SetSRID(ST_GeomFromGeoJSON(%s),4326)),%s,%s,%s,%s) RETURNING id""",
                         (u["company_id"], site_id, now, area, exclusion, tolerance, h3_resolution,
                          str(u["id"]), now)).fetchone()
    else:
        row = db.execute("""INSERT INTO hora.fence(company_id,site_id,valid,area,tolerance_m,
                h3_resolution,actor_ref,recorded_at)
            VALUES (%s,%s,tstzrange(%s,NULL),ST_Multi(ST_SetSRID(ST_GeomFromGeoJSON(%s),4326)),
                %s,%s,%s,%s) RETURNING id""",
                         (u["company_id"], site_id, now, area, tolerance, h3_resolution,
                          str(u["id"]), now)).fetchone()
    audit(db, u["company_id"], u["id"], "fence.published", row["id"])
    return row["id"]


def classify_point(db, lon, lat, at=None):
    """Clasifica un punto contra todas las geocercas vigentes. No decide identidad."""
    at = at or datetime.now(timezone.utc)
    rows = db.execute("""SELECT f.id fence_id,f.site_id,s.name site,f.tolerance_m,
            CASE
              WHEN f.exclusion IS NOT NULL AND ST_Covers(f.exclusion, p.g) THEN 'exclusion'
              WHEN ST_Covers(f.area, p.g) THEN 'interior'
              WHEN f.tolerance_m > 0 AND ST_DWithin(f.area::geography, p.g::geography, f.tolerance_m)
                THEN 'tolerancia'
              ELSE 'exterior'
            END AS result
        FROM hora.fence f
        JOIN hora.site s ON (s.company_id,s.id)=(f.company_id,f.site_id)
        CROSS JOIN (SELECT ST_SetSRID(ST_MakePoint(%s,%s),4326) g) p
        WHERE f.valid @> %s::timestamptz
        ORDER BY s.name,f.id""", (lon, lat, at)).fetchall()
    return [dict(r) for r in rows]


def evaluate_location(db, lon, lat, accuracy_m=None, assigned_site_id=None, at=None):
    """Devuelve validation, site_id, fence_id y detalle. Siempre apto para conservar la marca."""
    if lon is None or lat is None:
        return dict(validation="sin_ubicacion", site_id=assigned_site_id, fence_id=None,
                    location=None, h3=None, spatial={"reason": "sin_coordenada"})
    try:
        lon, lat = float(lon), float(lat)
    except (TypeError, ValueError) as exc:
        raise HTTPException(422, "Coordenada no válida") from None
    if not (-180 <= lon <= 180 and -90 <= lat <= 90):
        raise HTTPException(422, "Coordenada fuera de rango")
    accuracy = None
    if accuracy_m not in (None, ""):
        try:
            accuracy = float(accuracy_m)
        except (TypeError, ValueError) as exc:
            raise HTTPException(422, "Precisión no válida") from None
        if accuracy < 0 or accuracy > 100_000:
            raise HTTPException(422, "Precisión fuera de rango")
    assigned = str(assigned_site_id) if assigned_site_id else None
    matches = classify_point(db, lon, lat, at)
    spatial = {"accuracy_m": accuracy, "matches": [
        {"site_id": str(m["site_id"]), "site": m["site"], "fence_id": str(m["fence_id"]),
         "result": m["result"]} for m in matches]}
    location = db.execute("SELECT ST_SetSRID(ST_MakePoint(%s,%s),4326) g", (lon, lat)).fetchone()["g"]
    if not matches:
        return dict(validation="sin_geocerca", site_id=assigned_site_id, fence_id=None,
                    location=location, h3=None, spatial=spatial)
    if accuracy is not None and accuracy > PRECISION_LIMIT_M:
        preferred = next((m for m in matches if str(m["site_id"]) == assigned and m["result"] != "exterior"),
                         None)
        preferred = preferred or next((m for m in matches if m["result"] != "exterior"), None)
        return dict(validation="precision_baja", site_id=assigned_site_id,
                    fence_id=preferred["fence_id"] if preferred else None,
                    location=location, h3=None, spatial=spatial)
    candidates = [m for m in matches if m["result"] != "exterior"]
    if not candidates:
        return dict(validation="exterior", site_id=assigned_site_id, fence_id=None,
                    location=location, h3=None, spatial=spatial)
    if len(candidates) > 1:
        preferred = next((m for m in candidates if str(m["site_id"]) == assigned), candidates[0])
        return dict(validation="ambiguo", site_id=assigned_site_id,
                    fence_id=preferred["fence_id"], location=location, h3=None, spatial=spatial)
    chosen = candidates[0]
    site = assigned_site_id or chosen["site_id"]
    if assigned and str(chosen["site_id"]) != assigned:
        return dict(validation="ambiguo", site_id=assigned_site_id, fence_id=chosen["fence_id"],
                    location=location, h3=None, spatial=spatial)
    return dict(validation=chosen["result"], site_id=site, fence_id=chosen["fence_id"],
                location=location, h3=None, spatial=spatial)


def review_marks(db, u, week_start, employment_ids=None):
    """Marcas con resultado espacial que merecen revisión humana."""
    from .workday import visible
    scope = visible(db, u)
    ids = employment_ids if scope is None else [i for i in (employment_ids or scope) if i in scope]
    return db.execute("""SELECT e.id,e.folio,e.kind,e.validation,e.occurred_at,e.work_date,e.timezone,
            e.site_id,s.name site,p.name,e.details
        FROM hora.event e
        JOIN hora.employment emp ON (emp.company_id,emp.id)=(e.company_id,e.employment_id)
        JOIN hora.person p ON (p.company_id,p.id)=(emp.company_id,emp.person_id)
        LEFT JOIN hora.site s ON (s.company_id,s.id)=(e.company_id,e.site_id)
        WHERE e.work_date >= %s AND e.work_date < %s::date + 7
          AND e.validation IN ('exclusion','exterior','ambiguo','precision_baja','sin_geocerca')
          AND (%s OR e.employment_id = ANY(%s))
        ORDER BY e.occurred_at DESC,e.id""",
                      (week_start, week_start, ids is None, ids or [])).fetchall()
