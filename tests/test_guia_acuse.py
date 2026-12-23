"""La guía de uso del acuse: que exista completa, que no se quede atrás de la
herramienta y que no lleve datos reales."""

import os
import re

import pdfplumber
from PIL import Image

from herramientas.acuse_faltantes import DOC_COLUMNS
from herramientas.faltantes import DOCS_EXPEDIENTE_COMPLETO, UMBRAL_REZAGO_DIAS
from herramientas.herramienta_acuse_faltantes import HERRAMIENTA as ACUSE
from scripts import guia_acuse


def _html():
    with open(guia_acuse.HTML, encoding="utf-8") as f:
        return f.read()


def test_pdf_e_imagenes_estan_en_el_repo():
    assert os.path.join(guia_acuse.RAIZ, ACUSE.guia) == guia_acuse.PDF
    with pdfplumber.open(guia_acuse.PDF) as pdf:
        assert len(pdf.pages) == len(ACUSE.guia_vistas) == 4
        assert (round(pdf.pages[0].width), round(pdf.pages[0].height)) == (792, 612)
    for i, (_, ruta) in enumerate(ACUSE.guia_vistas, 1):
        assert os.path.join(guia_acuse.RAIZ, ruta) == guia_acuse.ruta_lamina(i)
        with Image.open(guia_acuse.ruta_lamina(i)) as imagen:
            assert imagen.size == (2112, 1632)


def test_la_guia_coincide_con_la_herramienta():
    """Si cambian los documentos o el umbral, hay que actualizar
    guias/guia_acuse.html y correr: python -m scripts.guia_acuse"""
    html = _html()
    codigos = re.findall(r'data-codigo="(\w+)"><span style="color:(#15803D|transparent)', html)
    assert [c for c, _ in codigos] == [c for c, _ in DOC_COLUMNS]
    assert {c for c, color in codigos if color != "transparent"} == set(DOCS_EXPEDIENTE_COMPLETO)
    assert f"{len(DOCS_EXPEDIENTE_COMPLETO)} documentos" in html
    assert f"más de {UMBRAL_REZAGO_DIAS}" in html
    assert "{" not in html.split("<body>")[1]          # ningún texto sin sustituir
