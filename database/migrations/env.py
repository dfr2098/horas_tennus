from alembic import context
from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool

# Psycopg obtiene los parámetros PG* del entorno del proceso temporal.
engine = create_engine("postgresql+psycopg://", poolclass=NullPool)
with engine.begin() as connection:
    connection.exec_driver_sql("SELECT pg_advisory_xact_lock(812041)")
    context.configure(connection=connection, version_table_schema="public")
    context.run_migrations()
    if context.get_x_argument(as_dictionary=True).get("provision") == "yes":
        from os import environ
        from psycopg import sql

        if connection.exec_driver_sql(
            "SELECT NOT rolcanlogin FROM pg_roles WHERE rolname='attendance_app'"
        ).scalar():
            connection.connection.driver_connection.execute(
                sql.SQL("ALTER ROLE attendance_app LOGIN PASSWORD {}").format(
                    sql.Literal(environ["APP_PASSWORD"])
                )
            )
