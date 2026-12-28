"""direccion, aviso y veces para mover

Revision ID: e5a7c2f9b316
Revises: d9b4e6a1c728
Create Date: 2026-12-28 16:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'e5a7c2f9b316'
down_revision = 'd9b4e6a1c728'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('complejos', schema=None) as batch_op:
        batch_op.add_column(sa.Column('direccion', sa.String(length=100), server_default='', nullable=False))
        batch_op.add_column(sa.Column('aviso', sa.String(length=200), server_default='', nullable=False))
        batch_op.add_column(sa.Column('veces_mover', sa.SmallInteger(), server_default='1', nullable=False))
        batch_op.create_check_constraint('ck_complejo_veces_validas', 'veces_mover BETWEEN 0 AND 3')

    # De sí/no a cantidad: el que ya se había movido pasa a 1
    op.add_column('turnos', sa.Column('veces_movido', sa.SmallInteger(), server_default='0', nullable=False))
    op.execute('UPDATE turnos SET veces_movido = 1 WHERE movido_por_cliente')
    op.drop_column('turnos', 'movido_por_cliente')


def downgrade():
    op.add_column('turnos', sa.Column('movido_por_cliente', sa.Boolean(), server_default='false', nullable=False))
    op.execute('UPDATE turnos SET movido_por_cliente = veces_movido > 0')
    op.drop_column('turnos', 'veces_movido')

    with op.batch_alter_table('complejos', schema=None) as batch_op:
        batch_op.drop_constraint('ck_complejo_veces_validas', type_='check')
        batch_op.drop_column('veces_mover')
        batch_op.drop_column('aviso')
        batch_op.drop_column('direccion')
