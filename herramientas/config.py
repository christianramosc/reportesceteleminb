"""Datos que aparecen en el encabezado y el pie de los reportes.

Antes cada reporte tenía sus propias constantes de módulo
(SUBTITULO_EMPRESA, NOMBRE_ANALISTA), repetidas en cinco archivos, y cada
adaptador las sobrescribía antes de generar. Como Streamlit atiende a todos
los usuarios en un solo proceso, esas constantes eran compartidas: el PDF de
una persona podía salir con el PDV de otra. Ahora los datos viajan como
parámetro (DatosReporte) y los valores por defecto viven solo aquí.
"""

from dataclasses import dataclass

NOMBRE_EMPRESA = "AUTOEXPRESS INBURSA"
PDV_DEFECTO = "MG Colima PYD"
ANALISTA_DEFECTO = "Christian Ramos"

# Acuse de reporte faltantes: valores con los que abre la página (se pueden
# cambiar ahí mismo). ACUSE_PDV se escribe como viene en el reporte.
ACUSE_PDV = "MG COLIMA PYD"
ACUSE_MARCA = "MG"          # solo se ofrecen los PDV de esta marca
ACUSE_EJECUTIVO = "DANIEL VALENTE VALLEJO"
ACUSE_RECEPTOR = "CHRISTIAN RAMOS CASTILLO"


@dataclass(frozen=True)
class DatosReporte:
    """PDV, implant y empresa de UNA corrida."""

    pdv: str = PDV_DEFECTO
    analista: str = ANALISTA_DEFECTO
    empresa: str = NOMBRE_EMPRESA
    # Lo que los datos no traen: el contexto que solo conoce quien hace el
    # reporte ("septiembre tuvo la feria", "falta la bitácora de la semana 4").
    # Se imprime en la portada, antes de las acciones. Vacío = no se imprime.
    mensaje: str = ""

    @classmethod
    def desde_opciones(cls, nombre_pdv=None, nombre_analista=None,
                       mensaje_principal=None, **_otras):
        """Lo que escribió el usuario en la app; vacío = valor por defecto."""
        return cls(
            pdv=(nombre_pdv or "").strip() or PDV_DEFECTO,
            analista=(nombre_analista or "").strip() or ANALISTA_DEFECTO,
            mensaje=(mensaje_principal or "").strip(),
        )
