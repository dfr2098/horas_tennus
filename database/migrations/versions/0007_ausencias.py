"""Vacaciones, permisos y días de descanso obligatorio."""
from pathlib import Path

from alembic import op

revision = "0007"
down_revision = "0006"


def upgrade():
    source = Path(__file__).resolve().parents[2] / "db_hora.sql"
    sql = source.read_text(encoding="utf-8").split("-- BEGIN 0007\n")[1]
    sql, end, _ = sql.partition("-- END 0007")
    if not end:
        raise ValueError("Revisión SQL incompleta")
    op.get_bind().connection.driver_connection.execute(sql)


def downgrade():
    raise RuntimeError("La revisión de ausencias requiere restaurar un respaldo verificado")
