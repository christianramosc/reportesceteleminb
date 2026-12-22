"""El mismo acuse de acuse_faltantes.py, en Excel editable y listo para imprimir.

Toma del PDF los anchos, los altos y los colores, así que los dos se ven igual.
La hoja queda en carta vertical con los mismos márgenes, el área de impresión
delimitada y el encabezado de la tabla repetido en cada página.
"""

import io
import zipfile

from openpyxl import Workbook
from openpyxl.drawing.image import Image
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.pagebreak import Break

from . import acuse_faltantes as _pdf
from . import faltantes as _falt

ROJO, ROJO_OSCURO, GRIS, GRIS_TEXTO = "E4002B", "7A0019", "EAEAEA", "2B2B2B"
AMARILLO, BLANCO, NEGRO = "FFF7CC", "FFFFFF", "000000"
_LINEA = Side(style="thin", color="B0B0B0")
_BORDE = Border(left=_LINEA, right=_LINEA, top=_LINEA, bottom=_LINEA)

N_COLS = len(_pdf.COL_WIDTHS)
DOC_1, DOC_N = 4, 3 + len(_pdf.DOC_COLUMNS)     # columnas de los documentos
FILA_ENCABEZADO = 6
# Con más de una hoja no se puede usar "ajustar a la página" (Excel ignora los
# saltos manuales), así que se imprime reducido. El ancho de las columnas varía
# ~5 % entre programas: con 90 la columna de comentarios nunca pasa a otra hoja.
ESCALA_VARIAS_HOJAS = 90


def _numero(texto):
    """Folio o PDV como número (sin el triángulo verde de "número guardado como
    texto"), salvo que tenga ceros a la izquierda o letras."""
    texto = str(texto or "")
    return int(texto) if texto.isdigit() and str(int(texto)) == texto and len(texto) <= 15 else texto


class _Hoja:
    def __init__(self, ws):
        self.ws = ws

    def poner(self, fila, col, valor="", hasta=None, fondo=None, color=NEGRO, tam=9, negrita=True,
              cursiva=False, alinear="center", vertical="center", borde=True, giro=0, ajustar=False,
              formula=False, encoger=False):
        """Escribe una celda (o un rango combinado de la misma fila)."""
        hasta = hasta or col
        for c in range(col, hasta + 1):
            celda = self.ws.cell(fila, c)
            if fondo:
                celda.fill = PatternFill("solid", start_color=fondo)
            if borde:
                celda.border = _BORDE
        celda = self.ws.cell(fila, col)
        celda.value = valor
        if isinstance(valor, str) and not formula and valor.startswith("="):
            celda.data_type = "s"       # un nombre capturado nunca es fórmula
        celda.font = Font(name="Arial", size=tam, bold=negrita, italic=cursiva, color=color)
        celda.alignment = Alignment(horizontal=alinear, vertical=vertical, textRotation=giro,
                                    wrap_text=ajustar, shrink_to_fit=encoger)
        if hasta > col:
            self.ws.merge_cells(start_row=fila, end_row=fila, start_column=col, end_column=hasta)

    def alto(self, fila, puntos):
        self.ws.row_dimensions[fila].height = round(puntos, 1)


def _titulo_y_datos(h, d):
    primera = 1
    if d.logo:
        try:
            logo = Image(io.BytesIO(d.logo))
            factor = min(104 / logo.width, 44 / logo.height)       # pixeles que ocupan A1:B1
            logo.width, logo.height = logo.width * factor, logo.height * factor
            h.ws.add_image(logo, "A1")
            primera = 3
        except Exception:
            print("Aviso: no se pudo leer el logo; el Excel sale sin logo.")
    h.poner(1, primera, "ACUSE DE ENTREGA DE DOCUMENTACIÓN A RESGUARDO", N_COLS, ROJO_OSCURO, BLANCO, 15,
            borde=False)
    etiqueta = {"fondo": ROJO, "color": BLANCO, "tam": 8, "encoger": True}
    valor = {"fondo": AMARILLO, "encoger": True}
    h.poner(3, 1, "Ejecutivo", 2, **etiqueta)
    h.poner(3, 3, d.ejecutivo, alinear="left", **valor)
    h.poner(3, 4, "Número de Guía", 8, **etiqueta)
    h.poner(3, 9, d.guia, 14, **valor)
    h.ws.cell(3, 9).number_format = "@"
    h.poner(3, 15, "Fecha de Entrega", DOC_N, **etiqueta)
    h.poner(3, N_COLS, d.fecha, **valor)
    h.ws.cell(3, N_COLS).number_format = "dd/mm/yyyy"
    h.poner(4, 1, "Nombre de PDV", 2, **etiqueta)
    h.poner(4, 3, d.nombre_pdv, N_COLS, alinear="left", **valor)
    for fila, puntos in ((1, 34), (2, 10), (3, 18), (4, 18), (5, 8)):
        h.alto(fila, puntos)


def _encabezado(h):
    titulos = {1: "# PDV", 2: "Folio", 3: "Nombre del Cliente", N_COLS: "Comentarios"}
    for col in range(1, N_COLS + 1):
        if col in titulos:
            h.poner(FILA_ENCABEZADO, col, titulos[col], fondo=ROJO, color=BLANCO, tam=8.5)
        else:
            h.poner(FILA_ENCABEZADO, col, _pdf.DOC_COLUMNS[col - DOC_1][1], fondo=ROJO, color=BLANCO,
                    tam=6.5, giro=90, vertical="bottom")
    h.alto(FILA_ENCABEZADO, _pdf.ALTO_ENCABEZADO + 4)


def _fila(h, fila, numero_pdv, exp, sombreada, medidas):
    alto, nombre, coment = medidas
    h.alto(fila, alto + (1.5 if alto > _pdf.DATA_ROW_H else 0))
    marcas = {}
    if exp:
        marcas = {**dict.fromkeys(exp["original"], "X"), **dict.fromkeys(exp["copia"], "C")}
    comun = {"fondo": GRIS if sombreada else BLANCO}
    h.poner(fila, 1, _numero(numero_pdv) if exp else None, tam=8, encoger=True, **comun)
    h.poner(fila, 2, _numero(exp["folio"]) if exp else None, tam=8, encoger=True, **comun)
    h.poner(fila, 3, exp["nombre"] if exp else None, tam=round(nombre[1] * 2) / 2 if exp else 8,
            alinear="left", ajustar=True, **comun)
    for i, codigo in enumerate(_pdf.CODIGOS):
        h.poner(fila, DOC_1 + i, marcas.get(codigo), tam=8, **comun)
    h.poner(fila, N_COLS, exp["comentario"] if exp else None, tam=round(coment[1] * 2) / 2 if exp else 7.5,
            negrita=False, alinear="left", ajustar=True, **comun)


def _cierre(h, fila, ultima_tabla, expedientes, receptor):
    """Totales, leyenda, nota, comentarios y firma. Devuelve la última fila y
    los valores de las fórmulas, para guardarlos ya calculados."""
    h.alto(fila, 10)
    fila += 1
    rango = f"${get_column_letter(N_COLS)}${FILA_ENCABEZADO + 1}:${get_column_letter(N_COLS)}${ultima_tabla}"
    valores = []
    for col, texto, hasta, tipo, clave in ((1, "Total de expedientes completos", 3, _falt.COMPLETO, "*COMPLETO*"),
                                           (7, "Total de burós de crédito", 17, _falt.BURO, "*BURO*")):
        total = sum(e["tipo"] == tipo for e in expedientes)
        # Cuenta por comentario, para que se actualice al agregar expedientes. Si
        # se escribieron comentarios propios y ya no coincide, va el número.
        por_comentario = sum(clave.strip("*") in e["comentario"].upper() for e in expedientes)
        es_formula = por_comentario == total
        h.poner(fila, col, texto, hasta, ROJO, BLANCO)
        h.poner(fila, hasta + 1, f'=COUNTIF({rango},"{clave}")' if es_formula else total, hasta + 2, BLANCO,
                formula=True)
        if es_formula:
            valores.append(total)
    h.alto(fila, 17)

    fila += 1
    libre = {"color": GRIS_TEXTO, "negrita": False, "cursiva": True, "alinear": "left", "borde": False}
    h.poner(fila, 1, "X = Entregado en Original", 3, tam=8.5, **libre)
    h.poner(fila, 4, "C = Entregado en Copia", 12, tam=8.5, **libre)
    h.poner(fila, 13, "(vacío) = No aplica o no entregado", N_COLS, tam=8.5, **libre)
    h.alto(fila, 17)
    fila += 1
    h.poner(fila, 1, _pdf.NOTA, N_COLS, tam=8, ajustar=True, **libre)
    h.alto(fila, 25)
    h.alto(fila + 1, 6)
    fila += 2
    h.poner(fila, 1, "Comentarios de los documentos a entregar.", 3, ROJO, BLANCO, 8, ajustar=True)
    h.poner(fila, 4, None, N_COLS, AMARILLO, negrita=False, alinear="left", ajustar=True)
    h.alto(fila, 32)
    h.alto(fila + 1, 22)

    fila += 2
    h.poner(fila, 3, receptor, DOC_N, negrita=False, cursiva=True, tam=9.5, borde=False)
    for col in range(3, DOC_N + 1):
        h.ws.cell(fila, col).border = Border(bottom=Side(style="thin", color=NEGRO))
    h.alto(fila, 15)
    fila += 1
    h.poner(fila, 3, "Nombre y firma de quien recibe", DOC_N, negrita=False, tam=8.5, color=GRIS_TEXTO,
            borde=False)
    h.alto(fila, 14)
    return fila, valores


def _impresion(ws, ultima, primera_cierre):
    """Carta vertical, mismos márgenes del PDF y área de impresión exacta."""
    ws.print_area = f"A1:{get_column_letter(N_COLS)}{ultima}"
    ws.page_setup.paperSize = ws.PAPERSIZE_LETTER
    ws.page_setup.orientation = "portrait"
    ws.print_options.horizontalCentered = True
    m = ws.page_margins
    m.left = m.right = m.top = m.bottom = _pdf.MARGIN / 72
    m.header = m.footer = 0.1

    def alto(f):
        return ws.row_dimensions[f].height

    util = _pdf.PAGE_H - 2 * _pdf.MARGIN
    # Hasta 5 % de más se resuelve reduciendo un poco; no vale otra hoja.
    if sum(alto(f) for f in range(1, ultima + 1)) <= util * 1.05:
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.page_setup.fitToWidth = ws.page_setup.fitToHeight = 1
        return
    ws.print_title_rows = f"{FILA_ENCABEZADO}:{FILA_ENCABEZADO}"
    ws.page_setup.scale = ESCALA_VARIAS_HOJAS
    ws.oddFooter.right.text, ws.oddFooter.right.size = "Página &P de &N", 7
    util = util * 100 / ESCALA_VARIAS_HOJAS - 14
    usado = 0
    for f in range(1, ultima + 1):
        # El cierre va completo en una hoja: la firma no se separa de los totales.
        bloque = sum(alto(x) for x in range(f, ultima + 1)) if f == primera_cierre else alto(f)
        if usado + bloque > util:
            ws.row_breaks.append(Break(id=f - 1))
            usado = alto(FILA_ENCABEZADO)
        usado += alto(f)


def _guardar(wb, ruta, valores):
    """openpyxl guarda las fórmulas sin su resultado y en la vista previa (o en
    "Vista protegida") los totales se verían vacíos: se escriben aquí."""
    memoria = io.BytesIO()
    wb.save(memoria)
    with zipfile.ZipFile(memoria) as entrada, zipfile.ZipFile(ruta, "w", zipfile.ZIP_DEFLATED) as salida:
        for parte in entrada.infolist():
            contenido = entrada.read(parte)
            if parte.filename == "xl/worksheets/sheet1.xml":
                texto = contenido.decode("utf-8").replace("<v></v>", "<v />").replace("<v/>", "<v />")
                for v in valores:
                    texto = texto.replace("</f><v />", f"</f><v>{v}</v>", 1)
                contenido = texto.encode("utf-8")
            salida.writestr(parte.filename, contenido)


def construir(datos, expedientes, carpeta_salida="salida"):
    """Genera el .xlsx con los mismos datos que recibe el PDF y devuelve su ruta."""
    ruta = _pdf.ruta_salida(datos, carpeta_salida, "xlsx")
    wb = Workbook()
    wb.properties.title = f"Acuse de entrega - {datos.nombre_pdv}"
    wb.properties.creator = datos.receptor
    wb.calculation.fullCalcOnLoad = True
    ws = wb.active
    ws.title = "Acuse"
    ws.sheet_view.showGridLines = False
    for i, puntos in enumerate(_pdf.COL_WIDTHS, 1):
        # Excel mide en caracteres: 7 pixeles cada uno más 5 de margen.
        ws.column_dimensions[get_column_letter(i)].width = round((puntos * 96 / 72) / 7, 2)

    h = _Hoja(ws)
    _titulo_y_datos(h, datos)
    _encabezado(h)
    filas = list(expedientes) + [None] * _pdf.filas_en_blanco(expedientes, datos.filas_extra)
    fila = FILA_ENCABEZADO
    for i, exp in enumerate(filas):
        fila += 1
        _fila(h, fila, datos.numero_pdv, exp, i % 2 == 1, _pdf.medir(exp))
    ultima_tabla = fila
    ultima, valores = _cierre(h, fila + 1, ultima_tabla, expedientes, datos.receptor)

    # Lista X / C en las casillas de documentos.
    marcas = f"{get_column_letter(DOC_1)}{FILA_ENCABEZADO + 1}:{get_column_letter(DOC_N)}{ultima_tabla}"
    lista = DataValidation(type="list", formula1='"X,C"', allow_blank=True, showErrorMessage=True,
                           errorTitle="Acuse", error="Usa X (original), C (copia) o deja vacío.")
    ws.add_data_validation(lista)
    lista.add(marcas)

    ws.freeze_panes = f"A{FILA_ENCABEZADO + 1}"
    _impresion(ws, ultima, ultima_tabla + 1)
    _guardar(wb, ruta, valores)
    return ruta
