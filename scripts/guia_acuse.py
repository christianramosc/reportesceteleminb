"""
Genera la GUÍA DE USO del Acuse de reporte faltantes: un PDF de cuatro láminas
y una imagen de cada una, que la app muestra en el desplegable "¿Cómo se usa?".

Los textos se escriben en guias/guia_acuse.html. Después de cambiarlos, desde
la raíz del repo:

    python -m scripts.guia_acuse                # PDF e imágenes
    python -m scripts.guia_acuse --capturas     # además vuelve a tomar las pantallas

Las pantallas (guias/acuse_pantalla_*.png) salen de la app real con un reporte
INVENTADO que se arma aquí: nunca se usan datos de clientes, el repo es
público. Conviene volver a tomarlas si cambia la página del acuse.

Como scripts/guia_zip.py, se corre a mano y necesita Playwright con Chromium.
Si Chromium está en otra ruta, se indica en la variable CHROMIUM.
"""

import datetime
import io
import os
import subprocess
import sys
import time
import urllib.request

import pandas as pd
import pdfplumber

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CARPETA = os.path.join(RAIZ, "guias")
HTML = os.path.join(CARPETA, "guia_acuse.html")
PDF = os.path.join(CARPETA, "Guia_Acuse_de_reporte_faltantes.pdf")
PUERTO = 8597
PDV = "MG EJEMPLO"


def ruta_lamina(numero):
    return os.path.join(CARPETA, f"guia_acuse_{numero}.png")


def _navegador(p):
    return p.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None)


def generar():
    """El HTML dibujado en Chromium: PDF carta horizontal y una imagen por
    lámina al doble de resolución."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        navegador = _navegador(p)
        pagina = navegador.new_page(viewport={"width": 1056, "height": 816}, device_scale_factor=2)
        pagina.goto("file://" + HTML)
        pagina.wait_for_timeout(800)
        pagina.pdf(path=PDF, width="11in", height="8.5in", print_background=True, prefer_css_page_size=True)
        laminas = pagina.locator("section.pagina")
        rutas = [ruta_lamina(i + 1) for i in range(laminas.count())]
        for i, ruta in enumerate(rutas):
            laminas.nth(i).screenshot(path=ruta)
        navegador.close()
    return [PDF, *rutas]


# =======================================================================
# PANTALLAS DE LA APP, CON DATOS INVENTADOS
# =======================================================================
def reporte_inventado():
    """Bytes de un Excel como el semanal, con clientes que no existen."""
    hoy = datetime.datetime.combine(datetime.date.today(), datetime.time())

    def fila(folio, nombre, dias, **extra):
        return {"Folio": folio, "Nombre_Cliente": nombre, "PDV": 1000001, "Agencia": PDV,
                "Fecha_Cotizacion": hoy - datetime.timedelta(days=dias), "ESTATUS": "FALTANTE",
                "Solicitud": None, "BC": None, "ID": None, "Comentarios": None, **extra}

    contrato = dict.fromkeys(["Clausulado", "Caratula", "Pagare", "Factura", "Domiciliacion"])
    financiados = [
        fila(10000005, "CLIENTE CINCO*EVA", 20, BC=1, ID=1, **contrato),
        fila(10000006, "CLIENTE SEIS*HUGO", 15, BC=1, ID=1,
             **{**dict.fromkeys(contrato, 1), "Solicitud": 1, "Factura": 0}),
    ]
    for f in financiados:
        f["Fecha_Pago"] = f["Fecha_Cotizacion"]
    no_financiados = [
        fila(10000001, "CLIENTE UNO*ANA", 34), fila(10000002, "CLIENTE DOS*LUIS", 21),
        fila(10000003, "CLIENTE TRES*SARA", 12, ID=1), fila(10000004, "CLIENTE CUATRO*JOSE", 5),
    ]
    memoria = io.BytesIO()
    with pd.ExcelWriter(memoria) as libro:
        pd.DataFrame(financiados).to_excel(libro, sheet_name="Financiados", index=False)
        pd.DataFrame(no_financiados).to_excel(libro, sheet_name="No-Financiados", index=False)
    return memoria.getvalue()


def _recorte(pagina, desde, hasta, nombre, margen=14):
    """Captura la tarjeta entre dos elementos (el alto) y su ancho completo."""
    pagina.wait_for_timeout(1200)
    a, b = desde.bounding_box(), hasta.bounding_box()
    y = a["y"] - margen
    zona = {"x": 372, "y": y, "width": 756, "height": b["y"] + b["height"] + margen - y}
    pagina.screenshot(path=os.path.join(CARPETA, f"acuse_pantalla_{nombre}.png"), clip=zona)


def capturas():
    from playwright.sync_api import sync_playwright

    app = subprocess.Popen(
        [sys.executable, "-m", "streamlit", "run", "streamlit_app.py", "--server.headless", "true",
         "--server.port", str(PUERTO), "--browser.gatherUsageStats", "false"],
        cwd=RAIZ, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            try:
                urllib.request.urlopen(f"http://localhost:{PUERTO}/_stcore/health", timeout=1)
                break
            except OSError:
                time.sleep(0.5)
        with sync_playwright() as p:
            navegador = _navegador(p)
            pagina = navegador.new_page(viewport={"width": 1200, "height": 2400}, device_scale_factor=2)
            pagina.goto(f"http://localhost:{PUERTO}")
            pagina.get_by_text("Acuse de reporte faltantes").first.click(timeout=60000)
            pagina.wait_for_timeout(1500)
            pagina.locator("input[type=file]").first.set_input_files(
                {"name": "Reporte Faltantes 18122026.xlsx", "buffer": reporte_inventado(),
                 "mimeType": "application/octet-stream"})
            pagina.get_by_text("Leído:").wait_for(timeout=60000)
            selector = pagina.locator("[data-testid=stSelectbox]").first
            selector.locator("input").click()
            pagina.get_by_role("option").first.click()
            tabla = pagina.locator("[data-testid=stDataFrame]").first
            tabla.wait_for()
            facturas = pagina.get_by_placeholder("467 o CFN000000467")
            for i, numero in enumerate(("467", "468")):
                facturas.nth(i).fill(numero)
                facturas.nth(i).press("Enter")
                pagina.wait_for_timeout(900)
            for etiqueta, valor in (("Número de guía", "1234567890"), ("Ejecutivo *", "NOMBRE DEL EJECUTIVO"),
                                    ("Nombre en la firma *", "NOMBRE DE QUIEN RECIBE")):
                campo = pagina.get_by_label(etiqueta)
                campo.fill(valor)
                campo.press("Enter")
                pagina.wait_for_timeout(900)
            firma = pagina.get_by_label("Nombre en la firma *")
            firma.blur()
            pagina.mouse.move(5, 5)          # sin la barra flotante de la tabla
            _recorte(pagina, selector, tabla, "lista")
            _recorte(pagina, pagina.get_by_text("Números de factura", exact=True), firma, "datos")
            pagina.get_by_role("button", name="Generar acuse").click()
            boton = pagina.locator("[data-testid=stDownloadButton]")
            boton.nth(1).wait_for(timeout=60000)
            pagina.mouse.move(5, 5)
            _recorte(pagina, pagina.get_by_text("Descargas", exact=True), boton.nth(2), "descargas")
            with pagina.expect_download() as descarga:
                boton.first.click()
            with pdfplumber.open(descarga.value.path()) as acuse:
                acuse.pages[0].to_image(resolution=130).original.save(
                    os.path.join(CARPETA, "acuse_pantalla_pdf.png"))
            navegador.close()
    finally:
        app.terminate()


if __name__ == "__main__":
    if "--capturas" in sys.argv:
        capturas()
    for ruta in generar() if os.path.exists(HTML) else []:
        print("✔", os.path.relpath(ruta, RAIZ))
