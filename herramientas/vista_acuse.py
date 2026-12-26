"""Paso 2 del acuse de faltantes: revisar en la página lo que se va a enviar.

El reporte ya dice qué falta de cada folio, así que la lista se propone sola;
aquí se quita lo que no va, se captura la factura y, si hace falta, se agregan
folios que no vienen en el reporte.
"""

import os

import pandas as pd
import streamlit as st

import ui_estilos as ui

from . import faltantes as _falt
from . import fechas as _fechas
from .acuse_faltantes import CODIGOS, DOC_COLUMNS, DatosAcuse
from .config import ACUSE_EJECUTIVO, ACUSE_MARCA

# Si existe, se usa siempre y ya no hay que subir el logo cada semana.
RUTA_LOGO = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                         "recursos", "logo_mg.png")
_AYUDA_DOCS = "  \n".join(f"{codigo}: {nombre}" for codigo, nombre in DOC_COLUMNS)


def _leer(archivo, clave):
    """Reporte ya leído. Se guarda en la sesión (se borra al cambiar el
    archivo) para no abrir el Excel en cada clic."""
    guardado = st.session_state.get(clave)
    if guardado and guardado[0] == archivo.file_id:
        return guardado[1]
    with st.spinner("Leyendo el reporte…"):
        reporte = _falt.leer(archivo.name, archivo.getvalue())
    st.session_state[clave] = (archivo.file_id, reporte)
    return reporte


def _columnas():
    cc = st.column_config
    return {
        "enviar": cc.CheckboxColumn("Enviar", width=70),
        "folio": cc.TextColumn("Folio", width="small"),
        "nombre": cc.TextColumn("Cliente", width="medium"),
        "tipo": cc.TextColumn("Se envía", width=145),
        "factura": cc.TextColumn("Factura", width="small",
                                 help="Solo el número (467) o completa (CFN000000467)."),
        "dias": cc.NumberColumn("Días", width=55,
                                help="Desde la fecha de pago (financiados) o de cotización (no financiados)."),
        "nota": cc.TextColumn("Nota del reporte", width="medium"),
        "original": cc.MultiselectColumn("Original", options=CODIGOS, help=_AYUDA_DOCS, width="medium"),
        "copia": cc.MultiselectColumn("Copia", options=CODIGOS, help=_AYUDA_DOCS, width="small"),
        "comentario": cc.TextColumn("Comentario", width="medium",
                                    help="Vacío = el de siempre (BURO DE CREDITO, EXPEDIENTE COMPLETO / FACTURA…)."),
    }


def _elegir_pdv(reporte, clave, al_cambiar):
    pdvs = reporte.pdvs_de_marca(ACUSE_MARCA)
    if not pdvs:
        st.warning(f"Este reporte no trae ningún PDV de {ACUSE_MARCA}.", icon=":material/store:")
        return None
    # Sin PDV elegido de entrada: es obligatorio escogerlo.
    return st.selectbox("PDV *", pdvs, index=None, key=f"{clave}_pdv", on_change=al_cambiar,
                        format_func=lambda p: f"{p[0]} · {p[1]}" if p[1] else p[0],
                        placeholder="Elige el PDV (obligatorio)",
                        help="Escribe para buscar. Si un PDV no aparece, no tiene faltantes en este reporte.")


def _tabla_reporte(renglones, clave, al_cambiar):
    # La factura no va aquí: tiene su propio campo abajo (_facturas), porque
    # los financiados quedan al final de la tabla.
    orden = [c for c in _columnas() if c != "factura"]
    editada = st.data_editor(
        pd.DataFrame(renglones, columns=orden), column_config=_columnas(), column_order=orden,
        disabled=["folio", "tipo", "dias", "nota"], hide_index=True, width="stretch",
        num_rows="fixed", key=f"{clave}_tabla", on_change=al_cambiar,
        height=min(len(renglones), 20) * 35 + 38,      # sin barra hasta 20 renglones
    )
    return [{**r, "factura": ""} for r in editada.to_dict("records") if r["enviar"]]


def _facturas(renglones, clave, al_cambiar):
    """Un campo por cada expediente que lleva factura."""
    con_factura = [r for r in renglones if "FAC" in _lista(r["original"])]
    if not con_factura:
        return
    st.markdown("**Números de factura**")
    columnas = st.columns(2)
    for i, r in enumerate(con_factura):
        r["factura"] = columnas[i % 2].text_input(
            f"{r['folio']} · {r['nombre']}", key=f"{clave}_factura_{r['folio']}",
            on_change=al_cambiar, placeholder="467 o CFN000000467")


def _tabla_extra(clave, al_cambiar):
    """Folios que no vienen en el reporte."""
    orden = ["folio", "nombre", "tipo", "factura", "original", "copia", "comentario"]
    columnas = {c: v for c, v in _columnas().items() if c in orden}
    columnas["tipo"] = st.column_config.SelectboxColumn(
        "Se envía", options=[_falt.BURO, _falt.COMPLETO], default=_falt.BURO, required=True)
    with st.expander("Agregar folios que no vienen en el reporte", icon=":material/add:"):
        st.caption("Escribe folio, cliente y qué se envía. Original y Copia solo se llenan "
                   "si van documentos distintos a los de siempre.")
        vacia = pd.DataFrame({c: pd.Series(dtype=object) for c in orden})
        editada = st.data_editor(vacia, column_config=columnas, column_order=orden,
                                 hide_index=True, width="stretch", num_rows="dynamic",
                                 key=f"{clave}_extra", on_change=al_cambiar)
    extras = []
    for r in editada.to_dict("records"):
        if not _falt._texto(r["folio"]):
            if _falt._texto(r["nombre"]):
                st.warning(f"A {r['nombre']} le falta el folio: no se incluye en el acuse.",
                           icon=":material/tag:")
            continue
        completo = r["tipo"] == _falt.COMPLETO
        if not (_lista(r["original"]) or _lista(r["copia"])):
            r["original"] = _falt.DOCS_EXPEDIENTE_COMPLETO if completo else ["BDC"]
            r["copia"] = [] if completo else ["ID"]
        extras.append(r)
    return extras


def _lista(valor):
    return list(valor) if isinstance(valor, (list, tuple)) or hasattr(valor, "tolist") else []


def _limpio(r):
    return {**{c: _falt._texto(r[c]) for c in ("folio", "factura", "comentario")},
            "nombre": _falt.nombre_cliente(_falt._texto(r["nombre"])), "tipo": r["tipo"],
            "original": _lista(r["original"]), "copia": _lista(r["copia"])}


def _avisos(expedientes):
    sin_factura = [e["folio"] for e in expedientes if "FAC" in e["original"] and not e["factura"]]
    if sin_factura:
        st.warning("Falta el número de factura de: " + ", ".join(sin_factura)
                   + ". Puedes generar el acuse, pero sale sin ese dato.", icon=":material/receipt_long:")
    vistos, repetidos = set(), []
    for e in expedientes:
        llave = (e["folio"], e["tipo"])
        if llave in vistos:
            repetidos.append(e["folio"])
        vistos.add(llave)
    if repetidos:
        st.warning("Folios repetidos en el acuse: " + ", ".join(repetidos) + ".",
                   icon=":material/content_copy:")
    sin_docs = [e["folio"] for e in expedientes if not (e["original"] or e["copia"])]
    if sin_docs:
        st.warning("Sin ningún documento marcado: " + ", ".join(sin_docs) + ".",
                   icon=":material/checklist:")


def _datos(agencia, pdv, clave, clave_pdv, al_cambiar):
    """clave_pdv: para lo que cambia con el PDV o el archivo. Así la guía y el
    número de un PDV no se quedan escritos en el acuse de otro."""
    izq, der = st.columns(2)
    numero = izq.text_input("Número de PDV", value=pdv, key=f"{clave_pdv}_numero", on_change=al_cambiar,
                            help="Sale del reporte. Corrígelo aquí si viene mal; solo cambia en el acuse.")
    guia = der.text_input("Número de guía", key=f"{clave_pdv}_guia", on_change=al_cambiar,
                          placeholder="Vacío si aún no la tienes")
    fecha = izq.date_input("Fecha de entrega", value=_fechas.hoy(), format="DD/MM/YYYY",
                           key=f"{clave}_fecha", on_change=al_cambiar)
    ejecutivo = der.text_input("Ejecutivo *", value=ACUSE_EJECUTIVO, key=f"{clave}_ejecutivo",
                               on_change=al_cambiar)
    receptor = izq.text_input("Nombre en la firma *", key=f"{clave}_receptor", on_change=al_cambiar,
                              placeholder="Obligatorio: quien firma de recibido")
    with st.expander("Más opciones", icon=":material/tune:"):
        filas = st.number_input("Filas en blanco al final", 0, 40, 8, key=f"{clave}_filas",
                                on_change=al_cambiar,
                                help="Para agregar expedientes a mano después de imprimir. Se ponen "
                                     "menos si así la firma cabe en la misma hoja.")
        logo = None
        if os.path.exists(RUTA_LOGO):
            with open(RUTA_LOGO, "rb") as f:
                logo = f.read()
        subido = st.file_uploader("Logo (opcional)", type=["png", "jpg", "jpeg"],
                                  key=f"{clave}_logo", on_change=al_cambiar)
        if subido:
            logo = subido.getvalue()
    return DatosAcuse(ejecutivo.strip(), agencia, numero.strip(), receptor.strip(), fecha or _fechas.hoy(),
                      guia.strip(), logo, int(filas))


def capturar(archivos, clave, al_cambiar):
    """Dibuja el paso y devuelve las opciones de ejecutar(), o None si todavía
    no se puede generar.

    al_cambiar: se llama con cualquier edición, para que no quede en pantalla
    la descarga de un acuse con los datos anteriores."""
    ui.paso(2, "Revisa lo que vas a enviar",
            "La lista sale del reporte. Desmarca lo que no va y captura las facturas.")
    try:
        reporte = _leer(archivos[0], clave)
    except _falt.ReporteInvalido as e:
        st.error(str(e), icon=":material/error:")
        return None

    st.caption(f"Leído: {reporte.archivo}"
               + (f" · reporte del {reporte.fecha:%d/%m/%Y}" if reporte.fecha else ""))
    for aviso in reporte.avisos:
        st.warning(aviso, icon=":material/view_column:")

    elegido = _elegir_pdv(reporte, clave, al_cambiar)
    if elegido is None:
        return None
    agencia, pdv = elegido
    # Las tablas dependen del archivo y del PDV: con otra llave, las ediciones
    # de uno no se aplican por posición a los renglones del otro.
    clave_tabla = f"{clave}_{archivos[0].file_id}_{agencia}_{pdv}"
    renglones = _falt.expedientes_pendientes(reporte, agencia, pdv, _fechas.hoy())
    otros = _falt.excluidos_por_estatus(reporte, agencia, pdv)
    if otros:
        detalle = ", ".join(f"{estatus} ({n})" for estatus, n in otros.items())
        st.warning(f"{sum(otros.values())} folios de este PDV no están en la lista porque su estatus no es "
                   f"FALTANTE: {detalle}. Si deberían ir, agrégalos a mano.", icon=":material/filter_alt:")
    elegidos = []
    if renglones:
        rezago = sum((r["dias"] or 0) > _falt.UMBRAL_REZAGO_DIAS for r in renglones)
        if rezago:
            st.warning(f"{rezago} renglones con más de {_falt.UMBRAL_REZAGO_DIAS} días: "
                       "riesgo de bloqueo del PDV.", icon=":material/schedule:")
        sin_fecha = sum(not r["enviar"] for r in renglones)
        if sin_fecha:
            st.info(f"{sin_fecha} folios sin fecha de cotización (01/01/1900) quedan al final y "
                    "sin marcar.", icon=":material/event_busy:")
        elegidos = _tabla_reporte(renglones, clave_tabla, al_cambiar)
        _facturas(elegidos, clave_tabla, al_cambiar)
    else:
        st.success("Este PDV no tiene documentos pendientes en el reporte.",
                   icon=":material/check_circle:")
    # Burós primero y expedientes después, también con los agregados a mano.
    expedientes = sorted(map(_limpio, elegidos + _tabla_extra(clave_tabla, al_cambiar)),
                         key=lambda e: e["tipo"] != _falt.BURO)

    cuenta = [(t, sum(e["tipo"] == t for e in expedientes))
              for t in (_falt.BURO, _falt.COMPLETO, _falt.COMPLEMENTO)]
    st.caption(f"**{len(expedientes)} renglones en el acuse**"
               + "".join(f" · {t}: {n}" for t, n in cuenta if n))
    _avisos(expedientes)
    datos = _datos(agencia, pdv, clave, clave_tabla, al_cambiar)
    faltan = [t for t, v in (("Ejecutivo", datos.ejecutivo), ("Nombre en la firma", datos.receptor)) if not v]
    if faltan:
        st.caption(f":red[Para generar, captura: {' y '.join(faltan)}.]")
    if faltan or not expedientes:
        return None
    return {"datos_acuse": datos, "expedientes": expedientes}
