"""Datos que aparecen en el encabezado y el pie de los reportes.

Antes cada reporte tenía sus propias constantes de módulo
(SUBTITULO_EMPRESA, NOMBRE_ANALISTA), repetidas en cinco archivos, y cada
adaptador las sobrescribía antes de generar. Como Streamlit atiende a todos
los usuarios en un solo proceso, esas constantes eran compartidas: el PDF de
una persona podía salir con el PDV de otra. Ahora los datos viajan como
parámetro (DatosReporte). El PDV y el implant NO tienen valor por defecto: los
captura quien genera el reporte y sin ellos no se genera.
"""

from dataclasses import dataclass

NOMBRE_EMPRESA = "AUTOEXPRESS INBURSA"

# Acuse de reporte faltantes. El ejecutivo se puede cambiar en la página.
ACUSE_MARCA = "MG"          # solo se ofrecen los PDV de esta marca
ACUSE_EJECUTIVO = "DANIEL VALENTE VALLEJO"


@dataclass(frozen=True)
class DatosReporte:
    """PDV, implant y empresa de UNA corrida."""

    pdv: str = ""
    analista: str = ""
    empresa: str = NOMBRE_EMPRESA
    # Lo que los datos no traen: el contexto que solo conoce quien hace el
    # reporte ("septiembre tuvo la feria", "falta la bitácora de la semana 4").
    # Se imprime en la portada, antes de las acciones. Vacío = no se imprime.
    mensaje: str = ""

    @classmethod
    def desde_opciones(cls, nombre_pdv=None, nombre_analista=None,
                       mensaje_principal=None, **_otras):
        """Lo que escribió el usuario en la app. PDV e implant son obligatorios."""
        pdv, analista = (nombre_pdv or "").strip(), (nombre_analista or "").strip()
        faltan = [t for t, v in (("el nombre del PDV", pdv), ("el implant", analista)) if not v]
        if faltan:
            raise ValueError("Falta " + " y ".join(faltan) + ".")
        return cls(
            pdv=pdv,
            analista=analista,
            mensaje=(mensaje_principal or "").strip(),
        )
