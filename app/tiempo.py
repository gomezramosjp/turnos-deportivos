from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

ZONA_HORARIA = ZoneInfo("America/Argentina/San_Juan")

def ahora_local():
    """Fecha y hora actual en San Juan, sin importar dónde corra el servidor."""
    return datetime.now(ZONA_HORARIA)

def inicio_turno(fecha, hora_inicio):
    """Devuelve un datetime con la fecha y hora de inicio del turno."""
    return datetime.combine(fecha, hora_inicio, tzinfo=ZONA_HORARIA)

def turno_empezado(fecha, hora_inicio, ahora=None):
    """True si el turno ya empezó."""
    if ahora is None:
        ahora = ahora_local()
    return inicio_turno(fecha, hora_inicio) <= ahora

def faltan_horas(horas, fecha, hora_inicio, ahora=None):
    """True si faltan esas horas o más para el turno."""
    if ahora is None:
        ahora = ahora_local()
    return inicio_turno(fecha, hora_inicio) - ahora >= timedelta(hours=horas)
