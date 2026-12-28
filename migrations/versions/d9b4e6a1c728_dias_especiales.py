"""dias especiales

Revision ID: d9b4e6a1c728
Revises: c3f8a2d57e14
Create Date: 2026-12-28 00:30:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'd9b4e6a1c728'
down_revision = 'c3f8a2d57e14'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('dias_especiales',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('complejo_id', sa.Integer(), nullable=False),
    sa.Column('fecha', sa.Date(), nullable=False),
    sa.Column('hora_apertura', sa.SmallInteger(), nullable=True),
    sa.Column('hora_cierre', sa.SmallInteger(), nullable=True),
    sa.CheckConstraint('(hora_apertura IS NULL) = (hora_cierre IS NULL)', name='ck_dia_especial_horario_completo'),
    sa.CheckConstraint('hora_apertura >= 0 AND hora_apertura < hora_cierre AND hora_cierre <= 24', name='ck_dia_especial_horario_valido'),
    sa.ForeignKeyConstraint(['complejo_id'], ['complejos.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('complejo_id', 'fecha', name='uq_dia_especial_complejo_fecha')
    )


def downgrade():
    op.drop_table('dias_especiales')
