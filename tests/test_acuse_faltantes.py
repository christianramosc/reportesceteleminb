"""Acuse de reporte faltantes: lectura de las distintas versiones del reporte,
qué se propone enviar y el PDF. Todos los nombres y folios son inventados."""

import datetime
import io
import zipfile

import pandas as pd
import pdfplumber
import pytest
from openpyxl import load_workbook
from streamlit.testing.v1 import AppTest

from herramientas import REGISTRO
from herramientas import acuse_excel
from herramientas import acuse_faltantes as acuse
from herramientas import faltantes as falt
from test_app import APP, _elegir, _subir

ACUSE_PDV = "MG PRUEBA"
HOY = datetime.date(2026, 12, 22)
PDV = 1000001
CONTRATO = ["Solicitud", "Clausulado", "Caratula", "Pagare", "Factura", "Domiciliacion"]


def _fila(folio, nombre, agencia=ACUSE_PDV, pdv=PDV, **extra):
    return {"Folio": folio, "Nombre_Cliente": nombre, "RFC": "XAXX010101000", "PDV": pdv,
            "Agencia": agencia, "Tipo_Persona": "PF", "Mes_Año": "dic._26",
            "Fecha_Cotizacion": datetime.datetime(2026, 12, 2), "ESTATUS": "FALTANTE",
            "Solicitud": None, "BC": None, "ID": None, "Comentarios": None, **extra}


def _financiado(folio, nombre, **extra):
    docs = dict.fromkeys(CONTRATO)
    return _fila(folio, nombre, **{"Fecha_Pago": datetime.datetime(2026, 12, 10), **docs, **extra})


FINANCIADOS = [
    _financiado(101, "UNO PRUEBA*ANA"),                                            # nada recibido
    _financiado(102, "DOS PRUEBA*LUIS", BC=1, ID=1, Comentarios="DHL 123"),        # buró ya recibido
    _financiado(103, "TRES PRUEBA*EVA", BC=1, ID=1, **{**dict.fromkeys(CONTRATO, 1), "Factura": 0}),
    _financiado(900, "AJENO*PDV", agencia="MG OTRA", pdv=2),
]
NO_FINANCIADOS = [
    _fila(201, "CUATRO PRUEBA*JOSE"),
    _fila(202, "CINCO PRUEBA*SARA", ID=1, Comentarios="ENVIAR CONSULTA DE BDC"),
    _fila(203, "VIEJO SIN*FECHA", Fecha_Cotizacion=datetime.datetime(1900, 1, 1)),
    _fila(204, "YA ENTREGADO*TODO", ESTATUS="COMPLETO"),
    _fila(101, "UNO PRUEBA*ANA"),                                                  # también en financiados
]


def _libro(hojas, encabezado_en=0):
    memoria = io.BytesIO()
    with pd.ExcelWriter(memoria) as libro:
        for nombre, df in hojas.items():
            df.to_excel(libro, sheet_name=nombre, index=False, startrow=encabezado_en)
    return memoria.getvalue()


def _zip(contenido, ruta="Reporte Faltantes 18122026.xlsx", **otros):
    memoria = io.BytesIO()
    with zipfile.ZipFile(memoria, "w") as z:
        z.writestr(ruta, contenido)
        for nombre, datos in otros.items():
            z.writestr(nombre, datos)
    return memoria.getvalue()


def _tablas():
    return pd.DataFrame(FINANCIADOS), pd.DataFrame(NO_FINANCIADOS)


def _version(cual):
    """Las variantes vistas en los reportes reales y otras que podrían llegar."""
    fin, no = _tablas()
    if cual == "normal":
        return _zip(_libro({"Financiados ": fin, "No-Financiados ": no}))
    if cual == "carpeta_y_ejecutivo":
        for t in (fin, no):
            t.insert(5, "Gerente", "G")
            t.insert(6, "Ejecutivo", "E")
        return _zip(_libro({"reporte_Financiados": fin, "reporte_No-Financiados": no}),
                    "18122026/Reporte Faltantes 18122026.xlsx")
    if cual == "columnas_al_reves":
        return _zip(_libro({"NO FINANCIADOS": no[no.columns[::-1]], "FINANCIADOS": fin[fin.columns[::-1]]}))
    if cual == "nombres_distintos":
        otros = {"Folio": "No. Folio", "Nombre_Cliente": "NOMBRE DEL CLIENTE", "BC": "Buró de Crédito",
                 "ID": "Identificación", "Caratula": "Carátula", "Pagare": "PAGARÉ",
                 "Domiciliacion": "Domiciliación", "Fecha_Pago": "Fecha de Pago",
                 "Fecha_Cotizacion": "Fecha Cotización", "ESTATUS": "Status", "Comentarios": "Observaciones"}
        return _zip(_libro({"Hoja1": fin.rename(columns=otros), "Hoja2": no.rename(columns=otros)}))
    if cual == "titulo_arriba":
        return _zip(_libro({"Portada": pd.DataFrame({"Notas": ["x"]}), "Financiados": fin,
                            "No Financiados": no}, encabezado_en=3))
    raise AssertionError(cual)


def _resumen(renglones):
    return [(r["folio"], r["tipo"], r["original"], r["copia"], r["enviar"]) for r in renglones]


COMPLETO = list(falt.DOCS_EXPEDIENTE_COMPLETO)
ESPERADO = [
    ("201", falt.BURO, ["BDC"], ["ID"], True),
    ("202", falt.BURO, ["BDC"], [], True),        # la identificación ya la recibieron
    ("101", falt.BURO, ["BDC"], ["ID"], True),    # financiado sin buró: va en los dos
    ("203", falt.BURO, ["BDC"], ["ID"], False),   # 01/01/1900: visible, sin marcar
    ("101", falt.COMPLETO, COMPLETO, [], True),
    ("102", falt.COMPLETO, COMPLETO, [], True),
    ("103", falt.COMPLEMENTO, ["FAC"], [], True),
]


@pytest.mark.parametrize("cual", ["normal", "carpeta_y_ejecutivo", "columnas_al_reves",
                                  "nombres_distintos", "titulo_arriba"])
def test_todas_las_versiones_dan_la_misma_lista(cual):
    reporte = falt.leer("semana.zip", _version(cual))
    assert reporte.fecha == datetime.date(2026, 12, 18)
    assert not reporte.avisos
    assert _resumen(falt.expedientes_pendientes(reporte, ACUSE_PDV, str(PDV), HOY)) == ESPERADO


def _encabezado_recorrido(df, *sin_titulo):
    """Como llegó el reporte del 24/12/2026: sin algunos títulos, pero con sus
    datos, y los demás títulos recorridos a la izquierda."""
    titulos = [c for c in df.columns if c not in sin_titulo]
    return pd.DataFrame([titulos + [None] * len(sin_titulo), *df.astype(object).values.tolist()])


@pytest.mark.parametrize("hojas_mal", [("no",), ("fin",), ("fin", "no")])
def test_encabezados_recorridos_no_pierden_folios(hojas_mal):
    fin, no = _tablas()
    memoria = io.BytesIO()
    with pd.ExcelWriter(memoria) as libro:
        for clave, hoja, df in (("fin", "Financiados ", fin), ("no", "No-Financiados ", no)):
            if clave in hojas_mal:
                _encabezado_recorrido(df, "Tipo_Persona", "Mes_Año").to_excel(
                    libro, sheet_name=hoja, index=False, header=False)
            else:
                df.to_excel(libro, sheet_name=hoja, index=False)
    reporte = falt.leer("semana.zip", _zip(memoria.getvalue()))
    assert _resumen(falt.expedientes_pendientes(reporte, ACUSE_PDV, str(PDV), HOY)) == ESPERADO
    assert len(reporte.avisos) == len(hojas_mal) and "recorridos 2" in reporte.avisos[0]


def test_dice_cuantos_folios_quita_por_estatus():
    reporte = falt.leer("semana.zip", _version("normal"))
    assert falt.excluidos_por_estatus(reporte, ACUSE_PDV, str(PDV)) == {"COMPLETO": 1}


def test_excel_suelto_sin_zip():
    fin, no = _tablas()
    reporte = falt.leer("Reporte 18122026.xlsx", _libro({"Financiados": fin, "No-Financiados": no}))
    assert len(reporte.financiados) == 4 and len(reporte.no_financiados) == 5


def test_si_falta_una_columna_avisa_y_la_toma_como_pendiente():
    fin, no = _tablas()
    reporte = falt.leer("r.xlsx", _libro({"Financiados": fin.drop(columns="Factura"), "No Financiados": no}))
    assert len(reporte.avisos) == 1 and "Factura" in reporte.avisos[0]
    por_folio = {r["folio"]: r for r in falt.expedientes_pendientes(reporte, ACUSE_PDV, str(PDV), HOY)}
    assert por_folio["103"]["original"] == ["FAC"]


def test_zip_con_varios_excel_usa_el_mas_reciente():
    fin, no = _tablas()
    viejo = _libro({"Financiados": fin.head(1), "No Financiados": no.head(1)})
    nuevo = _libro({"Financiados": fin, "No Financiados": no})
    contenido = _zip(nuevo, "Reporte 18122026.xlsx",
                     **{"Reporte 30112026.xlsx": viejo, "~$Reporte 25122026.xlsx": b"", "leeme.txt": b""})
    assert falt.leer("s.zip", contenido).archivo == "Reporte 18122026.xlsx"


@pytest.mark.parametrize("nombre,contenido,mensaje", [
    ("a.zip", b"no es un zip", "No se pudo abrir el ZIP"),
    ("a.zip", _zip(b"hola", "nota.txt"), "no trae ningún archivo de Excel"),
    ("a.xlsx", b"no es excel", "No se pudo abrir"),
    ("a.xlsx", _libro({"Hoja": pd.DataFrame({"Otra": [1]})}), "No encontré las columnas"),
])
def test_archivos_que_no_sirven_lo_dicen_claro(nombre, contenido, mensaje):
    with pytest.raises(falt.ReporteInvalido, match=mensaje):
        falt.leer(nombre, contenido)


def test_comentarios_automaticos():
    def c(tipo, factura="", original=(), copia=()):
        return falt.comentario_automatico(
            {"tipo": tipo, "factura": factura, "original": original, "copia": copia})
    assert c(falt.BURO) == "BURO DE CREDITO"
    assert c(falt.COMPLETO, "467") == "EXPEDIENTE COMPLETO / FACTURA CFN000000467"
    assert c(falt.COMPLETO, "cfn000000467") == "EXPEDIENTE COMPLETO / FACTURA CFN000000467"
    assert c(falt.COMPLETO) == "EXPEDIENTE COMPLETO"
    assert c(falt.COMPLEMENTO, "467", ["FAC", "PAG"]) == "FALTANTE: FACTURA CFN000000467, PAGARÉ"


# --- PDF ------------------------------------------------------------------
def _pdf(tmp_path, n_buros, filas_extra=8):
    exp = [{"folio": f"{30000000 + i}", "nombre": "CLIENTE DE PRUEBA NÚMERO UNO", "tipo": falt.BURO,
            "original": ["BDC"], "copia": ["ID"], "comentario": "BURO DE CREDITO"} for i in range(n_buros)]
    exp.append({"folio": "40000000", "nombre": "ULTIMO CLIENTE", "tipo": falt.COMPLETO, "original": COMPLETO,
                "copia": [], "comentario": "EXPEDIENTE COMPLETO / FACTURA CFN000000467"})
    datos = acuse.DatosAcuse("EJECUTIVO DE PRUEBA", ACUSE_PDV, str(PDV), "QUIEN RECIBE", HOY, "999",
                             filas_extra=filas_extra)
    ruta = acuse.construir(datos, exp, str(tmp_path))
    with pdfplumber.open(ruta) as pdf:
        return ruta, [p.extract_text() for p in pdf.pages]


def test_pdf_trae_los_datos_y_los_totales(tmp_path):
    ruta, paginas = _pdf(tmp_path, 3)
    assert ruta.endswith("ACUSE_MGPRUEBA_2026-12-22.pdf")
    assert len(paginas) == 1
    for texto in ("EJECUTIVO DE PRUEBA", "999", "22/12/2026", "30000002", "CFN000000467", "QUIEN RECIBE",
                  "Total de expedientes completos 1", "Total de burós de crédito 3"):
        assert texto in paginas[0]


def test_las_filas_en_blanco_no_mandan_la_firma_a_otra_hoja(tmp_path):
    _, paginas = _pdf(tmp_path, 12)
    assert len(paginas) == 1 and "QUIEN RECIBE" in paginas[0]


def test_lista_larga_repite_el_encabezado_y_no_pierde_folios(tmp_path):
    _, paginas = _pdf(tmp_path, 60)
    assert len(paginas) > 1 and "# PDV" in paginas[1]
    todo = "\n".join(paginas)
    assert all(str(30000000 + i) in todo for i in range(60)) and "QUIEN RECIBE" in paginas[-1]


# --- Excel ----------------------------------------------------------------
def _excel(tmp_path, n_buros, comentario="BURO DE CREDITO", nombre="CLIENTE DE PRUEBA"):
    exp = [{"folio": f"{30000000 + i}", "nombre": nombre, "tipo": falt.BURO,
            "original": ["BDC"], "copia": ["ID"], "comentario": comentario} for i in range(n_buros)]
    exp.append({"folio": "40000000", "nombre": "ULTIMO", "tipo": falt.COMPLETO, "original": COMPLETO,
                "copia": [], "comentario": "EXPEDIENTE COMPLETO / FACTURA CFN000000467"})
    datos = acuse.DatosAcuse("EJECUTIVO", ACUSE_PDV, str(PDV), "QUIEN RECIBE", HOY, "0099")
    ruta = acuse_excel.construir(datos, exp, str(tmp_path))
    return load_workbook(ruta)["Acuse"], load_workbook(ruta, data_only=True)["Acuse"]


def _formulas(ws):
    return {c.coordinate: c.value for f in ws.iter_rows() for c in f if c.data_type == "f"}


def test_excel_listo_para_imprimir_en_una_hoja(tmp_path):
    ws, valores = _excel(tmp_path, 12)
    assert ws.page_setup.paperSize == "1" or ws.page_setup.paperSize == 1      # carta
    assert ws.page_setup.orientation == "portrait"
    assert ws.sheet_properties.pageSetUpPr.fitToPage and ws.page_setup.fitToHeight == 1
    assert ws.page_margins.left == ws.page_margins.top == pytest.approx(0.28)
    assert ws.print_area == f"'Acuse'!$A$1:$T${ws.max_row}"
    assert ws["B7"].value == 30000000 and ws["E7"].value == "X" and ws["F7"].value == "C"
    assert ws["I3"].value == "0099"                    # la guía conserva sus ceros
    # Totales con fórmula, y ya calculados para la vista previa.
    formulas = _formulas(ws)
    assert len(formulas) == 2 and all("COUNTIF" in f for f in formulas.values())
    assert sorted(valores[c].value for c in formulas) == [1, 12]


def test_excel_largo_repite_encabezado_y_no_parte_el_cierre(tmp_path):
    ws, _ = _excel(tmp_path, 70)
    assert ws.print_title_rows == "$6:$6" and not ws.sheet_properties.pageSetUpPr.fitToPage
    totales = next(c.row for c in ws["A"] if c.value == "Total de expedientes completos")
    saltos = [b.id for b in ws.row_breaks.brk]
    assert saltos and not any(b >= totales for b in saltos)


def test_excel_no_convierte_texto_en_formula_y_respeta_el_total(tmp_path):
    ws, valores = _excel(tmp_path, 3, comentario="OTRO TEXTO", nombre="=1+1")
    assert ws["C7"].value == "=1+1" and ws["C7"].data_type == "s"
    totales = next(c.row for c in ws["A"] if c.value == "Total de expedientes completos")
    assert ws.cell(totales, 18).value == 3             # sin fórmula: contaría 0


# --- En la app ------------------------------------------------------------
@pytest.fixture
def app():
    at = AppTest.from_file(APP, default_timeout=180)
    at.run()
    _elegir(at, "acuse_faltantes")
    return at


def _campo(app, etiqueta):
    return next(t for t in app.text_input if t.label == etiqueta)


def test_de_punta_a_punta_en_la_app(app):
    assert any(h.nombre_corto == "Acuse de reporte faltantes" for h in REGISTRO)
    _subir(app, "acuse_faltantes", ("semana.zip", _version("normal"), "application/zip"))
    assert not app.error, [e.value for e in app.error]
    # El PDV y quien firma vienen vacíos y son obligatorios.
    pdv = app.selectbox(key="captura_acuse_faltantes_pdv")
    assert pdv.value is None and app.button(key="generar_acuse_faltantes").disabled
    pdv.set_value((ACUSE_PDV, str(PDV))).run()
    assert not _campo(app, "Nombre en la firma *").value
    assert app.button(key="generar_acuse_faltantes").disabled
    _campo(app, "Nombre en la firma *").set_value("QUIEN RECIBE").run()
    assert not app.button(key="generar_acuse_faltantes").disabled
    assert any("Falta el número de factura" in w.value for w in app.warning)

    facturas = [t for t in app.text_input if "_factura_" in (t.key or "")]
    assert sorted(t.label.split(" · ")[0] for t in facturas) == ["101", "102", "103"]
    for t in facturas:
        t.set_value("467")
    _campo(app, "Número de guía").set_value("555").run()
    assert not any("factura" in w.value for w in app.warning)
    app.button(key="generar_acuse_faltantes").click().run()
    assert not app.exception and not app.error
    (nombre, pdf), (nombre_excel, _) = app.session_state["resultado_acuse_faltantes"]["archivos"]
    assert nombre_excel == nombre.replace(".pdf", ".xlsx")
    assert nombre.startswith("ACUSE_MGPRUEBA_")
    with pdfplumber.open(io.BytesIO(pdf)) as doc:
        texto = doc.pages[0].extract_text()
    assert "555" in texto and "UNO PRUEBA ANA" in texto
    assert "CFN000000467" in texto and "FALTANTE: FACTURA" in texto
    assert "VIEJO SIN FECHA" not in texto and "AJENO" not in texto

    # Editar después de generar quita la descarga anterior.
    _campo(app, "Número de guía").set_value("556").run()
    assert "resultado_acuse_faltantes" not in app.session_state


def test_archivo_equivocado_no_deja_generar(app):
    _subir(app, "acuse_faltantes", ("otro.xlsx", _libro({"Hoja": pd.DataFrame({"Otra": [1]})}),
                                    "application/octet-stream"))
    assert any("No encontré las columnas" in e.value for e in app.error)
    assert app.button(key="generar_acuse_faltantes").disabled


def test_acuse_de_otro_pdv_con_numero_y_ejecutivo_corregidos(app):
    _subir(app, "acuse_faltantes", ("semana.zip", _version("normal"), "application/zip"))
    app.selectbox(key="captura_acuse_faltantes_pdv").set_value((ACUSE_PDV, str(PDV))).run()
    _campo(app, "Nombre en la firma *").set_value("QUIEN RECIBE")
    _campo(app, "Número de guía").set_value("555").run()
    app.selectbox(key="captura_acuse_faltantes_pdv").set_value(("MG OTRA", "2")).run()
    # Número del reporte, y la guía del otro PDV no se arrastra.
    assert _campo(app, "Número de PDV").value == "2"
    assert not _campo(app, "Número de guía").value

    _campo(app, "Número de PDV").set_value("7654321")
    _campo(app, "Ejecutivo *").set_value("OTRO EJECUTIVO").run()
    app.button(key="generar_acuse_faltantes").click().run()
    assert not app.exception and not app.error
    (nombre, pdf), (nombre_excel, _) = app.session_state["resultado_acuse_faltantes"]["archivos"]
    assert nombre_excel == nombre.replace(".pdf", ".xlsx")
    assert nombre.startswith("ACUSE_MGOTRA_")
    with pdfplumber.open(io.BytesIO(pdf)) as doc:
        texto = doc.pages[0].extract_text()
    assert all(t in texto for t in ("MG OTRA", "7654321", "OTRO EJECUTIVO", "AJENO PDV"))
    assert "UNO PRUEBA" not in texto


def test_solo_se_ofrecen_los_pdv_de_mg(app):
    fin, no = _tablas()
    otras = pd.DataFrame([_fila(301, "X*Y", "KIA COLIMAN", 3), _fila(302, "X*Z", "MGX MOTORS", 4)])
    libro = _libro({"Financiados": fin, "No Financiados": pd.concat([no, otras])})
    _subir(app, "acuse_faltantes", ("r.xlsx", libro, "application/octet-stream"))
    assert app.selectbox(key="captura_acuse_faltantes_pdv").options == ["MG OTRA · 2", f"{ACUSE_PDV} · {PDV}"]


def test_reporte_sin_pdv_de_mg(app):
    fin, no = (t.assign(Agencia="KIA COLIMAN") for t in _tablas())
    _subir(app, "acuse_faltantes", ("r.xlsx", _libro({"Financiados": fin, "No Financiados": no}),
                                    "application/octet-stream"))
    assert any("ningún PDV de MG" in w.value for w in app.warning)
    assert app.button(key="generar_acuse_faltantes").disabled
