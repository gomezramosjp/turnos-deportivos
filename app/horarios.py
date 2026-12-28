from datetime import date

from flask import Blueprint, render_template, abort, flash, redirect, request, url_for
from flask_login import login_required
from app import db
from app.disponibilidad import cancelar_vencidos
from app.models import Complejo, DiaEspecial, HorarioAtencion, Turno, EstadoTurno
from app.propios import propio_o_404, propios
from app.tiempo import ahora_local, turno_empezado

bp = Blueprint("horarios", __name__, url_prefix="/admin/horarios")

DIAS = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]

@bp.route("/")
@login_required
def listar():
    horarios = db.session.scalars(propios(HorarioAtencion)).all()
    por_dia = {h.dia_semana: h for h in horarios}
    especiales = db.session.scalars(
        propios(DiaEspecial).where(DiaEspecial.fecha >= ahora_local().date())
        .order_by(DiaEspecial.fecha)).all()
    return render_template("horarios/listado.html", dias=DIAS, por_dia=por_dia, especiales=especiales)

@bp.route("/<int:dia>/editar", methods=["GET", "POST"])
@login_required
def editar(dia):
    if not 0 <= dia <= 6:
        abort(404)
    horario = db.session.scalar(
        propios(HorarioAtencion).filter_by(dia_semana=dia)
    )
    if request.method == "POST":
        try:
            apertura = int(request.form["hora_apertura"])
            cierre = int(request.form["hora_cierre"])
        except ValueError:
            flash("Las horas tienen que ser números enteros.")
        else:
            if not (0 <= apertura < cierre <= 24):
                flash("La apertura tiene que ser antes del cierre, entre 0 y 24.")
            else:
                if horario is None:
                    horario = HorarioAtencion(dia_semana=dia, complejo_id=Complejo.actual().id)
                    db.session.add(horario)
                horario.hora_apertura = apertura
                horario.hora_cierre = cierre
                db.session.commit()
                flash(f"Horario del {DIAS[dia]} guardado.", "ok")
                return redirect(url_for("horarios.listar"))
    return render_template("horarios/form.html", nombre=DIAS[dia], horario=horario)

@bp.route("/<int:dia>/cerrar", methods=["POST"])
@login_required
def cerrar(dia):
    if not 0 <= dia <= 6:
        abort(404)
    hoy = ahora_local().date()
    futuros = db.session.scalars(
        propios(Turno).where(
            Turno.fecha >= hoy,
            Turno.estado != EstadoTurno.CANCELADO,
        )
    )
    # Las fechas con horario propio no dependen del horario de la semana
    aparte = set(db.session.scalars(propios(DiaEspecial).with_only_columns(DiaEspecial.fecha)))
    afectados = [t for t in futuros if t.fecha.weekday() == dia and t.fecha not in aparte]
    if afectados:
        flash(f"No se puede cerrar el {DIAS[dia]}: hay {len(afectados)} "
              "turno(s) reservado(s). Cancelalos desde la agenda primero.")
        return redirect(url_for("horarios.listar"))
    horario = db.session.scalar(
        propios(HorarioAtencion).filter_by(dia_semana=dia)
    )
    if horario is not None:
        db.session.delete(horario)
        db.session.commit()
    flash(f"El {DIAS[dia]} queda cerrado.", "ok")
    return redirect(url_for("horarios.listar"))


def quedan_afuera(fecha, apertura, cierre):
    """Turnos de esa fecha, sin empezar, fuera de ese horario (None: cerrado)."""
    cancelar_vencidos()
    turnos = db.session.scalars(propios(Turno).where(
        Turno.fecha == fecha, Turno.estado != EstadoTurno.CANCELADO))
    return [t for t in turnos
            if not turno_empezado(t.fecha, t.hora_inicio)
            and (apertura is None or not apertura <= t.hora_inicio.hour < cierre)]


def avisar_afuera(fecha, afuera):
    flash(f"El {fecha:%d/%m} hay {len(afuera)} turno(s) reservado(s) que quedarían afuera. "
          "Movelos o cancelalos desde la agenda primero.")


def leer_dia_especial(form):
    """Devuelve (fecha, apertura, cierre, error). Sin apertura ni cierre: cerrado."""
    try:
        fecha = date.fromisoformat(form.get("fecha", ""))
    except ValueError:
        return None, None, None, "Elegí la fecha."
    if fecha < ahora_local().date():
        return fecha, None, None, "Esa fecha ya pasó."
    if form.get("abre") != "si":
        return fecha, None, None, None
    apertura = form.get("hora_apertura", type=int)
    cierre = form.get("hora_cierre", type=int)
    if apertura is None or cierre is None or not 0 <= apertura < cierre <= 24:
        return fecha, None, None, "Elegí a qué hora abre y a qué hora cierra."
    return fecha, apertura, cierre, None


@bp.route("/especiales", methods=["GET", "POST"])
@login_required
def dia_especial():
    """Carga una fecha especial o, si ya estaba cargada, la cambia."""
    if request.method == "POST":
        fecha, apertura, cierre, error = leer_dia_especial(request.form)
        afuera = [] if error else quedan_afuera(fecha, apertura, cierre)
        if error:
            flash(error)
        elif afuera:
            avisar_afuera(fecha, afuera)
        else:
            especial = db.session.scalar(propios(DiaEspecial).filter_by(fecha=fecha))
            if especial is None:
                especial = DiaEspecial(fecha=fecha, complejo_id=Complejo.actual().id)
                db.session.add(especial)
            especial.hora_apertura, especial.hora_cierre = apertura, cierre
            db.session.commit()
            flash(f"Listo, el {fecha:%d/%m} "
                  + (f"abre de {apertura} a {cierre} hs." if cierre else "queda cerrado."), "ok")
            return redirect(url_for("horarios.listar"))
        return render_template("horarios/especial.html", v=request.form, hoy=ahora_local().date())

    especial = None
    if request.args.get("fecha"):
        especial = db.session.scalar(propios(DiaEspecial).where(
            db.cast(DiaEspecial.fecha, db.String) == request.args["fecha"]))
    v = {}
    if especial:
        v = {"fecha": especial.fecha, "abre": "no" if especial.cerrado else "si",
             "hora_apertura": especial.hora_apertura, "hora_cierre": especial.hora_cierre}
    return render_template("horarios/especial.html", v=v, hoy=ahora_local().date())


@bp.route("/especiales/<int:id>/quitar", methods=["POST"])
@login_required
def quitar_especial(id):
    """La fecha vuelve al horario de la semana."""
    especial = propio_o_404(DiaEspecial, id)
    normal = db.session.scalar(
        propios(HorarioAtencion).filter_by(dia_semana=especial.fecha.weekday()))
    afuera = quedan_afuera(especial.fecha, normal and normal.hora_apertura,
                           normal and normal.hora_cierre)
    if afuera:
        avisar_afuera(especial.fecha, afuera)
    else:
        db.session.delete(especial)
        db.session.commit()
        flash(f"Listo, el {especial.fecha:%d/%m} vuelve al horario de siempre.", "ok")
    return redirect(url_for("horarios.listar"))
