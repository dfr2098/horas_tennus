import psycopg
from fastapi import FastAPI, HTTPException

from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from .directory import router

app = FastAPI(title="Jornada", docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/health/db")
def database_health():
    try:
        with psycopg.connect(connect_timeout=3, options="-c statement_timeout=2000") as db:
            db.execute("SELECT PostGIS_Version()").fetchone()
    except psycopg.Error:
        raise HTTPException(status_code=503, detail="database unavailable") from None
    return {"status": "ok", "postgis": True}


app.include_router(router)


@app.middleware("http")
async def api_limits(request, call_next):
    if request.url.path.startswith("/api/"):
        length = request.headers.get("content-length", "0")
        if "transfer-encoding" in request.headers or not length.isdecimal() or len(length)>6 or int(length)>16384:
            return JSONResponse({"detail":"Solicitud demasiado grande"},status_code=413)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return JSONResponse({"detail":"Datos inválidos"},status_code=422)


@app.exception_handler(psycopg.Error)
async def db_error(request, exc):
    if isinstance(exc, psycopg.IntegrityError):
        return JSONResponse({"detail":"Conflicto de datos"},status_code=409)
    return JSONResponse({"detail":"Servicio no disponible"},status_code=503)
