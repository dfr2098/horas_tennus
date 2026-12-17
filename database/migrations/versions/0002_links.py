"""UUID v7 y relaciones entre clientes, proyectos e instalaciones."""
from pathlib import Path

from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade():
    source = Path(__file__).resolve().parents[2] / "db_hora.sql"
    sql = source.read_text(encoding="utf-8").split("-- BEGIN 0002\n")[1]
    sql, end, _ = sql.partition("-- END 0002")
    if not end:
        raise ValueError("Revisión SQL incompleta")
    # SQL nativo con format('%I') de PostgreSQL, sin parámetros de DBAPI.
    op.get_bind().connection.driver_connection.execute(sql)


def downgrade():
    raise RuntimeError("La conversión de relaciones múltiples requiere restaurar un respaldo verificado")
