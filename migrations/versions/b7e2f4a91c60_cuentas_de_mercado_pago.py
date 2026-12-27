"""cuentas de mercado pago

Revision ID: b7e2f4a91c60
Revises: a4c1d7e0b352
Create Date: 2026-12-27 20:40:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'b7e2f4a91c60'
down_revision = 'a4c1d7e0b352'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('cuentas_mp',
    sa.Column('complejo_id', sa.Integer(), nullable=False),
    sa.Column('nombre', sa.String(length=100), nullable=False),
    sa.Column('access_token', sa.Text(), nullable=False),
    sa.Column('refresh_token', sa.Text(), nullable=True),
    sa.Column('vence', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['complejo_id'], ['complejos.id'], ),
    sa.PrimaryKeyConstraint('complejo_id')
    )


def downgrade():
    op.drop_table('cuentas_mp')
