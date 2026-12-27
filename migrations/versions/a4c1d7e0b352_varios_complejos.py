"""varios complejos

Revision ID: a4c1d7e0b352
Revises: 83ae872864eb
Create Date: 2026-12-27 20:00:00.000000

"""
import os

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'a4c1d7e0b352'
down_revision = '83ae872864eb'
branch_labels = None
depends_on = None

TABLAS = ('administradores', 'canchas', 'horarios_atencion', 'tipos_cancha')


def upgrade():
    # 1. La tabla nueva
    op.create_table('complejos',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('nombre', sa.String(length=40), nullable=False),
    sa.Column('slug', sa.String(length=40), nullable=False),
    sa.Column('whatsapp', sa.String(length=13), server_default='', nullable=False),
    sa.Column('plazo_sena', sa.SmallInteger(), server_default='15', nullable=False),
    sa.Column('horas_mover', sa.SmallInteger(), server_default='6', nullable=False),
    sa.Column('dias_reserva', sa.SmallInteger(), server_default='7', nullable=False),
    sa.CheckConstraint("slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'", name='ck_complejo_slug_valido'),
    sa.CheckConstraint('plazo_sena BETWEEN 5 AND 1440', name='ck_complejo_plazo_valido'),
    sa.CheckConstraint('horas_mover BETWEEN 0 AND 72', name='ck_complejo_horas_validas'),
    sa.CheckConstraint('dias_reserva BETWEEN 1 AND 14', name='ck_complejo_dias_validos'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('slug')
    )

    # 2. El primer complejo, con los ajustes guardados. Si el nombre o el WhatsApp
    #    no se cambiaron nunca desde el panel, salen de las variables de entorno.
    conexion = op.get_bind()
    conexion.execute(sa.text("""
        INSERT INTO complejos (nombre, slug, whatsapp, plazo_sena, horas_mover, dias_reserva)
        SELECT COALESCE(c.nombre, :nombre), 'complejo-demo', COALESCE(c.whatsapp, :whatsapp),
               COALESCE(c.plazo_sena, 15), COALESCE(c.horas_mover, 6), COALESCE(c.dias_reserva, 7)
        FROM (SELECT 1) AS una_fila LEFT JOIN configuracion c ON true
    """), {"nombre": os.environ.get("NOMBRE_COMPLEJO", "Complejo Demo")[:40],
           "whatsapp": os.environ.get("WHATSAPP_COMPLEJO", "")[:13]})
    op.drop_table('configuracion')

    # 3. Lo que ya estaba cargado pasa a ser de ese complejo
    for tabla in TABLAS:
        op.add_column(tabla, sa.Column('complejo_id', sa.Integer(), nullable=True))
        op.execute(f"UPDATE {tabla} SET complejo_id = (SELECT id FROM complejos)")
        op.alter_column(tabla, 'complejo_id', nullable=False)
        op.create_foreign_key(f'fk_{tabla}_complejo_id', tabla, 'complejos', ['complejo_id'], ['id'])

    # 4. Nombres y días dejan de ser únicos en toda la base: ahora, en cada complejo
    op.drop_constraint('tipos_cancha_nombre_key', 'tipos_cancha', type_='unique')
    op.create_unique_constraint('uq_tipo_complejo_nombre', 'tipos_cancha', ['complejo_id', 'nombre'])
    op.drop_constraint('canchas_nombre_key', 'canchas', type_='unique')
    op.create_unique_constraint('uq_cancha_complejo_nombre', 'canchas', ['complejo_id', 'nombre'])
    op.drop_constraint('horarios_atencion_dia_semana_key', 'horarios_atencion', type_='unique')
    op.create_unique_constraint('uq_horario_complejo_dia', 'horarios_atencion', ['complejo_id', 'dia_semana'])


def downgrade():
    # Solo se puede volver atrás mientras haya un único complejo
    op.create_table('configuracion',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('plazo_sena', sa.SmallInteger(), nullable=False),
    sa.Column('horas_mover', sa.SmallInteger(), nullable=False),
    sa.Column('dias_reserva', sa.SmallInteger(), server_default='7', nullable=False),
    sa.Column('nombre', sa.String(length=40), nullable=True),
    sa.Column('whatsapp', sa.String(length=13), nullable=True),
    sa.CheckConstraint('id = 1', name='ck_configuracion_una_fila'),
    sa.CheckConstraint('plazo_sena BETWEEN 5 AND 1440', name='ck_configuracion_plazo_valido'),
    sa.CheckConstraint('horas_mover BETWEEN 0 AND 72', name='ck_configuracion_horas_validas'),
    sa.CheckConstraint('dias_reserva BETWEEN 1 AND 14', name='ck_configuracion_dias_validos'),
    sa.PrimaryKeyConstraint('id')
    )
    # Con más de un complejo, el segundo id = 1 repetido corta la migración sin borrar nada
    op.execute("""
        INSERT INTO configuracion (id, plazo_sena, horas_mover, dias_reserva, nombre, whatsapp)
        SELECT 1, plazo_sena, horas_mover, dias_reserva, nombre, whatsapp FROM complejos
    """)

    op.drop_constraint('uq_horario_complejo_dia', 'horarios_atencion', type_='unique')
    op.drop_constraint('uq_cancha_complejo_nombre', 'canchas', type_='unique')
    op.drop_constraint('uq_tipo_complejo_nombre', 'tipos_cancha', type_='unique')
    for tabla in TABLAS:
        op.drop_column(tabla, 'complejo_id')
    op.create_unique_constraint('tipos_cancha_nombre_key', 'tipos_cancha', ['nombre'])
    op.create_unique_constraint('canchas_nombre_key', 'canchas', ['nombre'])
    op.create_unique_constraint('horarios_atencion_dia_semana_key', 'horarios_atencion', ['dia_semana'])
    op.drop_table('complejos')
