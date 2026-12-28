"""El Excel y el PDF de las métricas. Reciben los números ya calculados por metricas.py."""
from io import BytesIO
from pathlib import Path

import xlsxwriter
from flask import current_app
from fpdf import FPDF

from app.horarios import DIAS
from app.models import EstadoTurno
from app.tiempo import ahora_local

VERDE = "#398712"
VERDE_OSCURO = "#10330f"
MOTIVOS = {"vencido": "Venció sin seña", "cliente": "Lo canceló el cliente",
           "admin": "Lo canceló el complejo"}


def periodo(datos):
    """'diciembre 2026' o 'diciembre 2026 · Fútbol 5' si hay un tipo elegido."""
    mes = datos["titulo_mes"].lower()
    if datos["tipo"]:
        return f"{mes} · {datos['tipo'].nombre}"
    return mes


# ---------- Excel ----------

COLUMNAS = [("Fecha", 12), ("Día", 12), ("Hora", 8), ("Cancha", 16), ("Tipo", 14),
            ("Cliente", 26), ("Teléfono", 14), ("Estado", 18), ("Precio", 12),
            ("Pagado", 12), ("Resta", 12), ("Motivo de cancelación", 24)]


def armar_excel(datos, turnos, complejo):
    archivo = BytesIO()
    # strings_to_formulas=False: si un cliente se anota como "=algo", queda como texto
    libro = xlsxwriter.Workbook(archivo, {
        "in_memory": True, "strings_to_formulas": False, "strings_to_urls": False})
    libro.formats[0].set_font_name("Arial")
    libro.formats[0].set_font_size(10)

    def formato(**extra):
        return libro.add_format({"font_name": "Arial", "font_size": 10, **extra})

    f = {
        "titulo": formato(bold=True, font_size=16, font_color=VERDE_OSCURO),
        "gris": formato(font_color="#6b7280"),
        "nota": formato(font_color="#6b7280", indent=1),
        "seccion": formato(bold=True, font_size=12, font_color=VERDE_OSCURO),
        "cabecera": formato(bold=True, font_color="#ffffff", bg_color=VERDE_OSCURO),
        "cabecera_der": formato(bold=True, font_color="#ffffff", bg_color=VERDE_OSCURO, align="right"),
        "cabecera_centro": formato(bold=True, font_color="#ffffff", bg_color=VERDE_OSCURO, align="center"),
        "texto": formato(),
        "numero": formato(num_format="0"),
        "pesos": formato(num_format='"$"#,##0'),
        "porcentaje": formato(num_format="0%"),
        "celda": formato(num_format="0%", align="center"),
        "cerrado": formato(align="center", font_color="#9ca3af", bg_color="#f4f5f7"),
        "fecha": formato(num_format="dd/mm/yyyy", align="left"),
        "hora": formato(num_format="hh:mm", align="left"),
    }
    resumen = libro.add_worksheet("Resumen")   # la primera hoja es la que se abre
    hoja_resumen(libro, resumen, datos, len(turnos), complejo, f)
    hoja_horarios(libro.add_worksheet("Horarios"), datos, f)
    hoja_clientes(libro.add_worksheet("Clientes"), datos, f)
    hoja_turnos(libro.add_worksheet("Turnos"), turnos, f)
    libro.close()
    archivo.seek(0)   # vuelve al principio, para que send_file lo lea entero
    return archivo


def hoja_resumen(libro, hoja, datos, cantidad, complejo, f):
    """Los totales son fórmulas sobre la hoja Turnos: si se corrige un turno, se actualizan.

    El último dato de write_formula es el resultado ya calculado, para los programas
    que muestran la planilla sin recalcular (la vista previa del celular, por ejemplo).
    """
    ultima = max(cantidad, 1) + 1

    def rango(columna):
        return f"Turnos!${columna}$2:${columna}${ultima}"

    vigente = f'{rango("H")},"<>Cancelado"'
    hoja.hide_gridlines(2)
    hoja.set_column("A:A", 26)
    hoja.set_column("B:C", 14)
    hoja.write("A1", complejo, f["titulo"])
    hoja.write("A2", f"Métricas de {periodo(datos)}", f["texto"])
    hoja.write("A3", f"Generado el {ahora_local():%d/%m/%Y a las %H:%M}", f["gris"])

    cancelados = datos["vencidos"] + datos["otros_cancelados"]
    filas = [
        ("Cobrado", f"=SUM({rango('J')})", "pesos", float(datos["cobrado"]),
         "Incluye las señas de turnos cancelados"),
        ("Por cobrar", f"=SUMIFS({rango('K')},{vigente})", "pesos", float(datos["por_cobrar"]),
         "Lo que falta pagar de los turnos vigentes"),
        ("Turnos tomados", f"=COUNTIFS({rango('A')},\"<>\",{vigente})", "numero", datos["tomados"], ""),
        ("Turnos posibles", None, "numero", datos["capacidad"],
         "Horas abiertas del mes por canchas activas"),
        ("Ocupación", "=IF(B8=0,0,B7/B8)", "porcentaje",
         datos["tomados"] / datos["capacidad"] if datos["capacidad"] else 0, ""),
        ("Cancelados", f'=COUNTIFS({rango("H")},"Cancelado")', "numero", cancelados, ""),
        ("Vencidos sin seña", f'=COUNTIFS({rango("L")},"{MOTIVOS["vencido"]}")', "numero",
         datos["vencidos"], "Ya están contados en Cancelados"),
    ]
    for n, (nombre, formula, estilo, valor, nota) in enumerate(filas, start=4):
        hoja.write(n, 0, nombre, f["texto"])
        if formula:
            hoja.write_formula(n, 1, formula, f[estilo], valor)
        else:
            hoja.write_number(n, 1, valor, f[estilo])
        hoja.write(n, 2, nota, f["nota"])

    hoja.write("A13", "Ocupación por cancha", f["seccion"])
    hoja.write("A14", "Cancha", f["cabecera"])
    hoja.write("B14", "Turnos", f["cabecera_der"])
    hoja.write("C14", "Ocupación", f["cabecera_der"])
    por_cancha = datos["por_cancha"]
    for n, (nombre, turnos, _) in enumerate(por_cancha, start=14):
        hoja.write_string(n, 0, nombre, f["texto"])
        hoja.write_formula(n, 1, f"=COUNTIFS({rango('D')},A{n + 1},{vigente})", f["numero"], turnos)
        # Cada cancha tiene la misma cantidad de turnos posibles: el total sobre las canchas
        posibles = datos["capacidad"] / len(por_cancha)
        hoja.write_formula(n, 2, f"=IF($B$8=0,0,B{n + 1}/($B$8/{len(por_cancha)}))",
                           f["porcentaje"], turnos / posibles if posibles else 0)
    if por_cancha:
        fin = 13 + len(por_cancha)
        grafico = libro.add_chart({"type": "bar"})
        grafico.add_series({
            "categories": ["Resumen", 14, 0, fin, 0], "values": ["Resumen", 14, 2, fin, 2],
            "fill": {"color": VERDE}, "gap": 60,
            "data_labels": {"value": True, "font": {"name": "Arial"}}})
        grafico.set_title({"name": "Ocupación por cancha", "overlay": False,
                           "name_font": {"name": "Arial", "size": 12}})
        grafico.set_legend({"none": True})
        grafico.set_x_axis({"min": 0, "max": 1, "num_format": "0%",
                            "major_gridlines": {"visible": True, "line": {"color": "#e5e7eb"}}})
        grafico.set_y_axis({"reverse": True})   # la primera cancha, arriba
        grafico.set_size({"width": 520, "height": 110 + 36 * len(por_cancha)})
        hoja.insert_chart("E13", grafico)
    hoja.set_landscape()
    hoja.set_paper(9)   # A4
    hoja.fit_to_pages(1, 1)


def hoja_horarios(hoja, datos, f):
    """¿Cuándo se llena? Día por hora, con el color de fondo según la ocupación."""
    hoja.hide_gridlines(2)
    hoja.set_column("A:A", 8)
    hoja.set_column("B:H", 11)
    hoja.write(0, 0, "Hora", f["cabecera"])
    for d, dia in enumerate(datos["dias"], start=1):
        hoja.write(0, d, dia, f["cabecera_centro"])
    for n, (hora, fila) in enumerate(datos["grilla"], start=1):
        hoja.write(n, 0, f"{hora} h", f["texto"])
        for d, pct in enumerate(fila, start=1):
            if pct is None:
                hoja.write(n, d, "Cerrado", f["cerrado"])
            else:
                hoja.write_number(n, d, pct / 100, f["celda"])
    if datos["grilla"]:
        hoja.conditional_format(1, 1, len(datos["grilla"]), 7, {
            "type": "2_color_scale", "min_type": "num", "max_type": "num",
            "min_value": 0, "max_value": 1, "min_color": "#ffffff", "max_color": "#6cb344"})
    hoja.freeze_panes(1, 1)
    hoja.set_landscape()
    hoja.set_paper(9)
    hoja.fit_to_pages(1, 1)


def hoja_clientes(hoja, datos, f):
    hoja.hide_gridlines(2)
    hoja.set_column("A:A", 5)
    hoja.set_column("B:B", 28)
    hoja.set_column("C:E", 14)
    for c, (titulo, estilo) in enumerate([("#", "cabecera"), ("Cliente", "cabecera"),
                                          ("Teléfono", "cabecera"), ("Turnos", "cabecera_der"),
                                          ("Pagó", "cabecera_der")]):
        hoja.write(0, c, titulo, f[estilo])
    for n, (nombre, telefono, turnos, pagado) in enumerate(datos["clientes"], start=1):
        hoja.write_number(n, 0, n, f["texto"])
        hoja.write_string(n, 1, nombre, f["texto"])
        hoja.write_string(n, 2, telefono, f["texto"])
        hoja.write_number(n, 3, turnos, f["numero"])
        hoja.write_number(n, 4, pagado, f["pesos"])
    hoja.freeze_panes(1, 0)


def hoja_turnos(hoja, turnos, f):
    """Un turno por fila. La hoja Resumen suma estas columnas: no cambiarlas de lugar."""
    for c, (titulo, ancho) in enumerate(COLUMNAS):
        hoja.set_column(c, c, ancho)
        hoja.write(0, c, titulo, f["cabecera_der" if titulo in ("Precio", "Pagado", "Resta") else "cabecera"])
    for n, (t, cancha) in enumerate(turnos, start=1):
        hoja.write_datetime(n, 0, t.fecha, f["fecha"])
        hoja.write_string(n, 1, DIAS[t.fecha.weekday()], f["texto"])
        hoja.write_datetime(n, 2, t.hora_inicio, f["hora"])
        hoja.write_string(n, 3, cancha.nombre, f["texto"])
        hoja.write_string(n, 4, cancha.tipo.nombre, f["texto"])
        hoja.write_string(n, 5, t.nombre_cliente, f["texto"])
        hoja.write_string(n, 6, t.telefono_cliente, f["texto"])   # como texto, para no perder dígitos
        hoja.write_string(n, 7, t.estado.etiqueta, f["texto"])
        hoja.write_number(n, 8, t.precio, f["pesos"])
        hoja.write_number(n, 9, t.monto_pagado, f["pesos"])
        cancelado = t.estado == EstadoTurno.CANCELADO   # no debe nada
        hoja.write_formula(n, 10, f'=IF(H{n + 1}="Cancelado",0,I{n + 1}-J{n + 1})', f["pesos"],
                           0 if cancelado else float(t.resta))
        if cancelado:
            hoja.write_string(n, 11, MOTIVOS.get(t.motivo_cancelacion, ""), f["nota"])
    hoja.autofilter(0, 0, max(len(turnos), 1), len(COLUMNAS) - 1)
    hoja.freeze_panes(1, 0)
    hoja.set_landscape()
    hoja.set_paper(9)
    hoja.fit_to_pages(1, 0)   # una hoja de ancho y las que hagan falta de largo
    hoja.repeat_rows(0)


# ---------- PDF ----------

NEGRO, GRIS, BORDE, FONDO = (31, 41, 55), (107, 114, 128), (229, 231, 235), (244, 245, 247)
MARGEN, ANCHO = 14, 182   # en milímetros: una A4 mide 210 de ancho


class Informe(FPDF):
    """Una A4 con el encabezado verde en la primera hoja y el pie en todas."""

    def __init__(self, complejo, periodo):
        super().__init__(format="A4")
        self.complejo, self.periodo = complejo, periodo
        self.marca = current_app.config["MARCA"]
        self.set_title(f"Métricas de {complejo}, {periodo}")
        self.set_margins(MARGEN, 14)
        self.set_auto_page_break(True, margin=18)

    def normalize_text(self, text):
        """Helvetica no tiene emojis ni letras raras: se reemplazan por ? en vez de fallar."""
        return super().normalize_text(text.encode("latin-1", "replace").decode("latin-1"))

    def header(self):
        if self.page_no() > 1:
            return
        self.set_fill_color(VERDE_OSCURO)
        self.rect(0, 0, 210, 38, style="F")
        self.image(Path(current_app.static_folder) / "img" / "logo.svg", MARGEN, 8, 6)
        self.set_text_color(255, 255, 255)
        self.escribir(MARGEN + 8, 8, self.marca, 10, alto=6)
        self.escribir(MARGEN, 17, self.complejo, 20, "B", alto=9)
        self.escribir(MARGEN, 27, f"Métricas de {self.periodo}", 11, alto=5)
        self.set_y(46)

    def footer(self):
        self.set_text_color(*GRIS)
        self.escribir(MARGEN, 285, f"Generado el {ahora_local():%d/%m/%Y a las %H:%M}", 8)
        self.escribir(MARGEN + ANCHO - 17.5, 285, f"Página {self.page_no()} de {{nb}}", 8)   # {nb}: el total

    def escribir(self, x, y, texto, tamano, negrita="", ancho=ANCHO, alto=4, lado="L"):
        """Un renglón en esa posición. Si no entra en el ancho, achica la letra."""
        self.set_font("Helvetica", negrita, tamano)
        largo = self.get_string_width(texto)
        if largo > ancho:
            self.set_font_size(tamano * ancho / largo)
        self.set_xy(x, y)
        self.c_margin = 0
        self.cell(ancho, alto, texto, align=lado)

    def seccion(self, titulo, alto):
        """Título de un bloque. Si el bloque no entra en lo que queda, pasa a otra hoja."""
        if self.will_page_break(alto):
            self.add_page()
        self.set_text_color(*NEGRO)
        self.escribir(MARGEN, self.get_y(), titulo, 13, "B", alto=6)
        self.set_y(self.get_y() + 9)


def armar_pdf(datos, complejo):
    pesos = current_app.jinja_env.filters["pesos"]   # el mismo formato que en las páginas
    pdf = Informe(complejo, periodo(datos))
    pdf.add_page()
    numeros(pdf, [
        ("Cobrado", pesos(datos["cobrado"]), ""),
        ("Por cobrar", pesos(datos["por_cobrar"]), ""),
        ("Ocupación", f"{datos['ocupacion']}%", f"{datos['tomados']} de {datos['capacidad']} turnos"),
        ("Cancelados", str(datos["vencidos"] + datos["otros_cancelados"]),
         f"{datos['vencidos']} vencidos sin seña"),
    ])
    if datos["por_cancha"]:
        barras(pdf, datos["por_cancha"])
    if datos["grilla"]:
        calor(pdf, datos["grilla"], datos["dias"])
    clientes(pdf, datos["clientes"], pesos)
    return BytesIO(pdf.output())


def numeros(pdf, tarjetas):
    """Los cuatro números de arriba, en recuadros."""
    y, separacion = pdf.get_y(), 4
    ancho = (ANCHO - separacion * 3) / 4
    pdf.set_draw_color(*BORDE)
    for n, (nombre, valor, detalle) in enumerate(tarjetas):
        x = MARGEN + n * (ancho + separacion)
        pdf.rect(x, y, ancho, 24, round_corners=True, corner_radius=2)
        pdf.set_text_color(*GRIS)
        pdf.escribir(x + 4, y + 3, nombre, 9, ancho=ancho - 8)
        pdf.escribir(x + 4, y + 17, detalle, 8, ancho=ancho - 8)
        pdf.set_text_color(*NEGRO)
        pdf.escribir(x + 4, y + 8.5, valor, 16, "B", ancho=ancho - 8, alto=7)
    pdf.set_y(y + 31)


def barras(pdf, por_cancha):
    fila = 6.5
    pdf.seccion("Ocupación por cancha", 9 + fila)
    for nombre, turnos, pct in por_cancha:
        if pdf.will_page_break(fila):
            pdf.add_page()
        y = pdf.get_y()
        pdf.set_text_color(*NEGRO)
        pdf.escribir(MARGEN, y, nombre, 9.5, ancho=36)
        pdf.set_fill_color(*BORDE)
        pdf.rect(MARGEN + 40, y + 0.5, 110, 3, style="F")
        pdf.set_fill_color(VERDE)
        if pct:
            pdf.rect(MARGEN + 40, y + 0.5, 110 * min(pct, 100) / 100, 3, style="F")
        pdf.escribir(MARGEN + 152, y, f"{pct}% · {turnos} turnos", 9, ancho=30, lado="R")
        pdf.set_y(y + fila)
    pdf.set_y(pdf.get_y() + 3)


def calor(pdf, grilla, dias):
    """¿Cuándo se llena? Cuanto más verde, más ocupado."""
    alto, primera = 5.6, 14
    ancho = (ANCHO - primera) / 7
    pdf.seccion("¿Cuándo se llena?", 9 + alto * (len(grilla) + 1) + 6)
    y = pdf.get_y()
    pdf.set_text_color(*GRIS)
    for d, dia in enumerate(dias):
        pdf.escribir(MARGEN + primera + d * ancho, y, dia, 8.5, ancho=ancho, alto=alto, lado="C")
    pdf.set_draw_color(255, 255, 255)   # la línea blanca separa las celdas
    for hora, fila in grilla:
        y += alto
        pdf.set_text_color(*GRIS)
        pdf.escribir(MARGEN, y, f"{hora} h", 8.5, ancho=primera, alto=alto)
        for d, pct in enumerate(fila):
            x = MARGEN + primera + d * ancho
            # De blanco (0%) al verde de la app (100%), como en la página
            color = FONDO if pct is None else [255 - (255 - c) * pct / 100 for c in (57, 135, 18)]
            pdf.set_fill_color(*map(int, color))
            pdf.rect(x, y, ancho, alto, style="DF")
            pdf.set_text_color(*(GRIS if pct is None else (255, 255, 255) if pct >= 60 else NEGRO))
            pdf.escribir(x, y, "-" if pct is None else f"{pct}%", 8.5, ancho=ancho, alto=alto, lado="C")
    pdf.set_text_color(*GRIS)
    pdf.escribir(MARGEN, y + alto + 1, "Porcentaje de canchas ocupadas a cada hora. Guion: cerrado.", 8)
    pdf.set_y(y + alto + 10)


def clientes(pdf, filas, pesos):
    alto = 6
    pdf.seccion("Clientes frecuentes", 9 + alto * (max(len(filas), 1) + 1))
    if not filas:
        pdf.set_text_color(*GRIS)
        pdf.escribir(MARGEN, pdf.get_y(), "Todavía no hay turnos este mes.", 9.5)
        return
    columnas = [(0, 8, "L"), (8, 80, "L"), (90, 36, "L"), (126, 22, "R"), (148, 34, "R")]   # x, ancho, lado

    def renglon(valores, y, negrita=""):
        for (x, ancho, lado), valor in zip(columnas, valores):
            pdf.escribir(MARGEN + x, y, valor, 9.5, negrita, ancho=ancho, alto=alto, lado=lado)
        pdf.line(MARGEN, y + alto, MARGEN + ANCHO, y + alto)

    y = pdf.get_y()
    pdf.set_draw_color(*BORDE)
    pdf.set_text_color(*GRIS)
    renglon(["#", "Cliente", "Teléfono", "Turnos", "Pagó"], y, "B")
    pdf.set_text_color(*NEGRO)
    for n, (nombre, telefono, turnos, pagado) in enumerate(filas, start=1):
        renglon([str(n), nombre, telefono, str(turnos), pesos(pagado)], y + alto * n)
