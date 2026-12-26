"""Lee el reporte semanal "Faltantes Financiados y No Financiados" y decide qué
documentos toca enviar de cada folio.

El archivo cambia de una semana a otra: a veces llega dentro de una carpeta en
el ZIP, las hojas se llaman "Financiados ", "reporte_Financiados" o
"No-Financiados ", y unas semanas trae las columnas Gerente y Ejecutivo y otras
no. Por eso aquí NADA se lee por posición: el encabezado se busca en las
primeras filas y cada columna se reconoce por su nombre, sin importar orden,
acentos, mayúsculas ni columnas de más. Si aparece un nombre nuevo, basta con
agregarlo a ALIAS.
"""

import datetime
import io
import re
import unicodedata
import zipfile
from dataclasses import dataclass, field

import pandas as pd

UMBRAL_REZAGO_DIAS = 60      # ~2 meses: a partir de ahí el PDV corre riesgo de bloqueo
_FILAS_BUSCAR_ENCABEZADO = 25
_LIMITE_DESCOMPRIMIDO = 300 * 1024 * 1024   # el reporte real pesa ~5 MB

# Nombre interno -> nombres con los que puede venir (ya normalizados con _clave).
ALIAS = {
    "folio": ("folio", "folios", "foliocck", "nofolio", "numfolio", "numerodefolio",
              "foliosolicitud", "foliocredito"),
    "nombre": ("nombrecliente", "nombredelcliente", "nombredecliente", "cliente", "nombre",
               "nombrecompleto"),
    "pdv": ("pdv", "nopdv", "numpdv", "numeropdv", "numerodepdv", "idpdv", "clavepdv"),
    "agencia": ("agencia", "nombreagencia", "nombrepdv", "nombredepdv", "nombredelpdv",
                "puntodeventa", "distribuidor"),
    "ejecutivo": ("ejecutivo", "nombreejecutivo", "ejecutivoresponsable"),
    "estatus": ("estatus", "status"),
    "fecha_cotizacion": ("fechacotizacion", "fechadecotizacion", "fechacaptura"),
    "fecha_pago": ("fechapago", "fechadepago", "fechafinanciamiento"),
    "comentarios": ("comentarios", "comentario", "observaciones", "observacion"),
    "SOL": ("solicitud", "sol", "solicituddecredito"),
    "BDC": ("bc", "bdc", "buro", "burodecredito", "consultabc", "consultabdc",
            "consultadeburo", "autorizacionbc", "autorizacionbdc"),
    "ID": ("id", "identificacion", "identificacionoficial", "ine", "ife"),
    "CLA": ("clausulado", "clausulas"),
    "CAR": ("caratula", "caratuladecontrato"),
    "PAG": ("pagare",),
    "FAC": ("factura", "facturaoriginal"),
    "DOMI": ("domiciliacion", "formatodomiciliacion"),
}
_POR_NOMBRE = {alias: campo for campo, lista in ALIAS.items() for alias in lista}

ETIQUETA_CAMPO = {
    "folio": "Folio", "nombre": "Nombre del cliente", "pdv": "PDV", "agencia": "Agencia",
    "fecha_cotizacion": "Fecha de cotización", "fecha_pago": "Fecha de pago",
    "comentarios": "Comentarios", "estatus": "Estatus", "SOL": "Solicitud",
    "BDC": "Buró de crédito", "ID": "Identificación", "CLA": "Clausulado", "CAR": "Carátula",
    "PAG": "Pagaré", "FAC": "Factura", "DOMI": "Domiciliación",
}

# Documentos del contrato que el reporte controla en Financiados. El buró y la
# identificación van aparte: se envían en su propio renglón del acuse.
DOCS_CONTRATO = ("SOL", "CLA", "CAR", "PAG", "FAC", "DOMI")
DOCS_BURO = ("BDC", "ID")

# Lo que se marca en "original" al enviar un expediente completo.
DOCS_EXPEDIENTE_COMPLETO = ("SOL", "BDC", "CAR", "HC", "FAC", "PAG", "DOMI",
                            "CLA", "DISP", "AMORT", "SEG", "POL", "CHK")

BURO = "Buró de crédito"
COMPLETO = "Expediente completo"
COMPLEMENTO = "Solo lo que falta"


class ReporteInvalido(ValueError):
    """El archivo no se pudo leer; el mensaje es para quien usa la app."""


# =======================================================================
# LECTURA
# =======================================================================
def _clave(texto):
    """'Mes_Año ' -> 'mesano': solo letras y números, sin acentos."""
    t = unicodedata.normalize("NFKD", str(texto if texto is not None else ""))
    return re.sub(r"[^a-z0-9]", "", t.encode("ascii", "ignore").decode().lower())


def _fecha_en_nombre(nombre):
    """'Reporte ... 18122026.xlsx' -> date(2026, 12, 18); sin fecha -> None."""
    for d, m, a in re.findall(r"(?<!\d)(\d{2})[-_. ]?(\d{2})[-_. ]?(20\d{2})(?!\d)", nombre):
        try:
            return datetime.date(int(a), int(m), int(d))
        except ValueError:
            continue
    return None


def _excel_del_zip(contenido):
    """(nombre, bytes) del Excel dentro del ZIP, esté o no en una carpeta. Si
    vienen varios, el de fecha más reciente en el nombre."""
    try:
        with zipfile.ZipFile(io.BytesIO(contenido)) as z:
            candidatos = [i for i in z.infolist()
                          if i.filename.lower().endswith((".xlsx", ".xlsm"))
                          and "__MACOSX" not in i.filename
                          and not i.filename.rsplit("/", 1)[-1].startswith(("~$", "."))]
            if not candidatos:
                raise ReporteInvalido("El ZIP no trae ningún archivo de Excel (.xlsx).")
            elegido = max(candidatos, key=lambda i: (
                _fecha_en_nombre(i.filename.rsplit("/", 1)[-1]) or datetime.date.min, i.date_time))
            if elegido.file_size > _LIMITE_DESCOMPRIMIDO:
                raise ReporteInvalido("El Excel dentro del ZIP es demasiado grande.")
            return elegido.filename.rsplit("/", 1)[-1], z.read(elegido)
    except (zipfile.BadZipFile, RuntimeError) as e:   # RuntimeError: ZIP con contraseña
        raise ReporteInvalido("No se pudo abrir el ZIP: está dañado o tiene contraseña.") from e


def _encabezado(cruda):
    """(fila, {columna: campo}) del encabezado, o None si la hoja no es un
    listado de folios. Gana la fila que reconoce más columnas."""
    mejor = None
    for i in range(min(_FILAS_BUSCAR_ENCABEZADO, len(cruda))):
        campos = {}
        for j, valor in enumerate(cruda.iloc[i]):
            campo = _POR_NOMBRE.get(_clave(valor)) if isinstance(valor, str) else None
            if campo and campo not in campos.values():
                campos[j] = campo
        hay = set(campos.values())
        if {"folio", "nombre"} <= hay and hay & {"agencia", "pdv"}:
            if mejor is None or len(campos) > len(mejor[1]):
                mejor = (i, campos)
    return mejor


def _proporcion(columna, prueba):
    """Qué parte de los valores no vacíos cumple la prueba (0 si no hay)."""
    valores = columna.dropna()
    return float(valores.map(prueba).mean()) if len(valores) else 0.0


def _corregir_encabezado(datos, campos):
    """(campos, columnas recorridas). El reporte del 24/12/2026 llegó sin los
    títulos Tipo_Persona y Mes_Año pero con sus datos, así que todos los
    encabezados siguientes quedaron sobre la columna equivocada.

    Se nota en ESTATUS, la única columna que dice FALTANTE: si su encabezado no
    está sobre esos valores, se recorren lo mismo él y los que le siguen
    (documentos y comentarios), y también las fechas si así caen en fechas."""
    muestra = datos.iloc[::max(1, len(datos) // 500)]
    columna = {campo: j for j, campo in campos.items()}

    def es_estatus(j):
        return _proporcion(muestra.iloc[:, j], lambda v: "faltant" in _clave(v)) > 0.5

    def es_fecha(j):
        return _proporcion(muestra.iloc[:, j], lambda v: isinstance(v, datetime.datetime)) > 0.5

    if "estatus" not in columna or es_estatus(columna["estatus"]):
        return campos, 0
    reales = [j for j in range(datos.shape[1]) if es_estatus(j)]
    if len(reales) != 1:
        return campos, 0
    corrido = reales[0] - columna["estatus"]
    corregidos = {}
    for j, campo in campos.items():
        nuevo = j + corrido
        dentro = 0 <= nuevo < datos.shape[1]
        if j >= columna["estatus"] or (campo.startswith("fecha_") and dentro
                                       and not es_fecha(j) and es_fecha(nuevo)):
            j = nuevo
        if 0 <= j < datos.shape[1]:
            corregidos[j] = campo
    return corregidos, corrido


def _es_no_financiados(nombre_hoja, campos):
    """Por el nombre de la hoja; si no lo dice, por las columnas (solo los
    financiados traen fecha de pago y documentos del contrato)."""
    clave = _clave(nombre_hoja)
    if "financiad" in clave:
        return bool(re.search(r"no(n)?financiad", clave)) or clave.startswith("sinfinanciar")
    return not ({"fecha_pago", "CLA", "CAR", "PAG", "DOMI"} & set(campos))


def _folio(valor):
    if valor is None or (isinstance(valor, float) and pd.isna(valor)):
        return ""
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    return re.sub(r"\.0$", "", str(valor).strip())


def _texto(valor):
    if valor is None or (not isinstance(valor, str) and pd.isna(valor)):
        return ""
    return re.sub(r"\s+", " ", str(valor)).strip()


@dataclass
class Reporte:
    """El reporte ya leído, con columnas de nombre fijo (las claves de ALIAS)."""
    archivo: str
    fecha: datetime.date | None
    financiados: pd.DataFrame
    no_financiados: pd.DataFrame
    avisos: list = field(default_factory=list)

    def pdvs(self):
        """[(agencia, número de PDV)] que aparecen en el reporte, en orden."""
        juntos = pd.concat([self.financiados, self.no_financiados])[["agencia", "pdv"]]
        return sorted(set(juntos.itertuples(index=False, name=None)))

    def pdvs_de_marca(self, marca):
        """Solo los PDV de una marca: su agencia empieza con ella ("MG TEPIC").
        El reporte no trae columna de marca y mezcla las de todo el país."""
        return [p for p in self.pdvs() if p[0].upper().split()[:1] == [marca.upper()]]


def leer(nombre, contenido):
    """Lee el ZIP o el Excel semanal (bytes) y devuelve un Reporte."""
    if nombre.lower().endswith(".zip"):
        nombre, contenido = _excel_del_zip(contenido)
    try:
        hojas = pd.read_excel(io.BytesIO(contenido), sheet_name=None, header=None)
    except Exception as e:
        raise ReporteInvalido(
            f"No se pudo abrir «{nombre}». Revisa que sea un Excel (.xlsx) sin contraseña.") from e

    grupos = {False: [], True: []}      # ¿es No Financiados? -> tablas
    avisos = []
    for hoja, cruda in hojas.items():
        hallado = _encabezado(cruda)
        if hallado is None:
            continue
        fila, campos = hallado
        no_fin = _es_no_financiados(hoja, campos.values())
        campos, corrido = _corregir_encabezado(cruda.iloc[fila + 1:], campos)
        if corrido:
            avisos.append(f"La hoja «{str(hoja).strip()}» llegó con los encabezados recorridos "
                          f"{abs(corrido)} columna(s). Se acomodaron solos; revisa que la lista esté bien.")
        tabla = cruda.iloc[fila + 1:, list(campos)].copy()
        tabla.columns = list(campos.values())

        esperadas = ["agencia", "pdv", "estatus", "comentarios", "BDC", "ID"]
        esperadas += ["fecha_cotizacion"] if no_fin else ["fecha_pago", *DOCS_CONTRATO]
        faltan = [ETIQUETA_CAMPO[c] for c in esperadas if c not in tabla]
        if faltan:
            avisos.append(f"La hoja «{str(hoja).strip()}» no trae: {', '.join(faltan)}. "
                          "Lo que falta se toma como pendiente de enviar.")
        grupos[no_fin].append(_normalizar(tabla))

    if not grupos[False] and not grupos[True]:
        raise ReporteInvalido(
            f"No encontré las columnas Folio, Nombre y Agencia en ninguna hoja de «{nombre}». "
            "¿Es el reporte de faltantes?")
    for no_fin, etiqueta in ((False, "Financiados"), (True, "No Financiados")):
        if not grupos[no_fin]:
            avisos.append(f"El archivo no trae hoja de {etiqueta}.")

    vacia = _normalizar(pd.DataFrame(columns=["folio"]))
    fin, no = (pd.concat(grupos[c], ignore_index=True) if grupos[c] else vacia
               for c in (False, True))
    return Reporte(nombre, _fecha_en_nombre(nombre), fin, no, avisos)


def _normalizar(tabla):
    """Mismas columnas y tipos siempre, vengan o no en el archivo."""
    limpia = pd.DataFrame(index=tabla.index)
    limpia["folio"] = tabla["folio"].map(_folio).astype(object)
    for campo in ("nombre", "agencia", "ejecutivo", "estatus", "comentarios"):
        limpia[campo] = tabla[campo].map(_texto).astype(object) if campo in tabla else ""
    limpia["pdv"] = tabla["pdv"].map(_folio).astype(object) if "pdv" in tabla else ""
    limpia["agencia"] = limpia["agencia"].where(limpia["agencia"] != "", limpia["pdv"])
    for campo in ("fecha_cotizacion", "fecha_pago"):
        limpia[campo] = (pd.to_datetime(tabla[campo], errors="coerce", dayfirst=True)
                         if campo in tabla else pd.NaT)
    for campo in (*DOCS_BURO, *DOCS_CONTRATO):
        limpia[campo] = tabla[campo].map(_recibido).astype(bool) if campo in tabla else False
    return limpia[limpia["folio"] != ""].reset_index(drop=True)


def _recibido(valor):
    """Un 1 = documento en regla. 0 o vacío = falta."""
    if isinstance(valor, str):
        return _clave(valor) in {"1", "10", "si", "x", "ok", "recibido"}
    return bool(pd.notna(valor) and valor == 1)


# =======================================================================
# QUÉ SE ENVÍA DE CADA FOLIO
# =======================================================================
def nombre_cliente(nombre):
    """'PEREZ LOPEZ*ANA' -> 'PEREZ LOPEZ ANA'."""
    return _texto(str(nombre).replace("*", " "))


def _dias(fecha, hoy):
    """Antigüedad en días; None sin fecha o con la fecha centinela 01/01/1900."""
    if pd.isna(fecha) or fecha.year < 2000:
        return None
    return (hoy - fecha.date()).days


def _renglon(fila, tipo, original, copia, dias, grupo, enviar=True, nota=""):
    return {"enviar": enviar, "folio": fila.folio, "nombre": nombre_cliente(fila.nombre),
            "tipo": tipo, "original": list(original), "copia": list(copia), "factura": "",
            "comentario": "", "dias": dias, "grupo": grupo,
            "nota": " · ".join(t for t in (nota, fila.comentarios) if t)}


def _renglon_buro(fila, dias, grupo, enviar=True, nota=""):
    """Buró en original e identificación en copia, solo lo que no se ha recibido."""
    original = [] if fila.BDC else ["BDC"]
    copia = [] if fila.ID else ["ID"]
    if original or copia:
        return _renglon(fila, BURO, original, copia, dias, grupo, enviar, nota)
    return None


def excluidos_por_estatus(reporte, agencia, pdv):
    """{estatus: folios} del PDV que no se proponen por no decir FALTANTE. Se
    muestra en la página: un folio nunca se debe quitar sin decirlo."""
    juntos = pd.concat([reporte.financiados, reporte.no_financiados])
    del_pdv = juntos[(juntos["agencia"] == agencia) & (juntos["pdv"] == pdv)]
    otros = del_pdv[~del_pdv["estatus"].map(_es_pendiente).astype(bool)]
    return otros["estatus"].value_counts().to_dict()


def _es_pendiente(estatus):
    """FALTANTE, o sin estatus si no viene la columna."""
    return not estatus or "faltant" in _clave(estatus)


def expedientes_pendientes(reporte, agencia, pdv, hoy):
    """Renglones propuestos para el acuse de un PDV: primero los burós y luego
    los expedientes, cada grupo del más antiguo al más reciente.

    - No Financiados: buró en original e identificación en copia.
    - Financiados: el expediente completo y, si tampoco se ha recibido el buró,
      además su renglón de buró. Si ya recibieron parte del contrato, solo los
      documentos que siguen faltando.
    """
    def del_pdv(t):
        t = t[(t["agencia"] == agencia) & (t["pdv"] == pdv)]
        return t[t["estatus"].map(_es_pendiente).astype(bool)].drop_duplicates("folio")

    buros, contratos = [], []
    financiados = del_pdv(reporte.financiados)
    for fila in financiados.itertuples(index=False):
        dias = _dias(fila.fecha_pago, hoy)
        buros.append(_renglon_buro(fila, dias, "Financiado"))
        faltan = [d for d in DOCS_CONTRATO if not getattr(fila, d)]
        if len(faltan) == len(DOCS_CONTRATO):
            contratos.append(_renglon(fila, COMPLETO, DOCS_EXPEDIENTE_COMPLETO, [], dias, "Financiado"))
        elif faltan:
            contratos.append(_renglon(fila, COMPLEMENTO, faltan, [], dias, "Financiado"))

    # Un folio recién financiado puede venir en las dos hojas: manda Financiados.
    ya = set(financiados["folio"])
    for fila in del_pdv(reporte.no_financiados).itertuples(index=False):
        if fila.folio in ya:
            continue
        dias = _dias(fila.fecha_cotizacion, hoy)
        # 01/01/1900: registros viejos sin fecha real. Se ven, pero no se
        # proponen para enviar.
        buros.append(_renglon_buro(fila, dias, "No financiado", enviar=dias is not None,
                                   nota="" if dias is not None else "Sin fecha de cotización"))

    def orden(r):
        return (not r["enviar"], -(r["dias"] or 0), r["folio"])
    return sorted(filter(None, buros), key=orden) + sorted(contratos, key=orden)


def folio_factura(factura):
    """'467' o 'cfn000000467' -> 'CFN000000467'. Otro prefijo se respeta."""
    f = re.sub(r"\s+", "", str(factura or "")).upper()
    if f.isdigit():
        return "CFN" + f.zfill(9)
    return f


def comentario_automatico(renglon):
    """El comentario que va en el acuse cuando no se escribe otro."""
    factura = folio_factura(renglon.get("factura"))
    if renglon["tipo"] == BURO:
        return "BURO DE CREDITO"
    if renglon["tipo"] == COMPLETO:
        return "EXPEDIENTE COMPLETO" + (f" / FACTURA {factura}" if factura else "")
    docs = [ETIQUETA_CAMPO.get(d, d).upper()
            + (f" {factura}" if d == "FAC" and factura else "")
            for d in [*renglon["original"], *renglon["copia"]]]
    return "FALTANTE: " + ", ".join(docs) if docs else ""
