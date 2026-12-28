"""usuarios empleados

Revision ID: f8b3d6e2a490
Revises: e5a7c2f9b316
Create Date: 2026-12-28 17:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'f8b3d6e2a490'
down_revision = 'e5a7c2f9b316'
branch_labels = None
depends_on = None


def upgrade():
    # Los usuarios que ya existen quedan como dueños
    op.add_column('administradores', sa.Column('es_empleado', sa.Boolean(), server_default='false', nullable=False))


def downgrade():
    # Sin la columna, un empleado pasaría a ser dueño: se borran antes
    op.execute('DELETE FROM administradores WHERE es_empleado')
    op.drop_column('administradores', 'es_empleado')
