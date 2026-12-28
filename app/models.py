import enum
from app import db, login_manager
from app.tiempo import ZONA_HORARIA
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from flask import g
from flask_login import UserMixin, current_user
from typing import Optional
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Numeric, SmallInteger, String, Text, UniqueConstraint, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

class Complejo(db.Model):
    """Un cliente de la plataforma, con los ajustes que cambia desde su panel."""
    __tablename__ = "complejos"

    id: Mapped[int] = mapped_column(primary_key=True)
    nombre: Mapped[str] = mapped_column(String(40))
    slug: Mapped[str] = mapped_column(String(40), unique=True)   # su dirección: /complejo-demo
    whatsapp: Mapped[str] = mapped_column(String(13), default="", server_default="")
    plazo_sena: Mapped[int] = mapped_column(SmallInteger, default=15, server_default="15")    # minutos para pagar la seña
    horas_mover: Mapped[int] = mapped_column(SmallInteger, default=6, server_default="6")     # horas antes para mover el turno
    dias_reserva: Mapped[int] = mapped_column(SmallInteger, default=7, server_default="7")    # días que ve el cliente
    veces_mover: Mapped[int] = mapped_column(SmallInteger, default=1, server_default="1")     # veces que el cliente mueve un turno
    direccion: Mapped[str] = mapped_column(String(100), default="", server_default="")
    aviso: Mapped[str] = mapped_column(String(200), default="", server_default="")            # texto libre para el ticket

    __table_args__ = (
        CheckConstraint("slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'", name="ck_complejo_slug_valido"),
        CheckConstraint("plazo_sena BETWEEN 5 AND 1440", name="ck_complejo_plazo_valido"),
        CheckConstraint("horas_mover BETWEEN 0 AND 72", name="ck_complejo_horas_validas"),
        CheckConstraint("dias_reserva BETWEEN 1 AND 14", name="ck_complejo_dias_validos"),
        CheckConstraint("veces_mover BETWEEN 0 AND 3", name="ck_complejo_veces_validas"),
    )

    @classmethod
    def actual(cls):
        """El complejo con el que se trabaja: el de la dirección, el del admin o el primero."""
        if g.get("complejo"):   # lo guarda direcciones.py
            return g.complejo
        if current_user and current_user.is_authenticated:
            return current_user.complejo
        return db.session.scalars(db.select(cls).order_by(cls.id).limit(1)).one()


class CuentaMP(db.Model):
    """El permiso para cobrar en la cuenta de Mercado Pago de un complejo."""
    __tablename__ = "cuentas_mp"

    complejo_id: Mapped[int] = mapped_column(ForeignKey("complejos.id"), primary_key=True)
    nombre: Mapped[str] = mapped_column(String(100), default="")   # mail o usuario de la cuenta
    access_token: Mapped[str] = mapped_column(Text)                # cifrado, ver cuentas_mp.py
    refresh_token: Mapped[Optional[str]] = mapped_column(Text)     # cifrado
    vence: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))


class TipoCancha(db.Model):
    __tablename__ = "tipos_cancha"

    id: Mapped[int] = mapped_column(primary_key=True)
    complejo_id: Mapped[int] = mapped_column(ForeignKey("complejos.id"))
    nombre: Mapped[str] = mapped_column(String(30))
    precio_hora: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    monto_sena: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    precio_luz: Mapped[Optional[Decimal]] = mapped_column(Numeric(10, 2))
    hora_luz: Mapped[Optional[int]] = mapped_column(SmallInteger)

    especiales: Mapped[list["PrecioEspecial"]] = relationship(
        back_populates="tipo",
        order_by="PrecioEspecial.dia_semana, PrecioEspecial.hora_desde")

    __table_args__ = (
        UniqueConstraint("complejo_id", "nombre", name="uq_tipo_complejo_nombre"),
        CheckConstraint("precio_hora > 0", name="ck_tipo_precio_positivo"),
        CheckConstraint("monto_sena >= 0 AND monto_sena <= precio_hora", name="ck_tipo_sena_valida"),
        CheckConstraint("(precio_luz IS NULL) = (hora_luz IS NULL)", name="ck_tipo_luz_completa"),
        CheckConstraint("hora_luz BETWEEN 0 AND 23", name="ck_tipo_hora_luz_valida"),
        CheckConstraint("precio_luz >= monto_sena", name="ck_tipo_sena_valida_luz"),
    )

    def precio_normal(self, hora):
        """Precio de lista del turno que empieza a esa hora (un time), sin precios especiales."""
        if self.hora_luz is not None and hora.hour >= self.hora_luz:
            return self.precio_luz
        return self.precio_hora

    def precio_para(self, fecha, hora):
        """Lo que se cobra ese día a esa hora: el precio especial, si hay uno, o el normal."""
        precio = self.precio_normal(hora)
        for especial in self.especiales:
            if especial.toca_el(fecha, hora):
                precio = min(precio, especial.precio)   # un especial nunca encarece el turno
        return precio


class PrecioEspecial(db.Model):
    """Precio rebajado de un tipo de cancha, un día de la semana y en una franja horaria."""
    __tablename__ = "precios_especiales"

    id: Mapped[int] = mapped_column(primary_key=True)
    tipo_id: Mapped[int] = mapped_column(ForeignKey("tipos_cancha.id"))
    dia_semana: Mapped[int] = mapped_column(SmallInteger)
    hora_desde: Mapped[int] = mapped_column(SmallInteger)
    hora_hasta: Mapped[int] = mapped_column(SmallInteger)   # no incluida: de 15 a 16 es solo el turno de las 15
    precio: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    tipo: Mapped["TipoCancha"] = relationship(back_populates="especiales")

    __table_args__ = (
        CheckConstraint("dia_semana BETWEEN 0 AND 6", name="ck_especial_dia_valido"),
        CheckConstraint("hora_desde >= 0 AND hora_desde < hora_hasta AND hora_hasta <= 24",
                        name="ck_especial_franja_valida"),
        CheckConstraint("precio > 0", name="ck_especial_precio_positivo"),
    )

    def toca_el(self, fecha, hora):
        """True si el turno de ese día y esa hora lleva este precio."""
        return (fecha.weekday() == self.dia_semana
                and self.hora_desde <= hora.hour < self.hora_hasta)

    @property
    def horas(self):
        """Los turnos que abarca: de 15 a 17 son [15, 16]."""
        return list(range(self.hora_desde, self.hora_hasta))

    @property
    def precios_normales(self):
        """Los precios de lista de esos turnos: son dos si en el medio se prende la luz."""
        return sorted({self.tipo.precio_normal(time(h)) for h in self.horas})


class Cancha(db.Model):
    __tablename__ = "canchas"

    id: Mapped[int] = mapped_column(primary_key=True)
    complejo_id: Mapped[int] = mapped_column(ForeignKey("complejos.id"))
    nombre: Mapped[str] = mapped_column(String(50))
    activa: Mapped[bool] = mapped_column(default=True)
    tipo_id: Mapped[int] = mapped_column(ForeignKey("tipos_cancha.id"))
    tipo: Mapped["TipoCancha"] = relationship()
    complejo: Mapped["Complejo"] = relationship()

    __table_args__ = (
        UniqueConstraint("complejo_id", "nombre", name="uq_cancha_complejo_nombre"),
    )

class HorarioAtencion(db.Model):
    __tablename__ = "horarios_atencion"
    id: Mapped[int] = mapped_column(primary_key=True)
    complejo_id: Mapped[int] = mapped_column(ForeignKey("complejos.id"))
    dia_semana: Mapped[int] = mapped_column(SmallInteger)
    hora_apertura: Mapped[int] = mapped_column(SmallInteger)
    hora_cierre: Mapped[int] = mapped_column(SmallInteger)

    __table_args__ = (
        UniqueConstraint("complejo_id", "dia_semana", name="uq_horario_complejo_dia"),
        CheckConstraint("hora_apertura >= 0 AND hora_apertura <= 23", name="ck_horario_apertura_valida"),
        CheckConstraint("hora_cierre >= 1 AND hora_cierre <= 24", name="ck_horario_cierre_valida"),
        CheckConstraint("hora_apertura < hora_cierre", name="ck_horario_apertura_menor_cierre"),
        CheckConstraint("dia_semana BETWEEN 0 AND 6", name="ck_horario_dia_valido"),
        )

class DiaEspecial(db.Model):
    """Una fecha en que el complejo cierra o atiende en otro horario (feriados, asuetos)."""
    __tablename__ = "dias_especiales"

    id: Mapped[int] = mapped_column(primary_key=True)
    complejo_id: Mapped[int] = mapped_column(ForeignKey("complejos.id"))
    fecha: Mapped[date] = mapped_column()
    hora_apertura: Mapped[Optional[int]] = mapped_column(SmallInteger)   # las dos vacías: cerrado
    hora_cierre: Mapped[Optional[int]] = mapped_column(SmallInteger)

    __table_args__ = (
        UniqueConstraint("complejo_id", "fecha", name="uq_dia_especial_complejo_fecha"),
        CheckConstraint("(hora_apertura IS NULL) = (hora_cierre IS NULL)",
                        name="ck_dia_especial_horario_completo"),
        CheckConstraint("hora_apertura >= 0 AND hora_apertura < hora_cierre AND hora_cierre <= 24",
                        name="ck_dia_especial_horario_valido"),
    )

    @property
    def cerrado(self):
        return self.hora_apertura is None

class Administrador(UserMixin, db.Model):
    __tablename__ = "administradores"
    id: Mapped[int] = mapped_column(primary_key=True)
    complejo_id: Mapped[int] = mapped_column(ForeignKey("complejos.id"))
    usuario: Mapped[str] = mapped_column(String(50),unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    es_empleado: Mapped[bool] = mapped_column(default=False, server_default="false")   # ver empleados.py
    complejo: Mapped["Complejo"] = relationship()
    __table_args__ = (
        CheckConstraint("usuario <> ''", name="ck_administrador_usuario_no_vacio"),
    )
@login_manager.user_loader
def cargar_admin(admin_id):
    return db.session.get(Administrador, int(admin_id))

class EstadoTurno(enum.Enum):
    PENDIENTE_SENA = "PENDIENTE_SENA"
    SENADO = "SENADO"
    PAGADO = "PAGADO"
    CANCELADO = "CANCELADO"
    CONFIRMADO = "CONFIRMADO"

    @property
    def etiqueta(self):
        return {
            "PENDIENTE_SENA": "Pendiente de seña",
            "SENADO": "Señado",
            "PAGADO": "Pagado",
            "CANCELADO": "Cancelado",
            "CONFIRMADO": "Confirmado",
        }[self.value]

class TurnoFijo(db.Model):
    __tablename__ = "turnos_fijos"

    id: Mapped[int] = mapped_column(primary_key=True)
    tipo_id: Mapped[int] = mapped_column(ForeignKey("tipos_cancha.id"))
    dia_semana: Mapped[int] = mapped_column(SmallInteger)
    hora_inicio: Mapped[time] = mapped_column()
    nombre_cliente: Mapped[str] = mapped_column(String(100))
    telefono_cliente: Mapped[str] = mapped_column(String(20))
    desde: Mapped[date] = mapped_column()
    hasta: Mapped[Optional[date]] = mapped_column()
    activo: Mapped[bool] = mapped_column(default=True)
    tipo: Mapped["TipoCancha"] = relationship()

    __table_args__ = (
        CheckConstraint("dia_semana BETWEEN 0 AND 6", name="ck_turno_fijo_dia_valido"),
        CheckConstraint("hasta IS NULL OR hasta >= desde", name="ck_turno_fijo_rango_valido"),
        CheckConstraint(
            "EXTRACT(MINUTE FROM hora_inicio) = 0",
            name="ck_turno_fijo_hora_en_punto",
        ),
    )

    def toca_el(self, fecha):
        """True si ese día se juega este fijo."""
        return (fecha.weekday() == self.dia_semana
                and fecha >= self.desde
                and (self.hasta is None or fecha <= self.hasta))


class Turno(db.Model):
    __tablename__ = "turnos"

    id: Mapped[int] = mapped_column(primary_key=True)
    cancha_id: Mapped[int] = mapped_column(ForeignKey("canchas.id"))
    fecha: Mapped[date] = mapped_column()
    hora_inicio: Mapped[time] = mapped_column()
    nombre_cliente: Mapped[str] = mapped_column(String(100))
    telefono_cliente: Mapped[str] = mapped_column(String(20))
    codigo_reserva: Mapped[str] = mapped_column(String(12), unique=True)
    precio: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    monto_sena: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    monto_pagado: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=0, server_default="0")
    estado: Mapped[EstadoTurno] = mapped_column(default=EstadoTurno.PENDIENTE_SENA)
    plazo_sena: Mapped[int] = mapped_column(SmallInteger, default=15, server_default="15")   # minutos
    creado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now())
    cancelado_en: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    motivo_cancelacion: Mapped[Optional[str]] = mapped_column(String(10))
    mp_order_id: Mapped[Optional[str]] = mapped_column(String(64))   # id de la orden de pago
    turno_fijo_id: Mapped[Optional[int]] = mapped_column(ForeignKey("turnos_fijos.id"))
    veces_movido: Mapped[int] = mapped_column(SmallInteger, default=0, server_default="0")   # por el cliente


    __table_args__ = (
        Index(
            "uq_turno_activo",
            "cancha_id", "fecha", "hora_inicio",
            unique=True,
            postgresql_where=text("estado <> 'CANCELADO'"),
        ),
        Index("ix_turno_fecha", "fecha"),                          # agenda y métricas
        Index("ix_turno_fijo_fecha", "turno_fijo_id", "fecha"),    # generación de turnos fijos
        Index("ix_turno_pendiente", "creado_en",                   # señas vencidas
            postgresql_where=text("estado = 'PENDIENTE_SENA'")),
        CheckConstraint("precio > 0", name="ck_turno_precio_positivo"),
        CheckConstraint(
            "monto_sena >= 0 AND monto_sena <= precio",
            name="ck_turno_sena_valida",
        ),
        CheckConstraint(
            "EXTRACT(MINUTE FROM hora_inicio) = 0 AND EXTRACT(SECOND FROM hora_inicio) = 0",
            name="ck_turno_hora_en_punto",
        ),
        CheckConstraint(
            "monto_pagado >= 0 AND monto_pagado <= precio",
            name="ck_turno_pagado_valido",
        ),
    )




    @property
    def resta(self):
        return self.precio - self.monto_pagado

    def registrar_pago(self, monto):
        """Suma un pago y actualiza el estado."""
        self.monto_pagado += monto
        if self.monto_pagado >= self.precio:
            self.estado = EstadoTurno.PAGADO
        elif self.monto_pagado >= self.monto_sena:
            self.estado = EstadoTurno.SENADO

    @property
    def vence_sena(self):
        """Hasta cuándo puede señar, en hora de San Juan."""
        return (self.creado_en + timedelta(minutes=self.plazo_sena)).astimezone(ZONA_HORARIA)




                                      



