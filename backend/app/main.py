from urllib.parse import urlsplit

import psycopg
from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from .directory import router
from .web import IMPORT_PATH, SAFE, STATIC, router as web_router, templates

app = FastAPI(title="Jornada", docs_url=None, redoc_url=None, openapi_url=None)
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; "
       "form-action 'self'; frame-ancestors 'none'; base-uri 'none'")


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
app.include_router(web_router)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


def is_web(request):
    return not request.url.path.startswith(("/api/", "/health"))


@app.middleware("http")
async def limits(request, call_next):
    path = request.url.path
    if request.method not in SAFE:
        limit = 600_000 if path == IMPORT_PATH else 16384
        length = request.headers.get("content-length", "0")
        if "transfer-encoding" in request.headers or not length.isdecimal() or len(length) > 7 or int(length) > limit:
            return JSONResponse({"detail": "Solicitud demasiado grande"}, status_code=413)
        origin = request.headers.get("origin")
        if is_web(request) and origin and urlsplit(origin).netloc != request.headers.get("host"):
            return JSONResponse({"detail": "Origen no permitido"}, status_code=403)
    response = await call_next(request)
    response.headers["Cache-Control"] = "max-age=86400" if path.startswith("/static/") else "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Content-Security-Policy"] = CSP
    # Con no-referrer los navegadores envían Origin: null y la verificación de origen fallaría.
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["X-Frame-Options"] = "DENY"
    return response


def web_error(request, status, detail):
    if status == 401:
        return RedirectResponse("/entrar", 303)
    messages = {403: "No tienes permiso para esta acción", 404: "No encontramos lo que buscas",
                409: "Conflicto de datos", 422: "Revisa los datos enviados", 503: "Servicio no disponible"}
    detail = detail if isinstance(detail, str) and status in (403, 404, 422) else messages.get(status, "Error")
    return templates.TemplateResponse(request, "error.html", {"status": status, "detail": detail},
                                      status_code=status)


@app.exception_handler(StarletteHTTPException)
async def http_error(request, exc):
    if is_web(request):
        return web_error(request, exc.status_code, exc.detail)
    return JSONResponse({"detail": exc.detail}, status_code=exc.status_code, headers=exc.headers)


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    if is_web(request):
        return web_error(request, 422, "Revisa los datos enviados")
    return JSONResponse({"detail": "Datos inválidos"}, status_code=422)


@app.exception_handler(psycopg.Error)
async def db_error(request, exc):
    status = 409 if isinstance(exc, psycopg.IntegrityError) else 503
    if is_web(request):
        return web_error(request, status, None)
    return JSONResponse({"detail": "Conflicto de datos" if status == 409 else "Servicio no disponible"},
                        status_code=status)
