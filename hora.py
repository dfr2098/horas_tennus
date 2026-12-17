#!/usr/bin/env python3
"""Controles locales de Hora, sin dependencias externas de Python."""
import argparse
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
MODEL = ROOT / "database/db_hora.sql"
OPTIONS = {
    "estado": "Estado de los contenedores",
    "iniciar": "Arrancar y esperar disponibilidad",
    "detener": "Detener sin borrar datos",
    "reiniciar": "Reiniciar servicios",
    "logs": "Últimas 50 líneas de cada servicio",
    "tablas": "Listar tablas de usuario",
    "sql": "Abrir psql de diagnóstico (salir con \\q)",
    "modelo": "Ver database/db_hora.sql",
    "prompt": "Generar prompt con contexto documental",
    "crear-db": "Instalar el esquema inicial",
    "migrar": "Aplicar revisiones pendientes de Alembic",
    "version": "Ver revisión instalada",
    "empresa": "Crear empresa y administrador local con TOTP",
    "probar-acceso": "Probar API con datos sintéticos",
    "probar-web": "Probar la plataforma web con datos sintéticos",
    "probar-db": "Probar migración y restauración en bases temporales",
}


def compose(*args):
    subprocess.run(["docker", "compose", *args], cwd=ROOT, check=True)


def alembic(command, database=None):
    args = ["-f", "compose.yaml", "-f", "database/migrate.yaml",
            "run", "--rm", "--no-deps", "-T"]
    if database:
        args.extend(["-e", f"PGDATABASE={database}"])
    compose(*args, "attendance_backend", "alembic", "-c", "database/alembic.ini", *command)


def prompt():
    print((ROOT / "docs/architecture/prompt_db.md").read_text(encoding="utf-8"))
    for name in ("architecture/data_model", "architecture/event_catalog",
                 "regulations/compliance_matrix", "testing/traceability_matrix"):
        print(f"\n## Referencia local · docs/{name}.md\n")
        print((ROOT / "docs" / (name + ".md")).read_text(encoding="utf-8"))


def run(action):
    if action == "prompt":
        prompt()
    elif action == "migrar":
        alembic(["-x", "provision=yes", "upgrade", "head"])
    elif action == "empresa":
        compose("-f", "compose.yaml", "-f", "database/migrate.yaml",
                "run", "--rm", "--no-deps", "attendance_backend", "python", "-m", "app.bootstrap")
    elif action in ("probar-acceso", "probar-web"):
        from database.verify import temporary_database
        flow = "tests.identity_flow" if action == "probar-acceso" else "tests.web_flow"
        with temporary_database() as name:
            alembic(["-x", "provision=yes", "upgrade", "head"], name)
            compose("-f", "compose.yaml", "-f", "database/migrate.yaml",
                    "run", "--rm", "--no-deps", "-T", "-e", f"PGDATABASE={name}",
                    "attendance_backend", "python", "-m", flow)
    elif action == "version":
        alembic(["current"])
    elif action == "probar-db":
        from database.verify import verify
        verify(alembic)
    elif action == "crear-db":
        with MODEL.open("rb") as sql:
            subprocess.run([
                "docker", "compose", "exec", "-T", "attendance_db",
                "sh", "-c", 'exec psql -X -U "$POSTGRES_USER" -d postgres -f -',
            ], stdin=sql, cwd=ROOT, check=True)
    elif action == "modelo":
        print(MODEL.read_text(encoding="utf-8"))
    elif action in ("sql", "tablas"):
        args = ["exec"]
        if action == "tablas" or not sys.stdin.isatty():
            args.append("-T")
        args.extend(["attendance_db", "sh", "-c",
                     'exec psql -X -v ON_ERROR_STOP=1 -U attendance_probe -d "$POSTGRES_DB" "$@"',
                     "psql"])
        if action == "tablas":
            args.extend(["-c", """SELECT schemaname, tablename FROM pg_tables
                WHERE schemaname NOT IN ('pg_catalog','information_schema','topology','tiger')
                AND tablename <> 'spatial_ref_sys' ORDER BY 1,2"""])
        compose(*args)
    elif action == "estado":
        compose("ps", "-a")
    elif action == "logs":
        compose("logs", "--tail", "50")
    elif action == "detener":
        compose("stop")
    elif action in ("iniciar", "reiniciar"):
        if action == "reiniciar":
            compose("restart")
        compose("up", "-d", "--wait")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("accion", nargs="?", choices=OPTIONS)
    action = parser.parse_args().accion
    while True:
        if not action:
            print("\nHORA  |  Control local")
            for index, label in enumerate(OPTIONS.values(), 1):
                print(f" {index}  {label}")
            choice = input(" 0  Salir\nOpción > ").strip()
            if choice == "0":
                return 0
            selected = dict(enumerate(OPTIONS, 1)).get(int(choice)) if choice.isdecimal() else None
            if not selected:
                print("Opción inválida")
                continue
        try:
            run(action or selected)
        except (OSError, ValueError, subprocess.CalledProcessError) as error:
            print(f"Error: {error}", file=sys.stderr)
            if action:
                return 1
        if action:
            return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (EOFError, KeyboardInterrupt):
        sys.exit(0)
