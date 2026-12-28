"""precios especiales

Revision ID: c3f8a2d57e14
Revises: b7e2f4a91c60
Create Date: 2026-12-28 00:10:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'c3f8a2d57e14'
down_revision = 'b7e2f4a91c60'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('precios_especiales',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('tipo_id', sa.Integer(), nullable=False),
    sa.Column('dia_semana', sa.SmallInteger(), nullable=False),
    sa.Column('hora_desde', sa.SmallInteger(), nullable=False),
    sa.Column('hora_hasta', sa.SmallInteger(), nullable=False),
    sa.Column('precio', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.CheckConstraint('dia_semana BETWEEN 0 AND 6', name='ck_especial_dia_valido'),
    sa.CheckConstraint('hora_desde >= 0 AND hora_desde < hora_hasta AND hora_hasta <= 24', name='ck_especial_franja_valida'),
    sa.CheckConstraint('precio > 0', name='ck_especial_precio_positivo'),
    sa.ForeignKeyConstraint(['tipo_id'], ['tipos_cancha.id'], ),
    sa.PrimaryKeyConstraint('id')
    )


def downgrade():
    op.drop_table('precios_especiales')
