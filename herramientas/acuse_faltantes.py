"""PDF del acuse de entrega de documentación a resguardo (GD).

Es el diseño del script de Colab "ACUSE EXPEDIENTES FALTANTES": carta vertical,
rojos MG, una columna por documento, bloque de totales y firma de quien recibe.
Aquí solo se dibuja; qué expedientes van lo decide faltantes.py y lo confirma
el usuario en la página (vista_acuse.py).
"""

import io
import os
from dataclasses import dataclass

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

from . import faltantes as _falt
from . import nombres_archivo as _nombres

MG_ROJO = HexColor("#E4002B")
MG_ROJO_OSCURO = HexColor("#7A0019")
MG_GRIS_CLARO = HexColor("#EAEAEA")
MG_GRIS_OSCURO = HexColor("#2B2B2B")
AMARILLO_INPUT = HexColor("#FFF7CC")
BLANCO = HexColor("#FFFFFF")
NEGRO = HexColor("#000000")
BORDE_GRIS = HexColor("#B0B0B0")

FONT, FONT_BOLD, FONT_IT = "Helvetica", "Helvetica-Bold", "Helvetica-Oblique"

# Código -> encabezado de su columna, en el orden de la tabla.
DOC_COLUMNS = [
    ("SOL", "Solicitud de Crédito"), ("BDC", "Autorización de Consulta de BDC"),
    ("ID", "Identificación"), ("DOM", "Comp. Domicilio"), ("CAR", "Caratula de Contrato"),
    ("HC", "H. de Características"), ("FAC", "Factura"), ("PAG", "Pagaré"),
    ("DOMI", "Domiciliación"), ("CLA", "Clausulado"), ("DISP", "Disposiciones Legales"),
    ("AMORT", "Tabla de Amortización"), ("SEG", "Seguro de Vida Cardif"),
    ("MSCQ", "Formato MSCQ"), ("POL", "Pólizas de Seguro"), ("CHK", "Checklist"),
]
NOTA = ("NOTA: Este acuse deberá integrarse en la valija para el envío de documentos a "
        "resguardo a GD. Para entrega en ventanilla, deberán entregar 2 tantos: uno se "
        "queda en GD para cotejo y el otro se sella de recibido.")
CODIGOS = [c for c, _ in DOC_COLUMNS]
_COLUMNA_DE = {c: i for i, c in enumerate(CODIGOS)}

# --- Geometría: carta vertical ------------------------------------------
PAGE_W, PAGE_H = letter
MARGIN = 0.28 * inch
CONTENT_WIDTH = PAGE_W - 2 * MARGIN
# Los documentos ocupan lo mínimo para una "X"; lo que sobra es para Nombre y
# Comentarios, que llevan texto largo y se acomodan en varias líneas.
_REL_WIDTHS = [10.0, 12.5, 37.2] + [3.9] * len(DOC_COLUMNS) + [37.2]
COL_WIDTHS = [w * CONTENT_WIDTH / sum(_REL_WIDTHS) for w in _REL_WIDTHS]
COL_X = [MARGIN + sum(COL_WIDTHS[:i]) for i in range(len(COL_WIDTHS) + 1)]
COL_NOMBRE, COL_COMENT = COL_WIDTHS[2], COL_WIDTHS[-1]

DATA_ROW_H = 14.5
HEADER_LABEL_SIZE = 6.3
MAX_LINEAS_CELDA = 2
CELL_PAD_X, CELL_PAD_Y = 3, 5
ALTO_DATOS = 88          # título y datos del envío, arriba de la tabla
ALTO_ENCABEZADO = max(stringWidth(t, FONT_BOLD, HEADER_LABEL_SIZE) for _, t in DOC_COLUMNS) + 8
ALTO_CIERRE = 163        # totales + leyenda + nota + comentarios + firma


@dataclass(frozen=True)
class DatosAcuse:
    """Lo que va en el encabezado y la firma de UN acuse."""
    ejecutivo: str
    nombre_pdv: str
    numero_pdv: str
    receptor: str
    fecha: object              # datetime.date
    guia: str = ""
    logo: bytes | None = None
    filas_extra: int = 8


# =======================================================================
# TEXTO QUE SE ACOMODA A SU CELDA (nunca se recorta)
# =======================================================================
def _lineas(texto, fuente, tam, ancho):
    lineas, actual = [], ""
    for palabra in str(texto or "").split():
        prueba = f"{actual} {palabra}".strip()
        if stringWidth(prueba, fuente, tam) <= ancho:
            actual = prueba
            continue
        if actual:
            lineas.append(actual)
        while stringWidth(palabra, fuente, tam) > ancho:
            corte = len(palabra)
            while corte > 1 and stringWidth(palabra[:corte], fuente, tam) > ancho:
                corte -= 1
            lineas.append(palabra[:corte])
            palabra = palabra[corte:]
        actual = palabra
    return lineas + [actual] if actual else lineas


def _ajustar(texto, fuente, tam_max, tam_min, ancho):
    """(líneas, tamaño): la letra más grande con la que cabe en
    MAX_LINEAS_CELDA; si ni la mínima alcanza, la fila crece."""
    tam = tam_max
    while tam >= tam_min:
        lineas = _lineas(texto, fuente, tam, ancho)
        if len(lineas) <= MAX_LINEAS_CELDA:
            return lineas, tam
        tam = round(tam - 0.2, 2)
    return _lineas(texto, fuente, tam_min, ancho), tam_min


def _encoger(texto, fuente, tam, ancho, minimo=5.5):
    """Tamaño con el que un dato de una sola línea cabe en su caja."""
    while tam > minimo and stringWidth(texto, fuente, tam) > ancho:
        tam -= 0.2
    return tam


# =======================================================================
# PIEZAS
# =======================================================================
def _caja(c, x, y, w, h, relleno):
    c.setStrokeColor(BORDE_GRIS)
    c.setLineWidth(0.4)
    c.setFillColor(relleno)
    c.rect(x, y, w, h, stroke=1, fill=1)


def _caja_texto(c, x, y, w, h, texto, relleno, color, tam, centrado=True):
    _caja(c, x, y, w, h, relleno)
    texto = str(texto or "")
    tam = _encoger(texto, FONT_BOLD, tam, w - 6)
    c.setFillColor(color)
    c.setFont(FONT_BOLD, tam)
    if centrado:
        c.drawCentredString(x + w / 2, y + h / 2 - tam * 0.36, texto)
    else:
        c.drawString(x + 3, y + h / 2 - tam * 0.36, texto)


def _titulo_y_datos(c, d):
    arriba = PAGE_H - MARGIN
    ancho_logo = 0
    if d.logo:
        try:
            c.drawImage(ImageReader(io.BytesIO(d.logo)), MARGIN, arriba - 40, width=105, height=40,
                        preserveAspectRatio=True, mask="auto")
            ancho_logo = 115
        except Exception:
            print("Aviso: no se pudo leer el logo; el acuse sale sin logo.")
    x, w = MARGIN + ancho_logo, CONTENT_WIDTH - ancho_logo
    c.setFillColor(MG_ROJO_OSCURO)
    c.rect(x, arriba - 34, w, 34, stroke=0, fill=1)
    c.setFillColor(BLANCO)
    c.setFont(FONT_BOLD, 15)
    c.drawCentredString(x + w / 2, arriba - 22, "ACUSE DE ENTREGA DE DOCUMENTACIÓN A RESGUARDO")

    alto, hueco = 17, 3
    y = arriba - 44 - alto
    campos = [("Ejecutivo", d.ejecutivo, 200, False), ("Número de Guía", d.guia, 120, False),
              ("Fecha de Entrega", d.fecha.strftime("%d/%m/%Y"), 90, True)]
    anchos = [stringWidth(e, FONT_BOLD, 8.5) + 10 for e, *_ in campos]
    libre = CONTENT_WIDTH - 2 * hueco - sum(anchos)
    x = MARGIN
    for (etiqueta, valor, peso, centrado), w_eti in zip(campos, anchos):
        w_val = libre * peso / 410
        _caja_texto(c, x, y, w_eti, alto, etiqueta, MG_ROJO, BLANCO, 8.5)
        _caja_texto(c, x + w_eti, y, w_val, alto, valor, AMARILLO_INPUT, NEGRO, 9, centrado)
        x += w_eti + w_val + hueco
    y -= alto + 2
    w_eti = stringWidth("Nombre de PDV", FONT_BOLD, 8.5) + 10
    _caja_texto(c, MARGIN, y, w_eti, alto, "Nombre de PDV", MG_ROJO, BLANCO, 8.5)
    _caja_texto(c, MARGIN + w_eti, y, CONTENT_WIDTH - w_eti, alto, d.nombre_pdv,
                AMARILLO_INPUT, NEGRO, 9, False)
    return y - 8


def _encabezado_tabla(c, arriba):
    alto = ALTO_ENCABEZADO
    y = arriba - alto
    titulos = {0: "# PDV", 1: "Folio", 2: "Nombre del Cliente", len(COL_WIDTHS) - 1: "Comentarios"}
    for i, w in enumerate(COL_WIDTHS):
        if i in titulos:
            _caja_texto(c, COL_X[i], y, w, alto, titulos[i], MG_ROJO, BLANCO, 8.5)
            continue
        _caja(c, COL_X[i], y, w, alto, MG_ROJO)
        c.saveState()
        c.setFillColor(BLANCO)
        c.setFont(FONT_BOLD, HEADER_LABEL_SIZE)
        c.translate(COL_X[i] + w / 2 + HEADER_LABEL_SIZE / 2.6, y + 4)
        c.rotate(90)
        c.drawString(0, 0, DOC_COLUMNS[i - 3][1])
        c.restoreState()
    return y


def medir(exp):
    """(alto de la fila, texto del nombre, texto del comentario) ya ajustados."""
    if exp is None:
        return DATA_ROW_H, None, None
    nombre = _ajustar(exp["nombre"], FONT_BOLD, 8.3, 6.6, COL_NOMBRE - 2 * CELL_PAD_X)
    coment = _ajustar(exp["comentario"], FONT, 7.6, 6.2, COL_COMENT - 2 * CELL_PAD_X)
    alto = max(len(lin) * (tam + 1.6) for lin, tam in (nombre, coment)) + CELL_PAD_Y
    return max(DATA_ROW_H, alto), nombre, coment


def _bloque(c, x, y, alto, bloque, fuente):
    """Líneas centradas en vertical dentro de la celda."""
    lineas, tam = bloque
    salto = tam + 1.6
    c.setFont(fuente, tam)
    primera = y + alto / 2 + (len(lineas) - 1) * salto / 2 - tam * 0.36
    for i, linea in enumerate(lineas):
        c.drawString(x + CELL_PAD_X, primera - i * salto, linea)


def _fila(c, arriba, numero_pdv, exp, sombreada, medidas):
    alto, nombre, coment = medidas
    y = arriba - alto
    for i, w in enumerate(COL_WIDTHS):
        _caja(c, COL_X[i], y, w, alto, MG_GRIS_CLARO if sombreada else BLANCO)
    if exp is None:
        return y

    def centrar(i, texto):
        texto = str(texto or "")
        tam = _encoger(texto, FONT_BOLD, 8.3, COL_WIDTHS[i] - 2)
        c.setFont(FONT_BOLD, tam)
        c.drawCentredString(COL_X[i] + COL_WIDTHS[i] / 2, y + alto / 2 - tam * 0.36, texto)

    c.setFillColor(NEGRO)
    centrar(0, numero_pdv)
    centrar(1, exp["folio"])
    for codigos, marca in ((exp["original"], "X"), (exp["copia"], "C")):
        for codigo in codigos:
            if codigo in _COLUMNA_DE:
                centrar(3 + _COLUMNA_DE[codigo], marca)
    _bloque(c, COL_X[2], y, alto, nombre, FONT_BOLD)
    _bloque(c, COL_X[-2], y, alto, coment, FONT)
    return y


def _cierre(c, y, expedientes, receptor):
    w_eti, w_val, alto = sum(COL_WIDTHS[:3]), COL_WIDTHS[3] * 2, 16
    totales = [("Total de expedientes completos", _falt.COMPLETO), ("Total de burós de crédito", _falt.BURO)]
    x = MARGIN
    for etiqueta, tipo in totales:
        _caja_texto(c, x, y - alto, w_eti, alto, etiqueta, MG_ROJO, BLANCO, 9)
        _caja_texto(c, x + w_eti, y - alto, w_val, alto,
                    sum(e["tipo"] == tipo for e in expedientes), BLANCO, NEGRO, 9)
        x += w_eti + w_val + 12
    y -= alto + 12

    c.setFillColor(MG_GRIS_OSCURO)
    c.setFont(FONT_IT, 8.5)
    c.drawString(MARGIN, y, "X = Entregado en Original")
    c.drawString(MARGIN + 160, y, "C = Entregado en Copia")
    c.drawString(MARGIN + 300, y, "(vacío) = No aplica o no entregado")
    y -= 16

    c.setFont(FONT_IT, 7.8)
    for linea in _lineas(NOTA, FONT_IT, 7.8, CONTENT_WIDTH):
        c.drawString(MARGIN, y, linea)
        y -= 9.5
    y -= 8

    _caja(c, MARGIN, y - 32, 140, 32, MG_ROJO)
    c.setFillColor(BLANCO)
    c.setFont(FONT_BOLD, 7.5)
    c.drawCentredString(MARGIN + 70, y - 11, "Comentarios de los documentos")
    c.drawCentredString(MARGIN + 70, y - 22, "a entregar.")
    _caja(c, MARGIN + 140, y - 32, CONTENT_WIDTH - 140, 32, AMARILLO_INPUT)
    y -= 52

    centro = MARGIN + CONTENT_WIDTH / 2
    c.setStrokeColor(NEGRO)
    c.setLineWidth(0.6)
    c.line(centro - 130, y - 18, centro + 130, y - 18)
    c.setFillColor(NEGRO)
    c.setFont(FONT_IT, 9.5)
    c.drawCentredString(centro, y - 15, receptor)
    c.setFillColor(MG_GRIS_OSCURO)
    c.setFont(FONT, 8.5)
    c.drawCentredString(centro, y - 30, "Nombre y firma de quien recibe")


# =======================================================================
# DOCUMENTO
# =======================================================================
def hojas(alturas):
    """Cuántas hojas ocupa la tabla con su cierre, sin dibujar nada."""
    cuantas, y = 1, PAGE_H - MARGIN - ALTO_DATOS - ALTO_ENCABEZADO
    for alto in alturas:
        if y - alto < MARGIN:
            cuantas, y = cuantas + 1, PAGE_H - MARGIN - ALTO_ENCABEZADO
        y -= alto
    return cuantas + (y - ALTO_CIERRE < MARGIN)


def filas_en_blanco(expedientes, pedidas):
    """Las filas en blanco pedidas, o menos si así se ahorra una hoja: son un
    extra y no deben mandar la firma sola a otra página."""
    alturas = [medir(e)[0] for e in expedientes]
    opciones = range(pedidas, -1, -1)
    return min(opciones, key=lambda n: (hojas(alturas + [DATA_ROW_H] * n), -n))


def ruta_salida(datos, carpeta_salida, extension):
    os.makedirs(carpeta_salida, exist_ok=True)
    pdv = _nombres.seguro(datos.nombre_pdv).replace(" ", "")
    return os.path.join(carpeta_salida, f"ACUSE_{pdv}_{datos.fecha:%Y-%m-%d}.{extension}")


def construir(datos, expedientes, carpeta_salida="salida"):
    """Genera el PDF y devuelve su ruta. Cada expediente es un dict con folio,
    nombre, tipo, original, copia y comentario."""
    ruta = ruta_salida(datos, carpeta_salida, "pdf")

    c = canvas.Canvas(ruta, pagesize=letter)
    c.setTitle(f"Acuse de entrega - {datos.nombre_pdv}")
    y = _encabezado_tabla(c, _titulo_y_datos(c, datos))

    filas = list(expedientes) + [None] * filas_en_blanco(expedientes, datos.filas_extra)
    for i, exp in enumerate(filas):
        medidas = medir(exp)
        if y - medidas[0] < MARGIN:
            c.showPage()
            y = _encabezado_tabla(c, PAGE_H - MARGIN)
        y = _fila(c, y, datos.numero_pdv, exp, i % 2 == 1, medidas)

    if y - ALTO_CIERRE < MARGIN:
        c.showPage()
        y = PAGE_H - MARGIN
    _cierre(c, y - 10, expedientes, datos.receptor)
    c.save()
    return ruta
