"""Código de empresa, zona horaria, motivo de baja y horarios versionados."""
from pathlib import Path

from alembic import op

revision = "0004"
down_revision = "0003"


def upgrade():
    source = Path(__file__).resolve().parents[2] / "db_hora.sql"
    sql = source.read_text(encoding="utf-8").split("-- BEGIN 0004\n")[1]
    sql, end, _ = sql.partition("-- END 0004")
    if not end:
        raise ValueError("Revisión SQL incompleta")
    # SQL nativo con format('%I') de PostgreSQL, sin parámetros de DBAPI.
    op.get_bind().connection.driver_connection.execute(sql)


def downgrade():
    raise RuntimeError("La revisión web requiere restaurar un respaldo verificado")
