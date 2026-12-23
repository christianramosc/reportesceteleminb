"""Adaptador del acuse de reporte de faltantes para el registro."""

from . import acuse_faltantes as _acuse
from . import acuse_excel as _excel
from . import faltantes as _falt
from .registro import Herramienta


def ejecutar(rutas_archivos, carpeta_salida="salida", datos_acuse=None, expedientes=None, **_opciones):
    """El reporte ya se leyó en la página (vista_acuse): aquí llegan los
    renglones que el usuario confirmó, no se vuelve a abrir el Excel."""
    if not datos_acuse or not expedientes:
        raise ValueError("Elige al menos un expediente para el acuse.")
    listos = [{**e, "comentario": e["comentario"].strip() or _falt.comentario_automatico(e)}
              for e in expedientes]
    print(f"{datos_acuse.nombre_pdv}: {len(listos)} renglones en el acuse.")
    return [_acuse.construir(datos_acuse, listos, carpeta_salida),
            _excel.construir(datos_acuse, listos, carpeta_salida)]


def capturar(archivos, clave, al_cambiar):
    from .vista_acuse import capturar as _capturar   # importa streamlit solo en la app
    return _capturar(archivos, clave, al_cambiar)


HERRAMIENTA = Herramienta(
    id="acuse_faltantes",
    nombre="📮 Acuse de reporte faltantes",
    descripcion=(
        "Sube el reporte semanal de faltantes y revisa la lista de tu PDV, que ya viene "
        "armada: solo faltan los números de factura y la guía. Se genera el acuse de "
        "entrega a resguardo en PDF y en Excel editable, listos para imprimir."
    ),
    multiple_archivos=False,
    tipos_permitidos=["zip", "xlsx", "xlsm"],
    ejecutar=ejecutar,
    capturar=capturar,
    ayuda_archivo="El ZIP tal como llega por correo, o el Excel que trae adentro.",
    icono=":material/outgoing_mail:",
    nombre_corto="Acuse de reporte faltantes",
    texto_generar="Generar acuse",
    # Se regenera con: python -m scripts.guia_acuse
    guia="guias/Guia_Acuse_de_reporte_faltantes.pdf",
    guia_vistas=[("Mapa rápido", "guias/guia_acuse_1.png"), ("En pantalla", "guias/guia_acuse_2.png"),
                 ("Qué se envía", "guias/guia_acuse_3.png"), ("Si algo sale mal", "guias/guia_acuse_4.png")],
)
