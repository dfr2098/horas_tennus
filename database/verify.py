"""Prueba de migración y recuperación sobre clúster local sin datos laborales."""
from contextlib import contextmanager
from pathlib import Path
import subprocess
from uuid import uuid4

BASE = Path(__file__).resolve().parent


def db(command, *args, data=None):
    return subprocess.run([
        "docker", "compose", "exec", "-T", "attendance_db", "sh", "-c",
        'exec "$0" -U "$POSTGRES_USER" "$@"', command, *args
    ], cwd=BASE.parent, input=data, stdout=subprocess.PIPE, check=True).stdout


@contextmanager
def temporary_database():
    name = "hora_test_" + uuid4().hex
    db("createdb", "-T", "template0", name)
    try:
        yield name
    finally:
        db("dropdb", name)


def verify(alembic):
    with temporary_database() as source, temporary_database() as target:
        alembic(["upgrade", "0001"], source)
        old = db("psql", "-XAtq", "-v", "ON_ERROR_STOP=1", "-d", source, data=rb"""
            INSERT INTO hora.company(legal_name,rfc) VALUES('Legacy','Z') RETURNING id AS co \gset
            INSERT INTO hora.client(company_id,name) VALUES(:'co','Legacy') RETURNING id AS cl \gset
            INSERT INTO hora.project(company_id,client_id,name) VALUES(:'co',:'cl','P');
            INSERT INTO hora.site(company_id,client_id,name,kind,timezone) VALUES(:'co',:'cl','S','test','UTC');
            SELECT client_id,id FROM hora.site UNION ALL SELECT client_id,id FROM hora.project ORDER BY 2;
        """)
        for _ in range(2):
            alembic(["-x", "provision=yes", "upgrade", "head"], source)
        migrated = db("psql", "-XAtq", "-d", source, data=b"""
            SELECT client_id,site_id FROM hora.client_site UNION ALL
            SELECT client_id,project_id FROM hora.client_project ORDER BY 2;
        """)
        if not old or old != migrated:
            raise ValueError("Se alteraron las relaciones originales")
        for filename in ("check.sql", "check_restore.sql", "check_v7.sql", "check_0004.sql", "check_0005.sql", "check_0006.sql", "check_0007.sql", "check_0008.sql"):
            db("psql", "-X", "-d", source, data=(BASE / filename).read_bytes())
        print("Migración repetida, aislamiento y restricciones correctos", flush=True)
        backup = db("pg_dump", "-Fc", source)
        db("pg_restore", "--exit-on-error", "-d", target, data=backup)
        db("psql", "-X", "-d", target, data=(BASE / "check_restore.sql").read_bytes())
        print("Restauración verificada con historial, versión, RLS y protecciones", flush=True)
    with temporary_database() as fresh:
        # Sustituir solo el destino del script, nunca usar POSTGRES_DB del servicio.
        script = (BASE / "db_hora.sql").read_text(encoding="utf-8")
        directive = r"\getenv db_name POSTGRES_DB"
        if script.count(directive) != 1:
            raise ValueError("Revisar el destino de la instalación de prueba")
        script = script.replace(directive, r"\set db_name " + fresh)
        for _ in range(2):
            db("psql", "-X", "-d", "postgres", data=script.encode())
        alembic(["-x", "provision=yes", "upgrade", "head"], fresh)
        for filename in ("check.sql", "check_restore.sql", "check_v7.sql", "check_0004.sql", "check_0005.sql", "check_0006.sql", "check_0007.sql", "check_0008.sql"):
            db("psql", "-X", "-d", fresh, data=(BASE / filename).read_bytes())
        print("Instalación SQL repetible y compatible con Alembic")
