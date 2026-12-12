"""db.py · Conector único de datos de Demà, millor.

Toda lectura, escritura y creación de esquema pasa por aquí (SQLAlchemy + DATABASE_URL).
Ningún otro archivo importa sqlalchemy ni drivers de un motor concreto.

Uso por línea de comandos:
    python db.py --init     crea esquema + vistas + seed demo (si está vacío)
    python db.py --reset    borra todo y vuelve a sembrar (demo)
    python db.py --schema   regenera schema.sql (SQL genérico de referencia)
    python db.py --crear-bd crea la base de datos MySQL de DATABASE_URL si no existe (Fase 2)
"""
from __future__ import annotations

import hashlib
import math
import os
import random
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

# Algunos PC con control de aplicaciones bloquean las extensiones compiladas de SQLAlchemy:
# usamos su versión en Python puro (mismo comportamiento, apenas más lenta). Debe ir antes del import.
os.environ.setdefault("DISABLE_SQLALCHEMY_CEXT_RUNTIME", "1")

import pandas as pd
from dotenv import load_dotenv
from sqlalchemy import (
    Column, Date, Float, Index, Integer, MetaData, String, Table, TIMESTAMP, UniqueConstraint,
    create_engine, func, inspect, select, text, delete, insert, update,
)
from sqlalchemy.engine import make_url
from sqlalchemy.schema import CreateIndex, CreateTable

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

URL_DEMO = "sqlite:///dema_millor_demo.db"

# --------------------------------------------------------------------------------------
# Dominios cerrados (se validan en Python: nada de ENUM en la BBDD)
# --------------------------------------------------------------------------------------
PATOLOGIAS = ("EM", "ELA", "OTRA")
SEXOS = ("F", "M", "X")
SITUACIONES_LABORALES = ("cuenta_ajena", "autonomo", "temporal", "desempleo", "incapacidad", "jubilado")
IDIOMAS = ("es", "ca")
DURACIONES = ("no", "lt24", "gt24")
CANALES = ("tactil", "voz")
NIVELES = ("bajo", "medio", "alto")
ESCALAS = ("barthel", "eq5d5l", "alsfrs_r")
RANGO_ESCALA = {"barthel": (0, 100), "eq5d5l": (0, 100), "alsfrs_r": (0, 48)}
ADMINISTRADA_POR = ("paciente", "profesional")
TIPOS_SOLICITUD = ("discapacidad", "dependencia", "revision_grado", "prestacion")
MOTIVOS_SOLICITUD = ("inicial", "empeoramiento", "mejoria")
CATEGORIAS_GASTO = ("fisioterapia", "desplazamientos", "adaptaciones", "cuidados_informales")
UNIDADES = ("sesion", "km", "hora", "unidad")
CIUDADES = {"Barcelona": "Catalunya", "Bilbao": "Pais Vasco", "Madrid": "Madrid", "Sevilla": "Andalucia"}
CCAA = tuple(CIUDADES.values())


def _validar(valor, dominio, campo):
    if valor not in dominio:
        raise ValueError(f"{campo}={valor!r} no válido. Valores permitidos: {dominio}")


def _rango(valor, lo, hi, campo):
    if valor is None:
        return
    if not (lo <= float(valor) <= hi):
        raise ValueError(f"{campo}={valor} fuera de rango [{lo}, {hi}]")


# --------------------------------------------------------------------------------------
# Esquema maestro (tipos portables)
# --------------------------------------------------------------------------------------
metadata = MetaData()

# FLOAT(53) = doble precisión en SQLite, MySQL (DOUBLE), PostgreSQL y SQL Server.
# En MySQL un FLOAT a secas es de 4 bytes y Power BI vería 1017.29998779 en vez de 1017.3.
DOBLE = Float(53)

pacientes = Table(
    "pacientes", metadata,
    Column("id_paciente", Integer, primary_key=True, autoincrement=True),
    Column("alias", String(50), nullable=False),
    Column("patologia", String(10), nullable=False),
    Column("sexo", String(1)),
    Column("ano_nacimiento", Integer),
    Column("ciudad", String(50), nullable=False),
    Column("ccaa", String(40), nullable=False),
    Column("anos_desde_diagnostico", Integer),
    Column("edss_aprox", DOBLE),
    Column("situacion_laboral", String(20)),
    Column("idioma", String(2), default="es"),
    Column("consiente_medico", Integer, nullable=False, default=0),
    Column("consiente_investigacion", Integer, nullable=False, default=0),
    Column("fecha_consentimiento", Date),
    Column("fecha_alta", Date),
)

clima_diario = Table(
    "clima_diario", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("ciudad", String(50), nullable=False),
    Column("fecha", Date, nullable=False),
    Column("temp_max", DOBLE), Column("temp_min", DOBLE), Column("temp_media", DOBLE),
    Column("amplitud_termica_dia", DOBLE),
    Column("sensacion_termica_max", DOBLE),
    Column("humedad_media", DOBLE),
    Column("presion_media", DOBLE),
    Column("horas_luz", DOBLE),
    Column("cambio_temp_24h", DOBLE),
    Column("variabilidad_temp_7d", DOBLE),
    Column("noche_tropical", Integer, default=0),
    Column("fuente", String(20)),
    UniqueConstraint("ciudad", "fecha", name="uq_clima_ciudad_fecha"),
)

registros_diarios = Table(
    "registros_diarios", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("id_paciente", Integer, nullable=False),
    Column("fecha", Date, nullable=False),
    Column("sintomas", Integer), Column("fatiga", Integer),
    Column("horas_sueno", DOBLE), Column("estres", Integer), Column("actividad_fisica", Integer),
    Column("sintoma_duracion", String(4), default="no"),
    Column("duracion_sintoma_h", DOBLE),
    Column("canal", String(10), default="tactil"),
    Column("segundos_registro", DOBLE),
    Column("creado_en", TIMESTAMP),
    UniqueConstraint("id_paciente", "fecha", name="uq_registro_paciente_fecha"),
)

predicciones = Table(
    "predicciones", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("id_paciente", Integer, nullable=False),
    Column("fecha_objetivo", Date, nullable=False),
    Column("fecha_calculo", TIMESTAMP),
    Column("riesgo_pct", DOBLE), Column("nivel_riesgo", String(10)),
    Column("factor_1", String(40)), Column("factor_1_peso", DOBLE),
    Column("factor_2", String(40)), Column("factor_2_peso", DOBLE),
    Column("flag_no_explicado", Integer, default=0),
    Column("modelo_version", String(20)),
)

escalas_funcionales = Table(
    "escalas_funcionales", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("id_paciente", Integer, nullable=False),
    Column("fecha", Date, nullable=False),
    Column("escala", String(12), nullable=False),
    Column("puntuacion", DOBLE, nullable=False),
    Column("detalle", String(255)),
    Column("administrada_por", String(12), default="paciente"),
)

solicitudes_ayuda = Table(
    "solicitudes_ayuda", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("id_paciente", Integer, nullable=False),
    Column("tipo", String(20), nullable=False),
    Column("motivo", String(15), default="inicial"),
    Column("fecha_solicitud", Date, nullable=False),
    Column("fecha_resolucion", Date),
    Column("resultado", String(60)),
    Column("grado", String(20)),
    Column("importe_mensual", DOBLE),
    Column("dias_espera", Integer),
)

gastos_ayudas = Table(
    "gastos_ayudas", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("id_paciente", Integer, nullable=False),
    Column("fecha", Date, nullable=False),
    Column("categoria", String(20), nullable=False),
    Column("concepto", String(120)),
    Column("importe", DOBLE, nullable=False, default=0),
    Column("ayuda_recibida", DOBLE, nullable=False, default=0),
    Column("horas_cuidado_familiar", DOBLE, default=0),
    Column("dias_baja_laboral", Integer, default=0),
)

tarifas_ccaa = Table(
    "tarifas_ccaa", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("ccaa", String(40), nullable=False),
    Column("categoria", String(20), nullable=False),
    Column("concepto", String(120)),
    Column("precio_referencia", DOBLE, nullable=False),
    Column("unidad", String(10)),
    Column("ano", Integer),
    Column("fuente", String(200)),
    Column("ilustrativo", Integer, default=1),
)

# Índices para las uniones de las vistas y los filtros por paciente (portables)
INDICES = [
    Index("ix_pred_paciente_objetivo", predicciones.c.id_paciente, predicciones.c.fecha_objetivo),
    Index("ix_escalas_paciente_fecha", escalas_funcionales.c.id_paciente, escalas_funcionales.c.fecha),
    Index("ix_solicitudes_paciente", solicitudes_ayuda.c.id_paciente, solicitudes_ayuda.c.fecha_solicitud),
    Index("ix_gastos_paciente_fecha", gastos_ayudas.c.id_paciente, gastos_ayudas.c.fecha),
]

TABLAS = [t.name for t in metadata.sorted_tables]

# Vistas con SQL básico (sin funciones de fecha propias de un motor)
VISTAS = {
    "vw_clinica_clima": """
SELECT r.id_paciente, p.patologia, p.ccaa, p.ciudad, r.fecha,
       r.sintomas, r.fatiga, r.horas_sueno, r.estres, r.actividad_fisica, r.sintoma_duracion,
       c.temp_max, c.temp_min, c.temp_media, c.amplitud_termica_dia, c.sensacion_termica_max,
       c.humedad_media, c.presion_media, c.horas_luz, c.cambio_temp_24h, c.variabilidad_temp_7d,
       c.noche_tropical,
       pr.riesgo_pct, pr.nivel_riesgo, pr.factor_1, pr.factor_2, pr.flag_no_explicado
FROM registros_diarios r
JOIN pacientes p ON p.id_paciente = r.id_paciente
LEFT JOIN clima_diario c ON c.ciudad = p.ciudad AND c.fecha = r.fecha
LEFT JOIN predicciones pr ON pr.id = (
    SELECT MAX(p2.id) FROM predicciones p2
    WHERE p2.id_paciente = r.id_paciente AND p2.fecha_objetivo = r.fecha)
WHERE p.consiente_medico = 1
""",
    "vw_coste_oculto": """
SELECT g.id, g.id_paciente, p.patologia, p.ccaa, g.fecha, g.categoria, g.concepto,
       g.importe, g.ayuda_recibida, g.importe - g.ayuda_recibida AS coste_neto,
       g.horas_cuidado_familiar, g.dias_baja_laboral,
       CASE WHEN EXISTS (
           SELECT 1 FROM solicitudes_ayuda s
           WHERE s.id_paciente = g.id_paciente
             AND g.fecha >= s.fecha_solicitud
             AND (s.fecha_resolucion IS NULL OR g.fecha < s.fecha_resolucion)
       ) THEN 1 ELSE 0 END AS en_espera_ayuda
FROM gastos_ayudas g
JOIN pacientes p ON p.id_paciente = g.id_paciente
""",
}

# --------------------------------------------------------------------------------------
# Motor / conexión
# --------------------------------------------------------------------------------------
_engine = None
_url_actual = None


def _normalizar_url(url: str) -> str:
    """Rutas SQLite relativas junto a db.py; en MySQL fuerza charset=utf8mb4 (tildes, ñ, ç, emojis)."""
    if url.startswith("sqlite:///") and not url.startswith("sqlite:////"):
        ruta = url[len("sqlite:///"):]
        if ruta and ruta != ":memory:" and not Path(ruta).is_absolute():
            return f"sqlite:///{(BASE_DIR / ruta).as_posix()}"
    if url.startswith("mysql") and "charset=" not in url:
        return url + ("&" if "?" in url else "?") + "charset=utf8mb4"
    return url


def _crear_engine(url):
    """Acepta una URL en texto (se normaliza) o un objeto URL de SQLAlchemy ya construido."""
    if isinstance(url, str):
        url = _normalizar_url(url)
    extra = {"pool_recycle": 3600} if str(url).startswith("mysql") else {}  # MySQL cierra conexiones inactivas
    return create_engine(url, pool_pre_ping=True, future=True, **extra)


def url_por_defecto() -> str:
    return os.getenv("DATABASE_URL", URL_DEMO)


def origenes_disponibles() -> dict:
    """Orígenes predefinidos que la app puede ofrecer (solo los configurados en .env)."""
    orig = {"sqlite_demo": URL_DEMO}
    if os.getenv("DATABASE_URL_MYSQL"):
        orig["mysql_local"] = os.getenv("DATABASE_URL_MYSQL")
    return orig


def usar(url: str | None = None):
    """Activa un motor. Cachea el engine para no reconectar en cada recarga de Streamlit."""
    global _engine, _url_actual
    url = url or url_por_defecto()
    if _engine is not None and url == _url_actual:
        return _engine
    nuevo = _crear_engine(url)
    if _engine is not None:
        _engine.dispose()
    _engine, _url_actual = nuevo, url
    return _engine


def engine():
    return _engine or usar()


def url_enmascarada(url: str | None = None) -> str:
    try:
        return make_url(_normalizar_url(url or _url_actual or url_por_defecto())).render_as_string(hide_password=True)
    except Exception:
        return "URL no válida"


def info_motor() -> dict:
    e = engine()
    return {"motor": e.dialect.name, "driver": e.dialect.driver, "url": url_enmascarada()}


def probar_conexion(url: str | None = None) -> dict:
    """Prueba una URL (o la actual) sin cambiar el motor activo."""
    e = _crear_engine(url) if url else engine()
    t0 = time.perf_counter()
    try:
        with e.connect() as c:
            c.execute(text("SELECT 1"))
            tablas = inspect(c).get_table_names()
        return {"ok": True, "ms": round((time.perf_counter() - t0) * 1000, 1), "motor": e.dialect.name,
                "tablas": len([t for t in tablas if t in TABLAS]), "error": None}
    except Exception as ex:  # noqa: BLE001  (mostramos el error en la app)
        return {"ok": False, "ms": None, "motor": e.dialect.name, "tablas": 0, "error": str(ex).splitlines()[0][:300]}
    finally:
        if url:
            e.dispose()


def esquema_existe() -> bool:
    nombres = set(inspect(engine()).get_table_names())
    return all(t in nombres for t in TABLAS)


def crear_base_datos(url: str | None = None) -> str | None:
    """MySQL: crea la base de datos de la URL si no existe (utf8mb4). En SQLite no hace falta (devuelve None)."""
    u = make_url(_normalizar_url(url or url_por_defecto()))
    if u.get_backend_name() != "mysql" or not u.database:
        return None
    nombre = u.database
    if not nombre.replace("_", "").isalnum():
        raise ValueError(f"Nombre de base de datos no válido: {nombre!r}")
    servidor = _crear_engine(u._replace(database=None))  # conexión al servidor, sin base de datos
    try:
        with servidor.begin() as c:
            c.execute(text(f"CREATE DATABASE IF NOT EXISTS `{nombre}` "
                           "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"))
    finally:
        servidor.dispose()
    return nombre


def version_servidor() -> str:
    with engine().connect() as c:
        if engine().dialect.name == "sqlite":
            return "SQLite " + c.execute(text("SELECT sqlite_version()")).scalar()
        if engine().dialect.name == "mysql":
            return "MySQL " + c.execute(text("SELECT VERSION()")).scalar()
    return engine().dialect.name


def crear_esquema():
    metadata.create_all(engine())
    for idx in INDICES:  # en una BBDD ya existente create_all no añade índices nuevos a tablas viejas
        idx.create(engine(), checkfirst=True)
    crear_vistas()


def crear_vistas():
    with engine().begin() as c:
        for nombre, sql in VISTAS.items():
            c.execute(text(f"DROP VIEW IF EXISTS {nombre}"))
            c.execute(text(f"CREATE VIEW {nombre} AS {sql}"))


def borrar_todo():
    with engine().begin() as c:
        for nombre in VISTAS:
            c.execute(text(f"DROP VIEW IF EXISTS {nombre}"))
    metadata.drop_all(engine())


def exportar_schema_sql(ruta: Path | str = BASE_DIR / "schema.sql") -> Path:
    """Genera schema.sql en SQL genérico (referencia; el DDL real lo emite SQLAlchemy por motor)."""
    from sqlalchemy.engine.default import DefaultDialect

    dialecto = DefaultDialect()
    lineas = [
        "-- schema.sql · Demà, millor  (GENERADO por `python db.py --schema`; no editar a mano)",
        "-- SQL genérico con tipos portables: INTEGER, VARCHAR, FLOAT(53) (doble precisión; DOUBLE en MySQL), DATE, TIMESTAMP.",
        "-- Las claves 'id' son autoincrementales: db.py emite la sintaxis de cada motor",
        "-- (SQLite: INTEGER PRIMARY KEY · MySQL: AUTO_INCREMENT · PostgreSQL: SERIAL/IDENTITY · SQL Server: IDENTITY).",
        "-- Booleanos = INTEGER 0/1. Dominios cerrados validados en Python (db.py).",
        "",
    ]
    for t in metadata.sorted_tables:
        ddl = str(CreateTable(t).compile(dialect=dialecto)).strip()
        lineas.append(ddl.replace(" FLOAT,", " FLOAT(53),").replace(" FLOAT NOT", " FLOAT(53) NOT").replace(" FLOAT\n", " FLOAT(53)\n") + ";\n")
    for idx in INDICES:
        lineas.append(str(CreateIndex(idx).compile(dialect=dialecto)).strip() + ";")
    lineas.append("")
    for nombre, sql in VISTAS.items():
        lineas.append(f"DROP VIEW IF EXISTS {nombre};")
        lineas.append(f"CREATE VIEW {nombre} AS{sql.rstrip()};\n")
    ruta = Path(ruta)
    ruta.write_text("\n".join(lineas), encoding="utf-8")
    return ruta


# --------------------------------------------------------------------------------------
# Utilidades de lectura
# --------------------------------------------------------------------------------------
def _df(stmt, params=None, fechas=()):
    with engine().connect() as c:
        df = pd.read_sql(stmt, c, params=params)
    for col in fechas:
        if col in df.columns:
            df[col] = pd.to_datetime(df[col]).dt.date
    return df


def _fila(stmt):
    with engine().connect() as c:
        r = c.execute(stmt).mappings().first()
    return dict(r) if r else None


# --------------------------------------------------------------------------------------
# Pacientes y consentimientos
# --------------------------------------------------------------------------------------
def listar_pacientes() -> pd.DataFrame:
    return _df(select(pacientes).order_by(pacientes.c.id_paciente), fechas=("fecha_consentimiento", "fecha_alta"))


def obtener_paciente(id_paciente: int) -> dict | None:
    return _fila(select(pacientes).where(pacientes.c.id_paciente == id_paciente))


def actualizar_consentimientos(id_paciente: int, medico: bool, investigacion: bool):
    with engine().begin() as c:
        c.execute(update(pacientes).where(pacientes.c.id_paciente == id_paciente).values(
            consiente_medico=int(bool(medico)), consiente_investigacion=int(bool(investigacion)),
            fecha_consentimiento=date.today()))


# --------------------------------------------------------------------------------------
# Clima
# --------------------------------------------------------------------------------------
def clima(ciudad: str, desde: date, hasta: date) -> pd.DataFrame:
    stmt = select(clima_diario).where(clima_diario.c.ciudad == ciudad,
                                      clima_diario.c.fecha >= desde, clima_diario.c.fecha <= hasta
                                      ).order_by(clima_diario.c.fecha)
    return _df(stmt, fechas=("fecha",))


def clima_dia(ciudad: str, fecha: date) -> dict | None:
    return _fila(select(clima_diario).where(clima_diario.c.ciudad == ciudad, clima_diario.c.fecha == fecha))


def guardar_clima(filas: list[dict]) -> dict:
    """Upsert portable por (ciudad, fecha), en bloque (sin sintaxis propia de un motor).

    Lee los ids existentes de esas ciudades, inserta las filas nuevas de una vez y actualiza el resto.
    Devuelve {"insertadas": n, "actualizadas": m}.
    """
    if not filas:
        return {"insertadas": 0, "actualizadas": 0}
    vistas = {}
    for f in filas:  # si llega la misma (ciudad, fecha) dos veces, gana la última
        vistas[(f["ciudad"], f["fecha"])] = f
    filas = list(vistas.values())
    ciudades = sorted({f["ciudad"] for f in filas})
    with engine().begin() as c:
        existentes = {}
        for ciu, fe, id_ in c.execute(select(clima_diario.c.ciudad, clima_diario.c.fecha, clima_diario.c.id)
                                      .where(clima_diario.c.ciudad.in_(ciudades))):
            existentes[(ciu, pd.to_datetime(fe).date())] = id_
        nuevas = [f for f in filas if (f["ciudad"], f["fecha"]) not in existentes]
        viejas = [f for f in filas if (f["ciudad"], f["fecha"]) in existentes]
        if nuevas:
            c.execute(insert(clima_diario), nuevas)
        for f in viejas:
            c.execute(update(clima_diario).where(clima_diario.c.id == existentes[(f["ciudad"], f["fecha"])]).values(**f))
    return {"insertadas": len(nuevas), "actualizadas": len(viejas)}


# --------------------------------------------------------------------------------------
# Registros diarios
# --------------------------------------------------------------------------------------
def guardar_registro(r: dict) -> int:
    for campo in ("sintomas", "fatiga", "estres", "actividad_fisica"):
        _rango(r.get(campo), 0, 10, campo)
    _rango(r.get("horas_sueno"), 0, 24, "horas_sueno")
    _validar(r.get("sintoma_duracion", "no"), DURACIONES, "sintoma_duracion")
    _validar(r.get("canal", "tactil"), CANALES, "canal")
    valores = {**r, "creado_en": datetime.now()}
    with engine().begin() as c:
        existe = c.execute(select(registros_diarios.c.id).where(
            registros_diarios.c.id_paciente == r["id_paciente"], registros_diarios.c.fecha == r["fecha"])).scalar()
        if existe:
            c.execute(update(registros_diarios).where(registros_diarios.c.id == existe).values(**valores))
            return existe
        return c.execute(insert(registros_diarios).values(**valores)).inserted_primary_key[0]


def registros(id_paciente: int, desde: date | None = None, hasta: date | None = None) -> pd.DataFrame:
    stmt = select(registros_diarios).where(registros_diarios.c.id_paciente == id_paciente)
    if desde:
        stmt = stmt.where(registros_diarios.c.fecha >= desde)
    if hasta:
        stmt = stmt.where(registros_diarios.c.fecha <= hasta)
    return _df(stmt.order_by(registros_diarios.c.fecha), fechas=("fecha",))


def registros_con_clima(id_paciente: int, desde: date, hasta: date) -> pd.DataFrame:
    p = obtener_paciente(id_paciente)
    reg = registros(id_paciente, desde, hasta)
    cli = clima(p["ciudad"], desde, hasta)
    if reg.empty:
        return reg
    return reg.merge(cli.drop(columns=["id"]), on="fecha", how="left")


# --------------------------------------------------------------------------------------
# Predicciones
# --------------------------------------------------------------------------------------
def guardar_prediccion(p: dict) -> int:
    _validar(p["nivel_riesgo"], NIVELES, "nivel_riesgo")
    with engine().begin() as c:
        return c.execute(insert(predicciones).values(**{**p, "fecha_calculo": datetime.now()})).inserted_primary_key[0]


def predicciones_paciente(id_paciente: int) -> pd.DataFrame:
    stmt = select(predicciones).where(predicciones.c.id_paciente == id_paciente).order_by(predicciones.c.fecha_objetivo)
    return _df(stmt, fechas=("fecha_objetivo",))


# --------------------------------------------------------------------------------------
# Escalas funcionales
# --------------------------------------------------------------------------------------
def guardar_escala(e: dict) -> int:
    _validar(e["escala"], ESCALAS, "escala")
    _rango(e["puntuacion"], *RANGO_ESCALA[e["escala"]], "puntuacion")
    _validar(e.get("administrada_por", "paciente"), ADMINISTRADA_POR, "administrada_por")
    with engine().begin() as c:
        return c.execute(insert(escalas_funcionales).values(**e)).inserted_primary_key[0]


def escalas(id_paciente: int) -> pd.DataFrame:
    stmt = select(escalas_funcionales).where(escalas_funcionales.c.id_paciente == id_paciente
                                             ).order_by(escalas_funcionales.c.fecha, escalas_funcionales.c.id)
    return _df(stmt, fechas=("fecha",))


# --------------------------------------------------------------------------------------
# Coste oculto y ayudas
# --------------------------------------------------------------------------------------
def guardar_gasto(g: dict) -> int:
    _validar(g["categoria"], CATEGORIAS_GASTO, "categoria")
    if float(g.get("importe", 0)) < 0 or float(g.get("ayuda_recibida", 0)) < 0:
        raise ValueError("Importe y ayuda no pueden ser negativos")
    with engine().begin() as c:
        return c.execute(insert(gastos_ayudas).values(**g)).inserted_primary_key[0]


def gastos(id_paciente: int | None = None) -> pd.DataFrame:
    stmt = select(gastos_ayudas)
    if id_paciente is not None:
        stmt = stmt.where(gastos_ayudas.c.id_paciente == id_paciente)
    df = _df(stmt.order_by(gastos_ayudas.c.fecha), fechas=("fecha",))
    if not df.empty:
        df["coste_neto"] = df["importe"] - df["ayuda_recibida"]
    return df


def guardar_solicitud(s: dict) -> int:
    _validar(s["tipo"], TIPOS_SOLICITUD, "tipo")
    _validar(s.get("motivo", "inicial"), MOTIVOS_SOLICITUD, "motivo")
    fs, fr = s["fecha_solicitud"], s.get("fecha_resolucion")
    if fr and fr < fs:
        raise ValueError("La resolución no puede ser anterior a la solicitud")
    s = {**s, "dias_espera": (fr - fs).days if fr else None}
    with engine().begin() as c:
        return c.execute(insert(solicitudes_ayuda).values(**s)).inserted_primary_key[0]


def resolver_solicitud(id_solicitud: int, fecha_resolucion: date, resultado: str = "", grado: str = "",
                       importe_mensual: float | None = None):
    with engine().begin() as c:
        fs = c.execute(select(solicitudes_ayuda.c.fecha_solicitud).where(solicitudes_ayuda.c.id == id_solicitud)).scalar()
        fs = pd.to_datetime(fs).date()
        if fecha_resolucion < fs:
            raise ValueError("La resolución no puede ser anterior a la solicitud")
        c.execute(update(solicitudes_ayuda).where(solicitudes_ayuda.c.id == id_solicitud).values(
            fecha_resolucion=fecha_resolucion, resultado=resultado, grado=grado,
            importe_mensual=importe_mensual, dias_espera=(fecha_resolucion - fs).days))


def solicitudes(id_paciente: int) -> pd.DataFrame:
    stmt = select(solicitudes_ayuda).where(solicitudes_ayuda.c.id_paciente == id_paciente
                                           ).order_by(solicitudes_ayuda.c.fecha_solicitud)
    return _df(stmt, fechas=("fecha_solicitud", "fecha_resolucion"))


def tarifas() -> pd.DataFrame:
    return _df(select(tarifas_ccaa).order_by(tarifas_ccaa.c.ccaa, tarifas_ccaa.c.categoria))


COLUMNAS_TARIFAS = ["ccaa", "categoria", "concepto", "precio_referencia", "unidad", "ano", "fuente", "ilustrativo"]


def reemplazar_tarifas(df: pd.DataFrame) -> int:
    """Sustituye la tabla tarifas_ccaa por el contenido de un Excel/CSV validado."""
    faltan = [c for c in ["ccaa", "categoria", "precio_referencia"] if c not in df.columns]
    if faltan:
        raise ValueError(f"Faltan columnas obligatorias: {faltan}")
    df = df.copy()
    for col in COLUMNAS_TARIFAS:
        if col not in df.columns:
            df[col] = None
    df = df[COLUMNAS_TARIFAS]
    df["ilustrativo"] = df["ilustrativo"].fillna(0).astype(int)
    df["precio_referencia"] = pd.to_numeric(df["precio_referencia"], errors="raise")
    for cat in df["categoria"]:
        _validar(cat, CATEGORIAS_GASTO, "categoria")
    filas = [{k: (None if pd.isna(v) else v) for k, v in r.items()} for r in df.to_dict("records")]
    with engine().begin() as c:
        c.execute(delete(tarifas_ccaa))
        if filas:
            c.execute(insert(tarifas_ccaa), filas)
    return len(filas)


def leer_vista(nombre: str) -> pd.DataFrame:
    if nombre not in VISTAS:
        raise ValueError(f"Vista desconocida: {nombre}")
    return _df(text(f"SELECT * FROM {nombre}"))


def huella_datos() -> tuple:
    """Cambia cuando cambian los datos de entrenamiento (pacientes o registros anteriores a hoy).
    La app la usa como clave de caché del modelo: un registro nuevo de HOY no obliga a reentrenar."""
    with engine().connect() as c:
        n_pac = c.execute(select(func.count()).select_from(pacientes)).scalar()
        n_reg = c.execute(select(func.count()).select_from(registros_diarios)
                          .where(registros_diarios.c.fecha < date.today())).scalar()
    return (int(n_pac), int(n_reg))


def contar_filas() -> dict:
    with engine().connect() as c:
        return {t: c.execute(select(func.count()).select_from(metadata.tables[t])).scalar() for t in TABLAS}


# --------------------------------------------------------------------------------------
# Carga masiva idempotente (la usa cargar_datos.py: se puede re-ejecutar sin duplicar filas)
# --------------------------------------------------------------------------------------
# Clave natural de cada tabla: si ya existe una fila con esa clave, no se vuelve a insertar.
CLAVES_NATURALES = {
    "registros_diarios": ("id_paciente", "fecha"),
    "predicciones": ("id_paciente", "fecha_objetivo", "modelo_version"),
    "escalas_funcionales": ("id_paciente", "fecha", "escala"),
    "solicitudes_ayuda": ("id_paciente", "tipo", "fecha_solicitud"),
    "gastos_ayudas": ("id_paciente", "fecha", "categoria", "concepto"),
}


def _preparar_fila(tabla: str, f: dict) -> dict:
    """Mismas validaciones que las funciones guardar_* (dominios y rangos en Python)."""
    if tabla == "registros_diarios":
        for campo in ("sintomas", "fatiga", "estres", "actividad_fisica"):
            _rango(f.get(campo), 0, 10, campo)
        _rango(f.get("horas_sueno"), 0, 24, "horas_sueno")
        _validar(f.get("sintoma_duracion", "no"), DURACIONES, "sintoma_duracion")
        _validar(f.get("canal", "tactil"), CANALES, "canal")
    elif tabla == "predicciones":
        _validar(f["nivel_riesgo"], NIVELES, "nivel_riesgo")
    elif tabla == "escalas_funcionales":
        _validar(f["escala"], ESCALAS, "escala")
        _rango(f["puntuacion"], *RANGO_ESCALA[f["escala"]], "puntuacion")
        _validar(f.get("administrada_por", "paciente"), ADMINISTRADA_POR, "administrada_por")
    elif tabla == "solicitudes_ayuda":
        _validar(f["tipo"], TIPOS_SOLICITUD, "tipo")
        _validar(f.get("motivo", "inicial"), MOTIVOS_SOLICITUD, "motivo")
        fs, fr = f["fecha_solicitud"], f.get("fecha_resolucion")
        if fr and fr < fs:
            raise ValueError("La resolución no puede ser anterior a la solicitud")
        f = {**f, "dias_espera": (fr - fs).days if fr else None}
    elif tabla == "gastos_ayudas":
        _validar(f["categoria"], CATEGORIAS_GASTO, "categoria")
        if float(f.get("importe", 0)) < 0 or float(f.get("ayuda_recibida", 0)) < 0:
            raise ValueError("Importe y ayuda no pueden ser negativos")
    return f


def _clave(valores) -> tuple:
    """Normaliza una clave natural: las fechas llegan como date, datetime o texto según el motor."""
    out = []
    for v in valores:
        if isinstance(v, datetime):
            v = v.date()
        elif isinstance(v, str) and len(v) == 10 and v[4] == "-" and v[7] == "-":
            v = date.fromisoformat(v)
        out.append(v)
    return tuple(out)


def insertar_faltantes(tabla: str, filas: list[dict]) -> int:
    """Inserta solo las filas cuya clave natural (CLAVES_NATURALES) aún no existe. Devuelve cuántas insertó."""
    if tabla not in CLAVES_NATURALES:
        raise ValueError(f"Tabla sin clave natural definida: {tabla}")
    if not filas:
        return 0
    t = metadata.tables[tabla]
    claves = CLAVES_NATURALES[tabla]
    filas = [_preparar_fila(tabla, f) for f in filas]
    # Todas las filas con las mismas columnas (executemany): lo que falte, con su default o NULL
    columnas = [c.name for c in t.columns if c.name != "id" and any(c.name in f for f in filas)]
    defectos = {c.name: (c.default.arg if c.default is not None and c.default.is_scalar else None) for c in t.columns}
    filas = [{k: f.get(k, defectos[k]) for k in columnas} for f in filas]
    ids = sorted({f["id_paciente"] for f in filas})
    with engine().begin() as c:
        existentes = {_clave(r) for r in c.execute(
            select(*[t.c[k] for k in claves]).where(t.c.id_paciente.in_(ids)))}
        nuevas, vistas = [], set()
        for f in filas:
            k = _clave(f.get(x) for x in claves)
            if k in existentes or k in vistas:
                continue
            vistas.add(k)
            nuevas.append(f)
        for i in range(0, len(nuevas), 1000):
            c.execute(insert(t), nuevas[i:i + 1000])
    return len(nuevas)


def asegurar_paciente(perfil: dict) -> tuple[int, bool]:
    """Devuelve (id_paciente, creado). Clave natural: alias. No pisa los consentimientos que ya existan."""
    _validar(perfil["patologia"], PATOLOGIAS, "patologia")
    _validar(perfil.get("sexo", "X"), SEXOS, "sexo")
    _validar(perfil.get("idioma", "es"), IDIOMAS, "idioma")
    if perfil.get("situacion_laboral"):
        _validar(perfil["situacion_laboral"], SITUACIONES_LABORALES, "situacion_laboral")
    with engine().begin() as c:
        existe = c.execute(select(pacientes.c.id_paciente).where(pacientes.c.alias == perfil["alias"])).scalar()
        if existe:
            return int(existe), False
        return int(c.execute(insert(pacientes).values(**perfil)).inserted_primary_key[0]), True


def resumen_clima(desde: date) -> pd.DataFrame:
    """Por ciudad: días, primera y última fecha, días sin dato y filas con algún nulo desde `desde`."""
    cols = ["temp_max", "temp_min", "temp_media", "sensacion_termica_max", "humedad_media", "presion_media",
            "horas_luz", "cambio_temp_24h", "variabilidad_temp_7d"]
    df = clima_rango(desde)
    if df.empty:
        return df
    out = []
    for ciudad, g in df.groupby("ciudad"):
        esperados = (max(g["fecha"]) - min(g["fecha"])).days + 1
        out.append({"ciudad": ciudad, "dias": len(g), "desde": min(g["fecha"]), "hasta": max(g["fecha"]),
                    "huecos": esperados - len(g), "filas_con_nulos": int(g[cols].isna().any(axis=1).sum()),
                    "fuentes": ", ".join(f"{k}={v}" for k, v in g["fuente"].value_counts().sort_index().items())})
    return pd.DataFrame(out)


def clima_rango(desde: date, hasta: date | None = None) -> pd.DataFrame:
    stmt = select(clima_diario).where(clima_diario.c.fecha >= desde)
    if hasta:
        stmt = stmt.where(clima_diario.c.fecha <= hasta)
    return _df(stmt.order_by(clima_diario.c.ciudad, clima_diario.c.fecha), fechas=("fecha",))


def calidad_vista(nombre: str) -> dict:
    """Filas, columnas y nulos por columna de una vista (comprobación antes de Power BI)."""
    df = leer_vista(nombre)
    nulos = {k: int(v) for k, v in df.isna().sum().items() if v}
    return {"vista": nombre, "filas": len(df), "columnas": len(df.columns), "nulos": nulos, "muestra": df.head(3)}


# --------------------------------------------------------------------------------------
# Exportación seudonimizada para investigación
# --------------------------------------------------------------------------------------
def exportar_anonimizado() -> pd.DataFrame:
    """Solo consiente_investigacion = 1. Sin alias, ciudad ni fechas exactas; edad en tramos de 10 años."""
    sal = os.getenv("ANON_SALT", "cambia-esta-sal")
    pac = listar_pacientes()
    pac = pac[pac["consiente_investigacion"] == 1]
    filas = []
    for _, p in pac.iterrows():
        df = registros_con_clima(int(p["id_paciente"]), date(1900, 1, 1), date(2999, 1, 1))
        if df.empty:
            continue
        primera = min(df["fecha"])
        edad = date.today().year - int(p["ano_nacimiento"]) if pd.notna(p["ano_nacimiento"]) else None
        tramo = f"{edad // 10 * 10}-{edad // 10 * 10 + 9}" if edad is not None else None
        id_seud = hashlib.sha256(f"{sal}:{p['id_paciente']}".encode()).hexdigest()[:12]
        for _, r in df.iterrows():
            filas.append({
                "id_seudonimo": id_seud, "patologia": p["patologia"], "sexo": p["sexo"], "tramo_edad": tramo,
                "ccaa": p["ccaa"], "dia_relativo": (r["fecha"] - primera).days, "mes": r["fecha"].month,
                "sintomas": r["sintomas"], "fatiga": r["fatiga"], "horas_sueno": r["horas_sueno"],
                "estres": r["estres"], "actividad_fisica": r["actividad_fisica"],
                "sintoma_duracion": r["sintoma_duracion"],
                "temp_media": r.get("temp_media"), "cambio_temp_24h": r.get("cambio_temp_24h"),
                "variabilidad_temp_7d": r.get("variabilidad_temp_7d"), "humedad_media": r.get("humedad_media"),
                "presion_media": r.get("presion_media"), "horas_luz": r.get("horas_luz"),
                "noche_tropical": r.get("noche_tropical"),
            })
    return pd.DataFrame(filas)


# --------------------------------------------------------------------------------------
# Seed mínimo de demostración (fechas relativas a hoy, datos SINTÉTICOS)
# --------------------------------------------------------------------------------------
DIAS_SEED = 21

_CLIMA_BASE = {  # (tmax, tmin, humedad, presión, horas de luz) típicos de diciembre
    "Barcelona": (15.0, 8.0, 68, 1017, 9.2),
    "Bilbao": (13.0, 6.5, 80, 1016, 8.9),
    "Madrid": (11.0, 2.0, 72, 1019, 9.2),
    "Sevilla": (17.5, 7.0, 74, 1018, 9.8),
}


def _derivar_clima(filas: list[dict]) -> list[dict]:
    """Calcula amplitud, cambio 24 h, variabilidad 7 d y noche tropical sobre filas ordenadas de UNA ciudad."""
    medias = []
    for i, f in enumerate(filas):
        f["temp_media"] = round((f["temp_max"] + f["temp_min"]) / 2, 1)
        f["amplitud_termica_dia"] = round(f["temp_max"] - f["temp_min"], 1)
        medias.append(f["temp_media"])
        f["cambio_temp_24h"] = round(medias[i] - medias[i - 1], 1) if i else 0.0
        ventana = medias[max(0, i - 6): i + 1]
        m = sum(ventana) / len(ventana)
        f["variabilidad_temp_7d"] = round(math.sqrt(sum((x - m) ** 2 for x in ventana) / len(ventana)), 2)
        f["noche_tropical"] = int(f["temp_min"] > 20)
    return filas


def _seed_clima(hoy: date, rnd: random.Random) -> list[dict]:
    todas = []
    inicio = hoy - timedelta(days=DIAS_SEED + 6)
    for ciudad, (tmax, tmin, hum, pres, luz) in _CLIMA_BASE.items():
        filas = []
        for k in range((hoy + timedelta(days=1) - inicio).days + 1):
            d = inicio + timedelta(days=k)
            dias_a_hoy = (hoy - d).days
            # Bajada brusca hace ~6 días (primeros fríos) que se recupera poco a poco
            frio = -7.0 if dias_a_hoy in (6, 5) else (-4.0 if dias_a_hoy == 4 else (-1.5 if dias_a_hoy == 3 else 0.0))
            # Repunte suave para mañana (cambio de temperatura moderado)
            repunte = 3.5 if dias_a_hoy == -1 else 0.0
            tx = tmax + frio + repunte + rnd.uniform(-1.5, 1.5)
            tn = tmin + frio + repunte * 0.6 + rnd.uniform(-1.2, 1.2)
            filas.append({
                "ciudad": ciudad, "fecha": d, "temp_max": round(tx, 1), "temp_min": round(min(tn, tx - 3), 1),
                "sensacion_termica_max": round(tx - 1.8 + rnd.uniform(-0.8, 0.8), 1),
                "humedad_media": round(hum + rnd.uniform(-8, 8)), "presion_media": round(pres + rnd.uniform(-7, 7), 1),
                "horas_luz": round(luz - 0.01 * k, 2), "fuente": "seed",
            })
        todas += _derivar_clima(filas)
    return todas


_PERFILES = [
    dict(alias="Laia", patologia="EM", sexo="F", ano_nacimiento=1988, ciudad="Barcelona", ccaa="Catalunya",
         anos_desde_diagnostico=6, edss_aprox=2.0, situacion_laboral="cuenta_ajena", idioma="ca",
         consiente_medico=1, consiente_investigacion=1),
    dict(alias="Iñaki", patologia="EM", sexo="M", ano_nacimiento=1974, ciudad="Bilbao", ccaa="Pais Vasco",
         anos_desde_diagnostico=15, edss_aprox=5.5, situacion_laboral="autonomo", idioma="es",
         consiente_medico=1, consiente_investigacion=0),
    dict(alias="Rocío", patologia="ELA", sexo="F", ano_nacimiento=1965, ciudad="Sevilla", ccaa="Andalucia",
         anos_desde_diagnostico=2, edss_aprox=None, situacion_laboral="incapacidad", idioma="es",
         consiente_medico=1, consiente_investigacion=1),
]


def _seed_registros(id_p: int, perfil: int, hoy: date, clima_ciudad: dict, rnd: random.Random) -> list[dict]:
    """Registros sintéticos de los últimos DIAS_SEED días (sin el de hoy, para registrarlo en directo)."""
    base_fatiga = (3, 5, 6)[perfil]
    filas = []
    for k in range(DIAS_SEED, 0, -1):
        d = hoy - timedelta(days=k)
        c = clima_ciudad[d]
        sueno = {0: rnd.choice([7, 7.5, 6.5, 8, 5.5]), 1: rnd.choice([5, 8.5, 6, 9, 4.5, 7]),
                 2: rnd.choice([6, 6.5, 7, 5.5])}[perfil]
        estres = min(10, max(0, int(rnd.gauss((4, 5, 4)[perfil], 1.8))))
        actividad = min(10, max(0, int(rnd.gauss((5, 4, 2)[perfil], 1.7))))
        efecto = 0.0
        efecto += 2.0 if abs(c["cambio_temp_24h"]) >= 5 else 0
        efecto += 1.5 if c["temp_min"] <= 3 and perfil == 1 else 0
        efecto += 1.5 if sueno < 6 else 0
        efecto += 1.0 if estres >= 7 else 0
        efecto += 1.0 if actividad >= 8 else 0
        progresion = 0.05 * (DIAS_SEED - k) if perfil == 2 else 0
        fatiga = base_fatiga + efecto + progresion + rnd.uniform(-1, 1)
        sintomas = fatiga - 1 + rnd.uniform(-1, 1)
        # Un día de empeoramiento SIN desencadenantes (para ilustrar el aviso "no explicado")
        if perfil == 0 and k == 9:
            sueno, estres, actividad, fatiga, sintomas = 7.5, 3, 4, 9, 8.5
        dur = "gt24" if (perfil == 0 and k == 9) else ("lt24" if fatiga >= 7 else "no")
        filas.append(dict(
            id_paciente=id_p, fecha=d, sintomas=int(min(10, max(0, round(sintomas)))),
            fatiga=int(min(10, max(0, round(fatiga)))), horas_sueno=sueno, estres=estres,
            actividad_fisica=actividad, sintoma_duracion=dur, duracion_sintoma_h=30.0 if dur == "gt24" else None,
            canal="voz" if perfil == 2 else "tactil", segundos_registro=round(rnd.uniform(12, 28), 1),
            creado_en=datetime.combine(d, datetime.min.time()) + timedelta(hours=21)))
    return filas


def sembrar_demo(forzar: bool = False) -> bool:
    """Crea esquema y datos de ejemplo si la BBDD está vacía (o siempre, con forzar=True)."""
    import riesgo  # lógica pura, sin acceso a BBDD

    if forzar:
        borrar_todo()
    crear_esquema()
    if contar_filas()["pacientes"] > 0:
        return False
    rnd = random.Random(42)
    hoy = date.today()
    filas_clima = _seed_clima(hoy, rnd)
    guardar_clima(filas_clima)
    por_ciudad = {}
    for f in filas_clima:
        por_ciudad.setdefault(f["ciudad"], {})[f["fecha"]] = f

    with engine().begin() as c:
        ids = []
        for p in _PERFILES:
            res = c.execute(insert(pacientes).values(**p, fecha_consentimiento=hoy - timedelta(days=60),
                                                     fecha_alta=hoy - timedelta(days=60)))
            ids.append(res.inserted_primary_key[0])

    for i, id_p in enumerate(ids):
        ciudad = _PERFILES[i]["ciudad"]
        regs = _seed_registros(id_p, i, hoy, por_ciudad[ciudad], rnd)
        with engine().begin() as c:
            c.execute(insert(registros_diarios), regs)
        # Predicciones históricas (T+1) con la regla provisional
        for j, r in enumerate(regs):
            objetivo = r["fecha"] + timedelta(days=1)
            if objetivo >= hoy:
                continue
            res = riesgo.calcular(r, regs[max(0, j - 6): j + 1], por_ciudad[ciudad][r["fecha"]],
                                  por_ciudad[ciudad][objetivo])
            guardar_prediccion(riesgo.a_fila(res, id_p, objetivo))

    iL, iI, iR = ids
    for e in [
        dict(id_paciente=iL, fecha=hoy - timedelta(days=20), escala="barthel", puntuacion=100),
        dict(id_paciente=iL, fecha=hoy - timedelta(days=20), escala="eq5d5l", puntuacion=75, detalle="11221"),
        dict(id_paciente=iL, fecha=hoy - timedelta(days=2), escala="barthel", puntuacion=100),
        dict(id_paciente=iL, fecha=hoy - timedelta(days=2), escala="eq5d5l", puntuacion=70, detalle="11222"),
        dict(id_paciente=iI, fecha=hoy - timedelta(days=20), escala="barthel", puntuacion=85),
        dict(id_paciente=iI, fecha=hoy - timedelta(days=3), escala="barthel", puntuacion=70, administrada_por="profesional"),
        dict(id_paciente=iI, fecha=hoy - timedelta(days=3), escala="eq5d5l", puntuacion=50, detalle="32332"),
        dict(id_paciente=iR, fecha=hoy - timedelta(days=20), escala="alsfrs_r", puntuacion=38),
        dict(id_paciente=iR, fecha=hoy - timedelta(days=1), escala="alsfrs_r", puntuacion=34),
        dict(id_paciente=iR, fecha=hoy - timedelta(days=20), escala="barthel", puntuacion=70),
        dict(id_paciente=iR, fecha=hoy - timedelta(days=1), escala="barthel", puntuacion=60),
    ]:
        guardar_escala(e)

    guardar_solicitud(dict(id_paciente=iL, tipo="discapacidad", motivo="inicial", fecha_solicitud=hoy - timedelta(days=300),
                           fecha_resolucion=hoy - timedelta(days=40), resultado="reconocida", grado="33%"))
    guardar_solicitud(dict(id_paciente=iI, tipo="dependencia", motivo="inicial", fecha_solicitud=hoy - timedelta(days=400),
                           fecha_resolucion=hoy - timedelta(days=120), resultado="concedida", grado="Grado I",
                           importe_mensual=180.0))
    guardar_solicitud(dict(id_paciente=iR, tipo="dependencia", motivo="inicial", fecha_solicitud=hoy - timedelta(days=150)))

    gastos_seed = []
    for mes in range(5, -1, -1):
        d = hoy - timedelta(days=30 * mes + 3)
        gastos_seed += [
            dict(id_paciente=iL, fecha=d, categoria="fisioterapia", concepto="4 sesiones", importe=160, ayuda_recibida=0),
            dict(id_paciente=iL, fecha=d, categoria="desplazamientos", concepto="Taxi a rehabilitación", importe=45, ayuda_recibida=0,
                 dias_baja_laboral=1 if mes % 2 == 0 else 0),
            dict(id_paciente=iI, fecha=d, categoria="fisioterapia", concepto="8 sesiones", importe=336, ayuda_recibida=80),
            dict(id_paciente=iI, fecha=d, categoria="cuidados_informales", concepto="Ayuda de su pareja", importe=0,
                 ayuda_recibida=0, horas_cuidado_familiar=40 + 5 * (5 - mes)),
            dict(id_paciente=iI, fecha=d, categoria="desplazamientos", concepto="Gasolina hospital", importe=60,
                 ayuda_recibida=0, dias_baja_laboral=3 if mes < 2 else 1),
            dict(id_paciente=iR, fecha=d, categoria="cuidados_informales", concepto="Cuidado de su hija", importe=0,
                 ayuda_recibida=0, horas_cuidado_familiar=90 + 15 * (5 - mes)),
            dict(id_paciente=iR, fecha=d, categoria="fisioterapia", concepto="Fisioterapia respiratoria", importe=256,
                 ayuda_recibida=0),
        ]
    gastos_seed += [
        dict(id_paciente=iI, fecha=hoy - timedelta(days=50), categoria="adaptaciones", concepto="Agarraderas baño + caminador",
             importe=420, ayuda_recibida=0),
        dict(id_paciente=iR, fecha=hoy - timedelta(days=100), categoria="adaptaciones", concepto="Silla de ruedas ligera",
             importe=1850, ayuda_recibida=600),
        dict(id_paciente=iR, fecha=hoy - timedelta(days=20), categoria="adaptaciones", concepto="Comunicador por voz",
             importe=390, ayuda_recibida=0),
    ]
    with engine().begin() as c:
        c.execute(insert(gastos_ayudas), gastos_seed)

    # Tarifas ILUSTRATIVAS (no hay fuente oficial en docs/): se sustituyen subiendo tarifas_ccaa.xlsx
    precios = {
        "Catalunya": (42, 0.26, 120, 15.5), "Pais Vasco": (44, 0.26, 125, 16.5),
        "Madrid": (40, 0.26, 115, 14.5), "Andalucia": (32, 0.26, 105, 11.5),
    }
    filas_t = []
    for ccaa, (fisio, km, adapt, hora) in precios.items():
        filas_t += [
            dict(ccaa=ccaa, categoria="fisioterapia", concepto="Sesión de fisioterapia privada", precio_referencia=fisio, unidad="sesion"),
            dict(ccaa=ccaa, categoria="desplazamientos", concepto="Coste por km en vehículo propio", precio_referencia=km, unidad="km"),
            dict(ccaa=ccaa, categoria="adaptaciones", concepto="Kit básico de agarraderas de baño", precio_referencia=adapt, unidad="unidad"),
            dict(ccaa=ccaa, categoria="cuidados_informales", concepto="Hora de cuidado profesional a domicilio", precio_referencia=hora, unidad="hora"),
        ]
    for f in filas_t:
        f.update(ano=hoy.year, fuente="Ilustrativo · pendiente de fuente oficial", ilustrativo=1)
    with engine().begin() as c:
        c.execute(insert(tarifas_ccaa), filas_t)
    return True


if __name__ == "__main__":
    if "--crear-bd" in sys.argv:
        nombre = crear_base_datos()
        print(f"Base de datos lista: {nombre}" if nombre else "No es MySQL: no hace falta crear la base de datos.")
        sys.exit(0)
    usar()
    if "--reset" in sys.argv:
        sembrar_demo(forzar=True)
        print("BBDD reiniciada con el seed demo:", contar_filas())
    elif "--schema" in sys.argv:
        print("Generado:", exportar_schema_sql())
    else:
        creado = sembrar_demo()
        print(("Seed demo creado: " if creado else "La BBDD ya tenía datos: ") + str(contar_filas()))
        print("Motor:", info_motor())
