"""app.py · Demà, millor (Streamlit). Todo acceso a datos pasa por db.py.

Lanzar:  streamlit run app.py
"""
from __future__ import annotations

import hashlib
import html
import io
import os
import time
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

import alertas
import db
import modelo
import referencias as ref
import riesgo  # solo para los disparadores descriptivos del histórico (Consulta)
import voz
from i18n import T as T_CLAVES, idioma, set_idioma, t

import importlib  # noqa: E402
import inspect  # noqa: E402

if "sin_voz" not in inspect.signature(voz.leer).parameters:
    # Streamlit puede conservar en memoria un voz.py anterior: se recarga para usar el del disco
    voz = importlib.reload(voz)

st.set_page_config(page_title="Demà, millor", page_icon="🌤️", layout="wide")
ss = st.session_state
ss.setdefault("db_url", db.url_por_defecto())
ss.setdefault("lang", "es")
ss.setdefault("accesible", False)
ss.setdefault("seccion", "hoy")

db.usar(ss.db_url)



@st.cache_resource(show_spinner=False)
def _entrenar_modelos(clave_motor: str, huella: tuple):
    """Modelos personales (modelo.py) cacheados por motor activo + huella de datos: al cambiar de
    MySQL a SQLite (o recargar datos) se entrenan de nuevo y nunca se sirve un modelo obsoleto."""
    return modelo.entrenar_todos()


def modelos_activos() -> dict:
    try:
        clave = hashlib.sha256(ss.db_url.encode()).hexdigest()[:16]  # la URL (con contraseña) no se guarda en claro
        return _entrenar_modelos(clave, db.huella_datos())
    except Exception:  # noqa: BLE001  (sin esquema o sin conexión: modelo.calcular cae a la regla)
        return {}


COLOR_NIVEL = {"bajo": "#15803D", "medio": "#A16207", "alto": "#C2410C"}  # el rojo se reserva para > 24 h
CAMPOS_REGISTRO = ("sintomas", "fatiga", "horas_sueno", "estres", "actividad_fisica")
DEFECTOS = {"sintomas": 3, "fatiga": 3, "horas_sueno": 7.0, "estres": 3, "actividad_fisica": 4}

# ------------------------------------------------------------------ barra lateral
with st.sidebar:
    st.radio(t("idioma"), ["es", "ca"], key="lang", horizontal=True,
             format_func=lambda x: "Español" if x == "es" else "Català")
    set_idioma(ss.lang)
    st.toggle(t("modo_accesible"), key="accesible")

CSS_BASE = """
<style>
.tarjeta-riesgo{border-radius:1rem;padding:1.2rem 1.4rem;color:#fff;margin:.5rem 0 1rem}
.tarjeta-riesgo .pct{font-size:3.2rem;font-weight:800;line-height:1}
.tarjeta-riesgo .niv{font-size:1.4rem;font-weight:700}
.chip{display:inline-block;padding:.25rem .7rem;border-radius:1rem;background:#e8effd;color:#1e4fb8;margin:.15rem;font-weight:600}
/* Tarjetas: contenedores con borde, métricas y desplegables con esquinas de 16 px */
[data-testid="stVerticalBlockBorderWrapper"],[data-testid="stExpander"] details{border-radius:16px}
[data-testid="stMetric"]{background:#fff;border:1px solid #e3e9f2;border-radius:16px;padding:.7rem .9rem}
/* Navegación lateral: botones alineados a la izquierda */
.st-key-nav button{justify-content:flex-start;text-align:left}
.st-key-nav button p{font-size:1rem}
/* Fase 2: alertas de mañana, insignias, factores y calendario de racha */
.alerta{border-radius:16px;padding:1rem 1.2rem;margin:.6rem 0;border-left:8px solid;background:#fff}
.alerta .alerta-tit{font-weight:800;font-size:1.15rem;margin-bottom:.3rem}
.alerta .alerta-sub{font-weight:700;margin-top:.5rem}
.alerta ul{margin:.2rem 0 0 1.1rem}
.alerta-verde{background:#ECFDF5;border-color:#16A34A;color:#14532D}
.alerta-amarilla{background:#FFFBEB;border-color:#D97706;color:#78350F}
.alerta-alta{background:#FED7AA;border-color:#C2410C;color:#7C2D12;font-weight:700}
.alerta-roja{background:#FEF2F2;border-color:#DC2626;color:#7F1D1D}
.alerta-accion{margin-top:.6rem;font-weight:800;font-size:1.1rem}
.chip-sube{background:#FFEDD5;color:#9A3412}
.chip-ayuda{background:#DCFCE7;color:#166534}
.badge{display:inline-block;padding:.3rem .7rem;border-radius:999px;margin:.15rem;font-size:.95rem}
.badge-ok{background:#DCFCE7;color:#166534}.badge-warn{background:#FEF3C7;color:#92400E}
.badge-alto{background:#FEE2E2;color:#9F1239}.badge-info{background:#DBEAFE;color:#1E40AF}
.cal{display:grid;grid-template-columns:repeat(7,1fr);gap:.35rem;margin:.4rem 0}
.dia-cab{text-align:center;font-size:.8rem;font-weight:700;color:#475569}
.dia{display:flex;flex-direction:column;align-items:center;justify-content:center;border-radius:10px;min-height:2.6rem;
 font-size:.85rem;border:2px solid transparent;font-style:normal}
.dia b{font-size:.9rem;line-height:1}
.dia-sin{background:#E5E7EB;color:#374151}.dia-verde{background:#BBF7D0;color:#14532D}
.dia-ambar{background:#FDE68A;color:#78350F}.dia-rojo{background:#FCA5A5;color:#7F1D1D}
.dia-futuro{background:#F8FAFC;color:#94A3B8}.dia-vacio{background:transparent}
.dia-hoy{border-color:#2563EB !important}
.leyenda{display:flex;flex-wrap:wrap;gap:.6rem;font-size:.85rem}
.leyenda i.dia{display:inline-flex;min-height:1.4rem;width:1.6rem;vertical-align:middle}
/* Fase 3: tarjetas de dato (desencadenante, escalas estables) */
.tarjeta-dato{background:#fff;border:1px solid #e3e9f2;border-radius:16px;padding:.9rem 1.1rem;margin:.4rem 0 .8rem}
.tarjeta-dato .td-etq{font-size:.9rem;color:#475569;font-weight:600}
.tarjeta-dato .td-valor{font-size:1.5rem;font-weight:800;color:#1F2937;line-height:1.25;margin:.15rem 0}
.tarjeta-dato .td-detalle{font-size:.9rem;color:#475569}
.tarjeta-dato.destacada{border-left:8px solid #7C3AED;background:#F5F3FF}
.tarjeta-dato.estable{border-left:8px solid #16A34A;background:#F0FDF4}
.tarjeta-dato.estable .td-valor{color:#14532D}
</style>"""
CSS_ACCESIBLE = """
<style>
html{font-size:125%}
.stApp,[data-testid="stSidebar"],[data-testid="stHeader"]{background:#000 !important}
.stApp p,.stApp label,.stApp span,.stApp li,.stApp td,.stApp th,.stApp div[data-testid="stMarkdownContainer"],
.stApp [data-testid="stMetricValue"],.stApp [data-testid="stMetricLabel"],.stApp [data-testid="stCaptionContainer"]{color:#fff !important}
.stApp h1,.stApp h2,.stApp h3,.stApp h4{color:#ffd400 !important}
.stButton button,.stFormSubmitButton button,.stDownloadButton button{background:#ffd400 !important;border:3px solid #fff !important;min-height:3.2rem;font-size:1.2rem !important}
.stButton button *,.stFormSubmitButton button *,.stDownloadButton button *{color:#000 !important;font-weight:800}
[data-baseweb="select"]>div,.stApp input,.stApp textarea{background:#111 !important;color:#fff !important;border:2px solid #fff !important}
.stApp *:focus-visible{outline:4px solid #ffd400 !important;outline-offset:2px}
[data-testid="stSlider"] [role="slider"]{width:1.6rem !important;height:1.6rem !important}
[data-testid="stMetric"],[data-testid="stExpander"] details,[data-testid="stVerticalBlockBorderWrapper"]{background:#0B0F19 !important;border:2px solid #fff !important}
.stApp [data-testid="stMetricDelta"],.stApp [data-testid="stMetricDelta"] *{color:#ffd400 !important;fill:#ffd400 !important}
.stApp details summary,.stApp details summary *{color:#ffd400 !important}
.st-key-nav [data-testid="stBaseButton-secondary"]{background:#000 !important;border:3px solid #ffd400 !important}
.st-key-nav [data-testid="stBaseButton-secondary"] *{color:#ffd400 !important}
.st-key-nav [data-testid="stBaseButton-primary"]{background:#ffd400 !important;border:4px solid #fff !important}
[data-testid="stAlertContainer"]{background:#0B0F19 !important;border:2px solid #fff !important}
/* Criterio único AAA (≥ 7:1): fondo oscuro #0B0F19, borde amarillo grueso y texto blanco o amarillo claro */
.stApp .tarjeta-riesgo{background:#0B0F19 !important;border:4px solid #ffd400 !important}
.stApp .tarjeta-riesgo,.stApp .tarjeta-riesgo *{color:#fff !important}
.stApp .tarjeta-riesgo .pct{color:#ffd400 !important}
.stApp .tarjeta-riesgo.nivel-bajo{border-color:#4ade80 !important}.stApp .tarjeta-riesgo.nivel-alto{border-color:#fb923c !important}
.stApp .alerta{background:#0B0F19 !important;border:3px solid #ffd400 !important;border-left-width:12px !important}
.stApp .alerta,.stApp .alerta *{color:#fff !important}
.stApp .alerta .alerta-tit{color:#ffd400 !important}
.stApp .alerta-verde{border-left-color:#4ade80 !important}.stApp .alerta-alta{border-left-color:#fb923c !important}
.stApp .alerta-roja{border-color:#ff6b6b !important}
.stApp .alerta-roja .alerta-tit,.stApp .alerta-roja .alerta-accion{color:#ffb3b3 !important}
.stApp .chip,.stApp .badge{background:#0B0F19 !important;border:3px solid #ffd400 !important}
.stApp .chip,.stApp .chip *,.stApp .badge,.stApp .badge *{color:#fff !important}
.stApp .chip-ayuda{border-color:#4ade80 !important}
.stApp .dia{border:2px solid #fff !important;background:#0B0F19 !important}
.stApp .dia,.stApp .dia *,[data-testid="stDialog"] [role="dialog"] .dia,[data-testid="stDialog"] [role="dialog"] .dia *{color:#fff !important}
.stApp .dia-verde,[data-testid="stDialog"] [role="dialog"] .dia-verde{background:#14532d !important}
.stApp .dia-ambar,[data-testid="stDialog"] [role="dialog"] .dia-ambar{background:#78350f !important}
.stApp .dia-rojo,[data-testid="stDialog"] [role="dialog"] .dia-rojo{background:#7f1d1d !important}
.stApp .dia-hoy,[data-testid="stDialog"] [role="dialog"] .dia-hoy{outline:4px solid #ffd400 !important}
.stApp .dia-cab{color:#ffd400 !important}
/* Calendario mensual (@st.dialog) y listas desplegables, que se pintan fuera del contenedor principal */
[data-testid="stDialog"] [role="dialog"]{background:#0B0F19 !important;border:3px solid #ffd400 !important}
[data-testid="stDialog"] [role="dialog"] *{color:#fff !important}
[data-testid="stDialog"] [role="dialog"] h1,[data-testid="stDialog"] [role="dialog"] h2,[data-testid="stDialog"] [role="dialog"] h3,[data-testid="stDialog"] [role="dialog"] .dia-cab{color:#ffd400 !important}
[data-testid="stDialog"] [data-baseweb="select"]>div,[data-testid="stDialog"] [data-baseweb="select"] *{background:#111 !important;color:#fff !important}
[data-testid="stDialog"] [data-baseweb="select"]>div{border:2px solid #fff !important}
[data-testid="stDialog"] .dia{border:2px solid #fff !important;background:#0B0F19 !important}
[data-testid="stSelectbox"] *:not(svg):not(path){background-color:#111 !important;color:#fff !important}
[data-baseweb="popover"] ul,[data-baseweb="popover"] li,[data-baseweb="popover"] div,
[role="listbox"],[role="listbox"] *{background-color:#0B0F19 !important;color:#fff !important}
[role="option"][aria-selected="true"],[data-baseweb="popover"] li[aria-selected="true"]{outline:3px solid #ffd400 !important}
.stApp .dia-vacio,[data-testid="stDialog"] .dia-vacio{border-color:transparent !important;background:transparent !important}
/* Fase 3: tarjetas de dato, píldoras y gráficos */
.stApp .tarjeta-dato{background:#0B0F19 !important;border:3px solid #ffd400 !important;border-left-width:12px !important}
.stApp .tarjeta-dato,.stApp .tarjeta-dato *{color:#fff !important}
.stApp .tarjeta-dato .td-valor{color:#ffd400 !important}
.stApp .tarjeta-dato.estable{border-left-color:#4ade80 !important}
.stApp [data-testid="stButtonGroup"] button{background:#000 !important;border:3px solid #ffd400 !important;min-height:2.8rem}
.stApp [data-testid="stButtonGroup"] button *{color:#ffd400 !important;font-weight:800;font-size:1.05rem}
.stApp [data-testid="stButtonGroup"] button[kind$="Active"],.stApp [data-testid="stButtonGroup"] button[aria-checked="true"],
.stApp [data-testid="stButtonGroup"] button[data-selected="true"]{background:#ffd400 !important;border-color:#fff !important}
.stApp [data-testid="stButtonGroup"] button[kind$="Active"] *,.stApp [data-testid="stButtonGroup"] button[aria-checked="true"] *,
.stApp [data-testid="stButtonGroup"] button[data-selected="true"] *{color:#000 !important}
.stApp [data-testid="stPlotlyChart"]{outline:2px solid #fff;outline-offset:2px;border-radius:12px;background:#0B0F19}
</style>"""
st.markdown(CSS_BASE + (CSS_ACCESIBLE if ss.accesible else ""), unsafe_allow_html=True)


def nombre_factor(codigo):
    return nombre_limpio(codigo, "f_")


def texto_nivel(n):
    return t(f"nivel_{n}")


def fmt_eur(x):
    """Totales en euros, sin decimales y con punto de miles: 1.234 €."""
    return f"{x:,.0f} €".replace(",", ".")


def fmt_eur2(x):
    """Tarifas unitarias con 2 decimales y coma decimal: 1.234,50 €."""
    return f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") + " €"


def fmt_num(x, dec=None, signo=False):
    """Número con coma decimal (7,5) para ES/CA. dec=None quita ceros sobrantes."""
    if dec is None:
        txt = f"{x:+g}" if signo else f"{x:g}"
    else:
        txt = f"{x:+.{dec}f}" if signo else f"{x:.{dec}f}"
    return txt.replace(".", ",")


def nombre_ccaa(codigo):
    """Nombre visible de la comunidad (con tildes); la BBDD conserva su valor original."""
    return t(f"ccaa_{codigo}") if f"ccaa_{codigo}" in T_CLAVES else str(codigo)


def nombre_limpio(codigo, prefijo=""):
    """Traduce un código; si no hay traducción, nunca muestra guiones bajos."""
    clave = f"{prefijo}{codigo}"
    if clave in T_CLAVES:
        return t(clave)
    txt = str(codigo).replace("_", " ").strip()
    return txt[:1].upper() + txt[1:]


def fmt_fecha(d):
    return pd.to_datetime(d).strftime("%d/%m/%Y")


# ------------------------------------------------------------------ comprobación de esquema
@st.cache_resource(show_spinner=False)
def _autocargar_demo(url: str) -> bool:
    """SQLite vacía (p. ej. recién desplegada): crea el esquema y los datos sintéticos de demo, una vez por proceso.
    Nunca se llama con otro motor y, si ya hay pacientes, no toca nada."""
    try:
        if db.esquema_existe() and not db.listar_pacientes().empty:
            return False
        return db.sembrar_demo()
    except Exception:  # noqa: BLE001  (se mantiene el aviso de siempre: «La base de datos está vacía…»)
        return False


if ss.db_url.startswith("sqlite"):
    _autocargar_demo(ss.db_url)
try:
    hay_esquema = db.esquema_existe()
except Exception as ex:  # noqa: BLE001
    hay_esquema = False
    # MySQL es la conexión por defecto; si no responde, respaldo silencioso a la SQLite de demo (solo lectura aquí)
    demo = Path(db.URL_DEMO[len("sqlite:///"):])
    if ss.db_url != db.URL_DEMO and demo.exists():
        try:
            db.usar(db.URL_DEMO)
            hay_esquema = db.esquema_existe()
            ss["db_url"] = db.URL_DEMO
        except Exception:  # noqa: BLE001
            hay_esquema = False
    if not hay_esquema:
        st.sidebar.error(t("con_error", e=str(ex).splitlines()[0][:200]))

SECCIONES = ["hoy", "consulta", "coste", "privacidad", "conector"]  # el Conector siempre es el último
ICONO_SECCION = {"hoy": "☀️", "consulta": "🩺", "coste": "💶", "privacidad": "🔒", "conector": "🔌"}
if not hay_esquema:
    ss["seccion"] = "conector"
elif ss.get("seccion") not in SECCIONES:
    ss["seccion"] = "hoy"


def _ir_a(destino: str):
    ss["seccion"] = destino


with st.sidebar:
    # Navegación con botones (antes radio). El estado vive en ss["seccion"] con los mismos valores de siempre.
    st.markdown(f"**{t('seccion')}**")
    with st.container(key="nav"):
        for s_ in (SECCIONES if hay_esquema else ["conector"]):
            activa = ss["seccion"] == s_
            st.button(f"{ICONO_SECCION[s_]}  {t(f'sec_{s_}')}", key=f"nav_{s_}", width="stretch",
                      type="primary" if activa else "secondary", on_click=_ir_a, args=(s_,),
                      help=t("seccion_actual") if activa else None)
    seccion = ss["seccion"]
    paciente = None
    if hay_esquema:
        pac = db.listar_pacientes()
        if not pac.empty:
            opciones = pac["id_paciente"].tolist()
            etiquetas = {r.id_paciente: f"{r.alias} · {r.patologia} · {r.ciudad}" for r in pac.itertuples()}
            id_sel = st.selectbox(t("paciente"), opciones, format_func=lambda i: etiquetas[i], key="id_paciente")
            paciente = db.obtener_paciente(id_sel)
    st.info(t("no_diagnostica"), icon="ℹ️")  # aviso de seguridad: siempre visible
    with st.expander("⚙️ " + t("ajustes_demo"), expanded=ss.get("modo_clima", "real") != "real"):
        if hay_esquema:
            modo_clima = st.radio(t("demo_clima"), ["real", "tropical", "frio"], key="modo_clima",
                                  format_func=lambda m: t({"real": "clima_real", "tropical": "clima_tropical", "frio": "clima_frio"}[m]))
        else:
            modo_clima = "real"
        _m = modelos_activos().get(int(paciente["id_paciente"])) if paciente else None
        st.caption(f"{db.info_motor()['motor']} · {_m.version if _m else riesgo.MODELO_VERSION}")
    with st.expander("📚 " + t("datos_titulo")):
        st.markdown(t("datos_texto"))
    with st.expander("📈 " + t("riesgo_info_titulo")):
        st.markdown(t("riesgo_info_texto"))

st.title(t("app_titulo"))
st.caption(t("app_lema"))
if not hay_esquema:
    st.warning(t("sin_esquema"))


# ------------------------------------------------------------------ utilidades de predicción
def contexto_prediccion(p, registro_hoy, modo):
    hoy = date.today()
    hist = db.registros(p["id_paciente"], hoy - timedelta(days=6), hoy).to_dict("records")
    if registro_hoy and not any(h["fecha"] == registro_hoy["fecha"] for h in hist):
        hist.append(registro_hoy)
    hist = [registro_hoy if h["fecha"] == registro_hoy["fecha"] else h for h in hist]
    clima_hoy = db.clima_dia(p["ciudad"], hoy)
    clima_man = db.clima_dia(p["ciudad"], hoy + timedelta(days=1)) or clima_hoy
    if modo != "real":
        clima_man = modelo.escenario(modo, clima_hoy)
    return modelo.calcular(modelos_activos(), p["id_paciente"], registro_hoy, hist, clima_hoy, clima_man), clima_man


def protectores(reg, hist, clima_man, factores):
    """Factores que juegan a favor (descriptivos, no salen del modelo)."""
    out = []
    sueno = reg.get("horas_sueno")
    if sueno is not None and sueno >= 7:
        out.append(t("p_sueno_bueno", h=fmt_num(sueno)))
    if reg.get("estres") is not None and reg["estres"] <= 3:
        out.append(t("p_estres_bajo"))
    act = reg.get("actividad_fisica")
    if act is not None and 3 <= act <= 6:
        out.append(t("p_actividad_moderada"))
    if max(reg.get("sintomas") or 0, reg.get("fatiga") or 0) <= 3:
        out.append(t("p_sintomas_bajos"))
    if clima_man and not alertas.avisos_meteo(clima_man, factores):  # «tiempo estable» solo sin avisos
        out.append(t("p_clima_suave"))
    return out


def _media(hist, campo, fecha_hoy):
    v = [h[campo] for h in hist if h.get("fecha") != fecha_hoy and h.get(campo) is not None]
    return sum(v) / len(v) if v else None


def alerta_html(clase, titulo, mensaje, consejos=(), rol="status", extra=""):
    lis = "".join(f"<li>{html.escape(c)}</li>" for c in consejos)
    return (f"<div class='alerta {clase}' role='{rol}'><div class='alerta-tit'>{html.escape(titulo)}</div>"
            f"<div>{html.escape(mensaje)}</div>{extra}"
            + (f"<div class='alerta-sub'>{html.escape(t('consejos'))}</div><ul>{lis}</ul>" if lis else "") + "</div>")


def resumen_imprimible(p, reg, res):
    """Página HTML autocontenida para imprimir o guardar como PDF desde el navegador (sin librerías nuevas)."""
    hoy = date.today()
    e = html.escape
    hist = db.registros(p["id_paciente"], hoy - timedelta(days=13), hoy)
    filas = "".join(
        f"<tr><td>{fmt_fecha(r.fecha)}</td><td>{r.sintomas}</td><td>{r.fatiga}</td><td>{fmt_num(r.horas_sueno)}</td>"
        f"<td>{r.estres}</td><td>{r.actividad_fisica}</td><td>{e(t('dur_' + r.sintoma_duracion))}</td></tr>"
        for r in hist.itertuples())
    esc = db.escalas(p["id_paciente"])
    ult = esc.groupby("escala").tail(1) if not esc.empty else esc
    escalas_html = "".join(f"<li>{e(t(r.escala))}: {fmt_num(r.puntuacion)} ({fmt_fecha(r.fecha)})</li>"
                           for r in ult.itertuples()) or f"<li>{e(t('rs_sin_escalas'))}</li>"
    horas = reg.get("duracion_sintoma_h")
    dur = e(t("dur_" + reg.get("sintoma_duracion", "no"))) + (f" ({fmt_num(horas)} h)" if horas == horas and horas else "")
    cab = "".join(f"<th>{e(t(k).split('(')[0].strip())}</th>"
                  for k in ("rs_fecha", "sintomas", "fatiga", "horas_sueno", "estres", "actividad_fisica", "sintoma_duracion"))
    return f"""<!DOCTYPE html><html lang="{idioma()}"><head><meta charset="utf-8">
<title>{e(t('rs_titulo'))} · {e(p['alias'])}</title>
<style>body{{font-family:Arial,sans-serif;color:#111;max-width:800px;margin:2rem auto;padding:0 1rem;font-size:14px}}
h1{{font-size:1.5rem;margin-bottom:.2rem}} h2{{font-size:1.1rem;margin-top:1.4rem;border-bottom:1px solid #ccc}}
.alerta{{border:2px solid #b91c1c;border-radius:12px;padding:.8rem 1rem;background:#fef2f2}}
table{{border-collapse:collapse;width:100%}} th,td{{border:1px solid #ccc;padding:.3rem .4rem;text-align:center}}
.nota{{color:#555;font-size:12px;margin-top:1.5rem}} @media print{{.no-print{{display:none}}}}</style></head><body>
<p class="no-print"><b>{e(t('rs_imprimir'))}</b></p>
<h1>{e(t('rs_titulo'))}</h1>
<div>{e(p['alias'])} · {e(p['patologia'])} · {e(p['ciudad'])} · {e(t('rs_generado', f=fmt_fecha(hoy)))}</div>
<h2>{e(t('rojo_titulo'))}</h2><div class="alerta">{e(t('rojo_msg'))}</div>
<h2>{e(t('rs_registro_hoy'))}</h2><ul>
<li>{e(t('sintomas'))}: {reg.get('sintomas')}</li><li>{e(t('fatiga'))}: {reg.get('fatiga')}</li>
<li>{e(t('horas_sueno'))}: {fmt_num(reg.get('horas_sueno') or 0)}</li><li>{e(t('estres'))}: {reg.get('estres')}</li>
<li>{e(t('actividad_fisica'))}: {reg.get('actividad_fisica')}</li><li>{e(t('sintoma_duracion'))}: {dur}</li></ul>
<h2>{e(t('rs_ultimos14'))}</h2><table><tr>{cab}</tr>{filas}</table>
<h2>{e(t('rs_escalas'))}</h2><ul>{escalas_html}</ul>
<p class="nota">{e(t('no_diagnostica'))}</p></body></html>"""


def _editar():
    ss["editando"] = True


def _cancelar_edicion():
    ss["editando"] = False


def tarjeta_riesgo(res, clima_man, p, modo, reg, hist):
    """Predicción de mañana: roja (>24 h, sin autocuidado), amarilla (causa) con aviso de riesgo alto, o verde."""
    if modo != "real":
        st.info(t("simulacion_aviso"))
    c = alertas.contenido_alerta(res, clima_man, reg)
    if c["tipo"] == "roja":
        # ALERTA ROJA: sin porcentaje, sin factores, sin consejos y sin leerlos en voz.
        st.markdown(alerta_html("alerta-roja", c["titulo"], c["mensaje"], rol="alert",
                                extra=f"<div class='alerta-accion'>{html.escape(c['accion'])}</div>"),
                    unsafe_allow_html=True)
        c1, c2 = st.columns(2)
        c1.download_button("🖨️ " + t("resumen_boton"), resumen_imprimible(p, reg, res).encode("utf-8"),
                           file_name=f"resumen_dema_millor_{date.today().isoformat()}.html", mime="text/html",
                           type="primary", width="stretch", key="descargar_resumen", help=t("resumen_ayuda"))
        c2.button("✏️ " + t("editar_registro"), on_click=_editar, width="stretch", key="editar_rojo")
        st.caption(t("resumen_ayuda"))
        texto_rojo = alertas.texto_audio(res, clima_man, reg)
        voz.leer(texto=texto_rojo, idioma=idioma(), etiqueta=t("leer_voz"),
                 etiqueta_parar=t("detener_voz"), sin_voz=t("voz_sin_idioma"), key="tts_riesgo", accesible=ss.accesible)
        return

    nivel = res["nivel_riesgo"]
    st.markdown(
        f"<div class='tarjeta-riesgo nivel-{nivel}' style='background:{COLOR_NIVEL[nivel]}' role='status' aria-live='polite'>"
        f"<div>{t('manana')} · {t('riesgo_titulo')}</div>"
        f"<div class='pct'>{res['riesgo_pct']:.0f} %</div>"
        f"<div class='niv'>{texto_nivel(nivel)}</div></div>", unsafe_allow_html=True)
    if c["alto"]:
        st.markdown(f"<div class='alerta alerta-alta' role='alert'>⚠️ {html.escape(c['alto'])}</div>",
                    unsafe_allow_html=True)
    clase = "alerta-amarilla" if c["tipo"] == "amarilla" else "alerta-verde"
    st.markdown(alerta_html(clase, c["titulo"], c["mensaje"], c["consejos"]), unsafe_allow_html=True)

    # Por qué: lo que sube el riesgo (ámbar) y lo que ayuda (verde)
    st.subheader(t("motivos"))
    pro = protectores(reg, hist, clima_man, res["factores"])
    a, b_ = st.columns(2)
    with a:
        st.markdown(f"**{t('suben')}**")
        if res["factores"]:
            st.markdown(" ".join(f"<span class='chip chip-sube'>▲ {html.escape(nombre_factor(cod))} · +{pts}</span>"
                                 for cod, pts in res["factores"]), unsafe_allow_html=True)
        else:
            st.caption(t("sin_motivos"))
    with b_:
        st.markdown(f"**{t('protegen')}**")
        if pro:
            st.markdown(" ".join(f"<span class='chip chip-ayuda'>✓ {html.escape(x)}</span>" for x in pro),
                        unsafe_allow_html=True)
        else:
            st.caption(t("sin_protectores"))
    if res["flag_no_explicado"]:
        st.warning("ℹ️ " + t("aviso_no_explicado"))
    texto = alertas.texto_audio(res, clima_man, reg, [nombre_factor(cod) for cod, _ in res["factores"][:3]], pro)
    if res["flag_no_explicado"]:
        texto += " " + t("aviso_no_explicado")
    voz.leer(texto=texto, idioma=idioma(), etiqueta=t("leer_voz"), etiqueta_parar=t("detener_voz"),
             sin_voz=t("voz_sin_idioma"), key="tts_riesgo", accesible=ss.accesible)

    # Minitarjetas de contexto: sueño y actividad frente a su media, y el tiempo de mañana
    m_sueno, m_act = _media(hist, "horas_sueno", reg.get("fecha")), _media(hist, "actividad_fisica", reg.get("fecha"))
    col = st.columns(2)
    col[0].metric(t("vs_media_sueno"), f"{fmt_num(reg.get('horas_sueno', 0))} h",
                  f"{fmt_num(reg['horas_sueno'] - m_sueno, 1, True)} h · {t('media_7d')}" if m_sueno is not None else None)
    col[1].metric(t("vs_media_actividad"), f"{reg.get('actividad_fisica', 0)}/10",
                  f"{fmt_num(reg['actividad_fisica'] - m_act, 1, True)} · {t('media_7d')}" if m_act is not None else None,
                  delta_color="off")
    if clima_man:
        st.markdown(f"**{t('clima_manana', ciudad=p['ciudad'])}**")
        avisos = alertas.avisos_meteo(clima_man, res["factores"])
        if avisos:  # la previsión muestra la condición real prevista
            st.markdown(" ".join(f"<span class='chip chip-sube'>🌡️ {html.escape(nombre_factor(a_))}</span>"
                                 for a_ in avisos), unsafe_allow_html=True)
        else:
            st.markdown(f"<span class='chip chip-ayuda'>✓ {html.escape(t('p_clima_suave'))}</span>",
                        unsafe_allow_html=True)
        m = st.columns(5)
        m[0].metric(t("m_maxmin"), f"{clima_man['temp_max']:.0f}° / {clima_man['temp_min']:.0f}°",
                    f"{fmt_num(clima_man['cambio_temp_24h'], 1, True)} °C")
        m[1].metric(t("m_sensacion"), f"{clima_man['sensacion_termica_max']:.0f}°")
        m[2].metric(t("m_humedad"), f"{clima_man['humedad_media']:.0f} %")
        m[3].metric(t("m_presion"), f"{clima_man['presion_media']:.0f} hPa")
        m[4].metric(t("m_luz"), f"{fmt_num(clima_man['horas_luz'], 1)} h")


def _badge(valor, clase, texto):
    icono = {"ok": "✓", "warn": "!", "alto": "▲", "info": "•"}[clase]
    return f"<span class='badge badge-{clase}'>{icono} {html.escape(texto)}: <b>{html.escape(str(valor))}</b></span>"


def tarjeta_resumen(reg, con_boton=True):
    """Resumen compacto del registro de hoy con insignias (texto + icono, no solo color) y el botón Editar dentro."""
    def nivel_0_10(v):
        return "ok" if v <= 3 else ("warn" if v <= 6 else "alto")
    corto = lambda k: t(k).split("(")[0].strip()  # noqa: E731
    sueno = reg["horas_sueno"]
    act = reg["actividad_fisica"]
    dur = reg.get("sintoma_duracion", "no")
    horas = reg.get("duracion_sintoma_h")
    txt_dur = t(f"dur_{dur}") + (f" · {fmt_num(horas)} h" if dur != "no" and horas is not None and horas == horas and horas else "")
    badges = [
        _badge(f"{reg['sintomas']}/10", nivel_0_10(reg["sintomas"]), corto("sintomas")),
        _badge(f"{reg['fatiga']}/10", nivel_0_10(reg["fatiga"]), corto("fatiga")),
        _badge(f"{fmt_num(sueno)} h", "ok" if sueno >= 7 else ("warn" if sueno >= 6 else "alto"), corto("horas_sueno")),
        _badge(f"{reg['estres']}/10", nivel_0_10(reg["estres"]), corto("estres")),
        _badge(f"{act}/10", "warn" if act >= 8 else "info", corto("actividad_fisica")),
        _badge(txt_dur, {"no": "ok", "lt24": "warn", "gt24": "alto"}[dur], t("sintoma_nuevo")),
    ]
    with st.container(border=True, key="resumen_hoy"):
        cab, boton = st.columns([3, 2], vertical_alignment="center")
        cab.markdown(f"**{t('resumen_hoy')}**")
        if con_boton:  # en la alerta roja el botón va junto a la descarga del resumen (sin duplicar)
            boton.button("✏️ " + t("editar_registro"), on_click=_editar, key="editar_resumen", width="stretch")
        st.markdown(" ".join(badges), unsafe_allow_html=True)


# ------------------------------------------------------------------ HOY
HITOS = (7, 14, 30, 60, 100)


def estado_dia(r):
    """gris = sin registro · verde = estable · ámbar = fatiga/síntomas ≥ 7 o síntoma < 24 h · rojo = > 24 h."""
    if r is None:
        return "sin"
    h = r.get("duracion_sintoma_h")
    if r.get("sintoma_duracion") == "gt24" or (h is not None and h == h and h > 24):
        return "rojo"
    if r.get("sintoma_duracion") == "lt24" or max(r.get("sintomas") or 0, r.get("fatiga") or 0) >= 7:
        return "ambar"
    return "verde"


ICONO_DIA = {"sin": "·", "verde": "✓", "ambar": "!", "rojo": "▲"}


def racha(por_fecha):
    d = date.today() if date.today() in por_fecha else date.today() - timedelta(days=1)
    n = 0
    while d in por_fecha:  # sin límite de días hacia atrás
        n += 1
        d -= timedelta(days=1)
    return n


def _celda(dia, por_fecha, hoy, vacia=False):
    if vacia:
        return "<div class='dia dia-vacio'></div>"
    est = "futuro" if dia > hoy else estado_dia(por_fecha.get(dia))
    clase = f"dia dia-{est}" + (" dia-hoy" if dia == hoy else "")
    etiqueta = t(f"ley_{est}") if est != "futuro" else ""
    icono = ICONO_DIA.get(est, "")
    return (f"<div class='{clase}' title='{fmt_fecha(dia)} · {html.escape(etiqueta)}' "
            f"aria-label='{fmt_fecha(dia)}: {html.escape(etiqueta)}'><span>{dia.day}</span><b>{icono}</b></div>")


def leyenda_html():
    return "<div class='leyenda'>" + "".join(
        f"<span><i class='dia dia-{k}'>{ICONO_DIA[k]}</i> {html.escape(t('ley_' + k))}</span>"
        for k in ("sin", "verde", "ambar", "rojo")) + \
        f"<span><i class='dia dia-hoy'></i> {html.escape(t('ley_hoy'))}</span></div>"


def calendario_mes(por_fecha, anio, mes):
    hoy = date.today()
    primero = date(anio, mes, 1)
    sig = date(anio + (mes == 12), mes % 12 + 1, 1)
    celdas = [_celda(None, por_fecha, hoy, vacia=True) for _ in range(primero.weekday())]
    d = primero
    while d < sig:
        celdas.append(_celda(d, por_fecha, hoy))
        d += timedelta(days=1)
    cab = "".join(f"<div class='dia-cab'>{x}</div>" for x in t("dias_semana").split(","))
    return f"<div class='cal'>{cab}{''.join(celdas)}</div>"


@st.dialog(t("mes_titulo"), width="medium")
def dialogo_mes(por_fecha):
    hoy = date.today()
    meses = []
    a, m = hoy.year, hoy.month
    for _ in range(12):
        meses.append((a, m))
        a, m = (a - 1, 12) if m == 1 else (a, m - 1)
    nombres = t("meses").split(",")
    anio, mes = st.selectbox(t("mes_elegir"), meses, format_func=lambda x: f"{nombres[x[1] - 1]} {x[0]}",
                             key="mes_dialogo")
    st.markdown(calendario_mes(por_fecha, anio, mes), unsafe_allow_html=True)
    dias = [por_fecha.get(d) for d in por_fecha if d.year == anio and d.month == mes]
    st.caption(t("mes_resumen", n=len(dias)))
    st.markdown(f"**{t('leyenda')}**")
    st.markdown(leyenda_html(), unsafe_allow_html=True)


def bloque_racha(id_p):
    if ss.get("racha_oculta"):
        st.button("🔥 " + t("mostrar_racha"), key="mostrar_racha", on_click=lambda: ss.update(racha_oculta=False))
        return
    df = db.registros(id_p)
    por_fecha = {r["fecha"]: r for r in df.to_dict("records")} if not df.empty else {}
    n = racha(por_fecha)
    hoy = date.today()
    with st.container(border=True, key="racha"):
        c1, c2 = st.columns([3, 2])
        c1.markdown(f"🔥 **{t('racha', n=n)}**" if n else f"🔥 {t('racha_empieza')}")
        logrado = max((h for h in HITOS if n >= h), default=None)
        proximo = next((h for h in HITOS if n < h), None)
        if logrado:
            c2.markdown(f"🏅 **{t('hito', h=logrado)}**")
        if proximo:
            c2.caption(t("proximo_hito", h=proximo, f=proximo - n))
        lunes = hoy - timedelta(days=hoy.weekday())
        cab = "".join(f"<div class='dia-cab'>{x}</div>" for x in t("dias_semana").split(","))
        semana = "".join(_celda(lunes + timedelta(days=i), por_fecha, hoy) for i in range(7))
        st.markdown(f"<div class='cal cal-semana' aria-label='{html.escape(t('semana_titulo'))}'>{cab}{semana}</div>",
                    unsafe_allow_html=True)
        b1, b2, _ = st.columns([1, 1, 2])
        if b1.button("📅 " + t("ver_mes"), key="ver_mes"):
            dialogo_mes(por_fecha)
        b2.button(t("ocultar_racha"), key="ocultar_racha", on_click=lambda: ss.update(racha_oculta=True))


HORAS_LT24 = (1, 23, 6)     # mín, máx, por defecto para «Sí, menos de 24 h»
HORAS_GT24 = (25, 720, 30)  # > 24 h: la alerta roja salta con duracion_sintoma_h > 24 (modelo.calcular)


def _cargar_formulario(base, horas):
    for campo in CAMPOS_REGISTRO:
        ss[f"f_{campo}"] = float(base[campo]) if campo == "horas_sueno" else int(base[campo])
    dur = base.get("sintoma_duracion", "no")
    ss["f_duracion"] = dur
    h = horas if horas is not None and horas == horas else None
    # claves separadas por opción: al alternar < 24 h / > 24 h nunca hay valores fuera de rango
    ss["f_horas_lt24"] = int(min(max(h, HORAS_LT24[0]), HORAS_LT24[1])) if dur == "lt24" and h else HORAS_LT24[2]
    ss["f_horas_gt24"] = int(min(max(h, HORAS_GT24[0]), HORAS_GT24[1])) if dur == "gt24" and h else HORAS_GT24[2]


def pagina_hoy(p):
    hoy = date.today()
    id_p = p["id_paciente"]
    st.header(t("hoy_titulo"))
    with st.expander("ℹ️ " + t("intro_titulo"), expanded=not ss.get("intro_visto", False)):
        st.write(t("intro_cuerpo"))
        st.markdown(f"🛡️ {t('intro_seguridad')}")
    ss["intro_visto"] = True
    bloque_racha(id_p)

    existente = db.registros(id_p, hoy, hoy)
    existente = existente.iloc[0].to_dict() if not existente.empty else None
    clave = f"{id_p}_{hoy.isoformat()}"
    if ss.get("form_clave") != clave:  # nuevo perfil o nuevo día: cerrar la edición y precargar valores
        ss["form_clave"] = clave
        ss["editando"] = False
        ss.pop("aviso_guardado", None)
        ss["_recargar_form"] = True
    if ss.pop("_recargar_form", False):
        _cargar_formulario(existente or DEFECTOS, (existente or {}).get("duracion_sintoma_h"))
        ss["canal"] = "tactil"
        ss["t0"] = time.time()

    if ss.get("aviso_guardado"):
        st.success(t("registro_segundos", s=ss.pop("aviso_guardado")))

    if existente and not ss.get("editando"):
        hist = db.registros(id_p, hoy - timedelta(days=6), hoy).to_dict("records")
        res, clima_man = contexto_prediccion(p, existente, modo_clima)
        # orden: racha -> resumen de hoy (con Editar) -> predicción de mañana
        tarjeta_resumen(existente, con_boton=not res["derivar_neurologia"])
        tarjeta_riesgo(res, clima_man, p, modo_clima, existente, hist)
        ss["_recargar_form"] = True  # al pulsar Editar se abre con los valores guardados (horas incluidas)
        return

    if existente:
        st.info(t("ya_registrado"))

    # Dictado por voz: visible encima del formulario (sin desplegable); se oculta junto con él
    with st.container(border=True, key="dictado"):
        st.markdown(f"🎙️ **{t('dictado_titulo')}** · {t('dictado_ayuda')}")
        val = voz.dictado(idioma(), t("dictado_titulo"), "…", t("dictado_no_soportado"), key=f"dictado_{id_p}")
        if val and val.get("ts") != ss.get("ult_dictado"):
            ss["ult_dictado"] = val["ts"]
            datos = voz.parsear(val.get("texto", ""))
            if datos:
                for campo, v in datos.items():
                    ss[f"f_{campo}"] = v
                ss["canal"] = "voz"
                st.success(t("dictado_ok", campos=", ".join(f"{t(k).split('(')[0].strip()} = {v}" for k, v in datos.items())))
            else:
                st.warning(t("dictado_nada") + f" («{val.get('texto', '')}»)")

    # Formulario reactivo (sin st.form): el campo de horas aparece y desaparece al instante
    with st.container(border=True, key="formulario"):
        a, b = st.columns(2)
        a.slider(t("sintomas"), 0, 10, key="f_sintomas")
        a.slider(t("fatiga"), 0, 10, key="f_fatiga")
        a.slider(t("horas_sueno"), 0.0, 14.0, step=0.5, key="f_horas_sueno")
        b.slider(t("estres"), 0, 10, key="f_estres")
        b.slider(t("actividad_fisica"), 0, 10, key="f_actividad_fisica")
        b.radio(t("sintoma_duracion"), list(db.DURACIONES), key="f_duracion", horizontal=True,
                format_func=lambda d: t(f"dur_{d}"))
        ss.setdefault("f_horas_lt24", HORAS_LT24[2])  # Streamlit borra el estado de un widget no pintado
        ss.setdefault("f_horas_gt24", HORAS_GT24[2])
        if ss["f_duracion"] == "lt24":
            b.number_input(t("duracion_h"), min_value=HORAS_LT24[0], max_value=HORAS_LT24[1], step=1, key="f_horas_lt24")
        elif ss["f_duracion"] == "gt24":
            b.number_input(t("duracion_h"), min_value=HORAS_GT24[0], max_value=HORAS_GT24[1], step=1, key="f_horas_gt24")
        g, c = st.columns([3, 1]) if existente else (st.container(), None)
        enviado = g.button("✅ " + t("guardar_registro"), width="stretch", type="primary", key="guardar_registro")
        if c is not None:  # «Cancelar» solo al editar un registro ya guardado hoy
            c.button(t("cancelar_edicion"), on_click=_cancelar_edicion, width="stretch", key="cancelar_edicion")

    if enviado:
        dur = ss["f_duracion"]
        horas = {"lt24": ss.get("f_horas_lt24"), "gt24": ss.get("f_horas_gt24")}.get(dur)  # «No» -> None
        segundos = round(time.time() - ss["t0"], 1)
        registro = {"id_paciente": id_p, "fecha": hoy, **{k: ss[f"f_{k}"] for k in CAMPOS_REGISTRO},
                    "sintoma_duracion": dur, "duracion_sintoma_h": float(horas) if horas is not None else None,
                    "canal": ss["canal"], "segundos_registro": segundos}
        try:
            db.guardar_registro(registro)
        except ValueError as ex:
            st.error(t("error", e=ex))
            return
        res, _ = contexto_prediccion(p, registro, modo_clima)
        if modo_clima == "real":
            db.guardar_prediccion(modelo.a_fila(res, id_p, hoy + timedelta(days=1)))
        ss["aviso_guardado"] = segundos
        ss["editando"] = False
        ss["t0"] = time.time()
        st.rerun()  # oculta formulario y dictado y muestra la predicción con el resumen
    elif not existente:
        st.caption(t("sin_registro_hoy"))


# ------------------------------------------------------------------ CONSULTA
BARTHEL = [("comer", [0, 5, 10]), ("lavarse", [0, 5]), ("arreglarse", [0, 5]), ("vestirse", [0, 5, 10]),
           ("deposicion", [0, 5, 10]), ("miccion", [0, 5, 10]), ("retrete", [0, 5, 10]),
           ("traslado", [0, 5, 10, 15]), ("deambulacion", [0, 5, 10, 15]), ("escaleras", [0, 5, 10])]
NIVELES_BARTHEL = {2: ["lv_dependiente", "lv_independiente"], 3: ["lv_dependiente", "lv_ayuda", "lv_independiente"],
                   4: ["lv_dependiente", "lv_gran_ayuda", "lv_minima", "lv_independiente"]}


def tendencia_escalas(id_p):
    """Devuelve {escala: (anterior, actual, fecha_anterior, fecha_actual, tendencia)}."""
    esc = db.escalas(id_p)
    out = {}
    for nombre, g in esc.groupby("escala"):
        if len(g) < 2:
            continue
        a, b = g.iloc[-2], g.iloc[-1]
        delta = b["puntuacion"] - a["puntuacion"]
        um = ref.UMBRAL_ESCALA[nombre]
        tend = "empeora" if delta <= -um else ("mejora" if delta >= um else "estable")
        out[nombre] = (a["puntuacion"], b["puntuacion"], a["fecha"], b["fecha"], tend)
    return out


def escala_tarjeta(nombre, g, tend, col):
    lo, hi = db.RANGO_ESCALA[nombre]
    valores = g["puntuacion"].astype(float)
    ult = valores.iloc[-1]
    if len(g) == 1:
        tarjeta_dato(t(nombre), f"{fmt_num(ult, 0)}/{hi}", t("escala_una", fecha=fmt_fecha(g.iloc[0]["fecha"])))
        return
    if valores.nunique() == 1:
        tarjeta_dato(t(nombre), f"{t('tendencia_estable')} · {fmt_num(ult, 0)}/{hi}",
                     t("escala_sin_cambios", n=len(g), fecha=fmt_fecha(g.iloc[0]["fecha"])), "estable")
        return
    if tend:
        antes, ahora, _, _, tnd = tend
        icono = {"empeora": "🔻", "mejora": "🔺", "estable": "➖"}[tnd]
        st.metric(t(nombre), f"{fmt_num(ahora, 0)}/{hi}",
                  f"{fmt_num(ahora - antes, 0, True)} · {icono} {t('tendencia_' + tnd)}",
                  delta_color="normal" if tnd != "estable" else "off")
    banda = ref.UMBRAL_ESCALA[nombre]
    base = valores.iloc[0]
    pad = max(2.0, (hi - lo) * 0.05)
    y0 = max(lo, min(valores.min(), base - banda) - pad)
    y1 = min(hi, max(valores.max(), base + banda) + pad)
    fig = go.Figure()
    fig.add_hrect(y0=base - banda, y1=base + banda, fillcolor=col["banda"], line_width=0, layer="below")
    fig.add_trace(go.Scatter(x=g["fecha"], y=valores, mode="lines+markers+text", name=t(nombre),
                             line=dict(color=col["linea_escala"], width=4 if ss.accesible else 3),
                             text=[fmt_num(x, 0) if (len(valores) <= 8 or i == len(valores) - 1) else ""
                                   for i, x in enumerate(valores)], textposition="top center",
                             hovertemplate="%{x|%d/%m/%Y}: %{y:.0f}<extra></extra>"))
    fig.update_layout(height=220, margin=dict(l=10, r=10, t=10, b=10), showlegend=False,
                      yaxis=dict(range=[y0, y1]))
    fig.update_xaxes(tickformat="%m/%Y")
    mostrar_fig(fig, key=f"esc_{nombre}")
    st.caption(t("escala_banda", n=banda, base=fmt_num(base, 0)))


PERIODOS = ("7", "30", "90", "tot")
METRICAS = ("sintomas", "fatiga", "riesgo", "temp")


def paleta():
    """Colores de los gráficos. En Modo accesible, tonos claros sobre fondo oscuro (contraste ≥ 7:1)."""
    if ss.accesible:
        return {"sintomas": "#FFD400", "fatiga": "#FFB4B4", "riesgo": "rgba(255,255,255,.35)", "temp": "#7DD3FC",
                "disparador": "#D8B4FE", "gt24": "#FF6B6B", "no_expl": "#FFFFFF", "banda": "rgba(255,212,0,.18)",
                "linea_escala": "#FFD400", "propia": "#FFD400", "otras": "#9CA3AF", "referencia": "#FFFFFF"}
    return {"sintomas": "#1E40AF", "fatiga": "#B45309", "riesgo": "rgba(100,116,139,.28)", "temp": "#0E7490",
            "disparador": "#7C3AED", "gt24": "#B00020", "no_expl": "#111827", "banda": "rgba(37,99,235,.10)",
            "linea_escala": "#1E40AF", "propia": "#1E40AF", "otras": "#A5B8D6", "referencia": "#111827"}


def estilo_fig(fig):
    """Estilo común y minimalista de Plotly (coma decimal) y versión AAA en Modo accesible."""
    fig.update_layout(separators=",.", font=dict(size=13, color="#1F2937"),
                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
    fig.update_xaxes(showgrid=False, linecolor="#CBD5E1")
    fig.update_yaxes(gridcolor="#E5E7EB", zeroline=False, automargin=True)
    if ss.accesible:
        m = fig.layout.margin
        fig.update_layout(margin=dict(l=max(m.l or 0, 70), r=max(m.r or 0, 20)))
        blanco = dict(color="#FFFFFF", size=17)
        fig.update_layout(font=blanco, paper_bgcolor="#0B0F19", plot_bgcolor="#0B0F19",
                          legend=dict(font=blanco), title_font=dict(color="#FFD400", size=19),
                          hoverlabel=dict(bgcolor="#000000", bordercolor="#FFD400", font=dict(color="#FFFFFF", size=17)))
        fig.update_xaxes(color="#FFFFFF", linecolor="#FFFFFF", gridcolor="#4B5563", tickfont=blanco)
        fig.update_yaxes(color="#FFFFFF", linecolor="#FFFFFF", gridcolor="#4B5563", tickfont=blanco)
        fig.update_annotations(font=dict(color="#FFFFFF", size=15))
    return fig


def mostrar_fig(fig, destino=None, key=None):
    (destino or st).plotly_chart(estilo_fig(fig), width="stretch", key=key,
                                 theme=None if ss.accesible else "streamlit")


def tarjeta_dato(etiqueta, valor, detalle="", clase=""):
    """Tarjeta destacada (HTML propio) para un dato clave, con su versión AAA en Modo accesible."""
    e = html.escape
    st.markdown(f"<div class='tarjeta-dato {clase}' role='note'><div class='td-etq'>{e(etiqueta)}</div>"
                f"<div class='td-valor'>{e(valor)}</div>"
                + (f"<div class='td-detalle'>{e(detalle)}</div>" if detalle else "") + "</div>",
                unsafe_allow_html=True)


def nombre_metrica(m):
    clave = {"sintomas": "sintomas", "fatiga": "fatiga", "riesgo": "riesgo_previsto", "temp": "temp_media"}[m]
    return t(clave).split("(")[0].strip()


def pagina_consulta(p):
    id_p = p["id_paciente"]
    st.header(t("consulta_titulo"))
    st.caption("👁️ " + t("misma_vista"))
    todos = db.registros(id_p)
    if todos.empty:
        st.info(t("sin_datos"))
        return
    ss.setdefault("c_periodo", "30")
    ss.setdefault("c_metricas", ["sintomas", "fatiga", "riesgo"])
    periodo = st.pills(t("periodo"), PERIODOS, format_func=lambda x: t(f"periodo_{x}"), key="c_periodo") or "30"
    metricas = st.pills(t("metricas"), METRICAS, selection_mode="multi", format_func=nombre_metrica,
                        key="c_metricas") or []
    hasta = date.today()
    desde = min(todos["fecha"]) if periodo == "tot" else hasta - timedelta(days=int(periodo) - 1)
    df = db.registros_con_clima(id_p, desde - timedelta(days=6), hasta)
    if df.empty or df[df["fecha"] >= desde].empty:
        st.info(t("sin_datos_periodo"))
        return
    pred = db.predicciones_paciente(id_p)
    pred = pred.sort_values("id").drop_duplicates("fecha_objetivo", keep="last")
    no_expl = set(pd.to_datetime(pred.loc[pred["flag_no_explicado"] == 1, "fecha_objetivo"]).dt.date - timedelta(days=1))

    filas = df.to_dict("records")
    disparadores = []
    for i, r in enumerate(filas):
        fac = riesgo.factores_clima(r) + riesgo.factores_personales(r, filas[max(0, i - 6): i + 1])
        disparadores.append([c for c, _ in fac if c != "fatiga_arrastrada"])
    df["disparadores"] = disparadores
    df = df[df["fecha"] >= desde].copy()
    df = df.merge(pred[["fecha_objetivo", "riesgo_pct"]], left_on="fecha", right_on="fecha_objetivo", how="left")

    col = paleta()
    fig = make_subplots(specs=[[{"secondary_y": True}]])
    for m in ("sintomas", "fatiga"):
        if m in metricas:
            fig.add_trace(go.Scatter(x=df["fecha"], y=df[m], name=nombre_metrica(m), mode="lines+markers",
                                     line=dict(color=col[m], width=4 if ss.accesible else 3),
                                     marker=dict(size=7), hovertemplate="%{y}/10"), secondary_y=False)
    if "riesgo" in metricas:
        fig.add_trace(go.Bar(x=df["fecha"], y=df["riesgo_pct"] / 10, name=nombre_metrica("riesgo") + " (% ÷10)",
                             marker_color=col["riesgo"], customdata=df["riesgo_pct"],
                             hovertemplate="%{customdata:.0f} %<extra></extra>"), secondary_y=False)
    if "temp" in metricas:
        fig.add_trace(go.Scatter(x=df["fecha"], y=df["temp_media"], name=nombre_metrica("temp") + " (°C)",
                                 mode="lines", line=dict(color=col["temp"], dash="dot", width=3),
                                 hovertemplate="%{y:.1f} °C"), secondary_y=True)
    con_d = df[df["disparadores"].map(len) > 0]
    fig.add_trace(go.Scatter(
        x=con_d["fecha"], y=[10.8] * len(con_d), mode="markers", name=t("desencadenantes"),
        marker=dict(symbol="triangle-down", size=12, color=col["disparador"]),
        text=[", ".join(nombre_factor(c) for c in d) for d in con_d["disparadores"]],
        hovertemplate="%{x|%d/%m}: %{text}<extra></extra>"), secondary_y=False)
    g24 = df[df["sintoma_duracion"] == "gt24"]
    if not g24.empty:
        fig.add_trace(go.Scatter(x=g24["fecha"], y=[11.6] * len(g24), mode="markers", name="> 24 h",
                                 marker=dict(symbol="x", size=15, color=col["gt24"])), secondary_y=False)
    ne = df[df["fecha"].isin(no_expl)]
    if not ne.empty:
        fig.add_trace(go.Scatter(x=ne["fecha"], y=[11.6] * len(ne), mode="markers", name=t("dias_no_explicados"),
                                 marker=dict(symbol="diamond-open", size=15, color=col["no_expl"], line=dict(width=3))),
                      secondary_y=False)
    fig.update_yaxes(range=[0, 12.2], tickvals=[0, 2, 4, 6, 8, 10], title_text="0–10", secondary_y=False)
    fig.update_yaxes(title_text="°C" if "temp" in metricas else "", showgrid=False,
                     showticklabels="temp" in metricas, secondary_y=True)
    fig.update_layout(height=420, hovermode="x unified", bargap=0.35,
                      legend=dict(orientation="h", y=1.12, x=0), margin=dict(l=10, r=10, t=40, b=10))
    fig.update_xaxes(tickformat="%d/%m")
    mostrar_fig(fig, key="graf_consulta")
    if not metricas:
        st.caption(t("elige_metrica"))

    st.subheader(t("resumen_periodo"))
    dificiles = df[df["fatiga"] >= 7]
    cont = Counter(c for d in dificiles["disparadores"] for c in d)
    if cont:
        codigo, n = cont.most_common(1)[0]
        tarjeta_dato(t("desencadenante_frecuente"), nombre_factor(codigo),
                     t("desencadenante_detalle", n=n, total=len(dificiles)), "destacada")
    else:
        tarjeta_dato(t("desencadenante_frecuente"), "—", t("desencadenante_ninguno"), "destacada")
    m = st.columns(4)
    m[0].metric(t("dias_registrados"), len(df))
    m[1].metric(t("dias_dificiles"), len(dificiles))
    m[2].metric(t("dias_no_explicados"), len(ne))
    m[3].metric(t("dias_mas_24h"), len(g24))

    # Escalas: «Estable» si no varía; si varía, eje Y automático con margen y banda de cambio relevante
    st.subheader(t("escalas_titulo"))
    st.caption(t("escalas_ayuda"))
    esc = db.escalas(id_p)
    tend = tendencia_escalas(id_p)
    if not esc.empty:
        cols = st.columns(max(1, esc["escala"].nunique()))
        for columna, (nombre, g) in zip(cols, esc.groupby("escala")):
            with columna:
                escala_tarjeta(nombre, g, tend.get(nombre), col)
        st.caption(t("umbral_provisional"))

    with st.expander("➕ " + t("nueva_escala")):
        opciones = ["barthel", "eq5d5l"] + (["alsfrs_r"] if p["patologia"] == "ELA" else [])
        escala = st.radio(t("escala"), opciones, format_func=t, horizontal=True, key="nueva_escala_tipo")
        with st.form("form_escala"):
            fecha = st.date_input(t("fecha"), value=date.today(), format="DD/MM/YYYY")
            adm = st.radio(t("administrada_por"), list(db.ADMINISTRADA_POR), horizontal=True,
                           format_func=lambda a: t(f"{a}_adm"))
            if escala == "barthel":
                puntos, detalle = 0, []
                cols = st.columns(2)
                for i, (item, valores) in enumerate(BARTHEL):
                    etiquetas = NIVELES_BARTHEL[len(valores)]
                    v = cols[i % 2].selectbox(t(f"b_{item}"), valores, index=len(valores) - 1,
                                              format_func=lambda x, vs=valores, et=etiquetas: f"{t(et[vs.index(x)])} ({x})")
                    puntos += v
                    detalle.append(f"{item}={v}")
                detalle = ";".join(detalle)
            elif escala == "eq5d5l":
                st.caption(t("eq_licencia"))
                perfil = ""
                for dim in ("mo", "sc", "ua", "pd", "ad"):
                    perfil += str(st.select_slider(t(f"eq_{dim}"), options=[1, 2, 3, 4, 5], value=1,
                                                   format_func=lambda x: t(f"eq_{x}")))
                puntos = st.slider(t("eq_eva"), 0, 100, 70)
                detalle = perfil
            else:
                puntos = st.number_input(t("alsfrs_total"), 0, 48, 36)
                detalle = None
            if st.form_submit_button(t("guardar")):
                db.guardar_escala({"id_paciente": id_p, "fecha": fecha, "escala": escala, "puntuacion": float(puntos),
                                   "detalle": detalle, "administrada_por": adm})
                st.success(f"{t('guardado')}: {t(escala)} = {puntos}")
                st.rerun()


# ------------------------------------------------------------------ COSTE OCULTO
# DM_TARIFAS_CCAA solo lo usa probar_app.py para simular que falta el archivo
RUTA_TARIFAS_CCAA = Path(os.environ.get("DM_TARIFAS_CCAA") or Path(__file__).resolve().parent / "tarifas_ccaa_limpio.csv")
GRAVEDADES = ("leve", "moderado", "grave")


@st.cache_data(show_spinner=False)
def _leer_tarifas_ccaa(ruta: str, mtime: float) -> pd.DataFrame:
    df = pd.read_csv(ruta, encoding="utf-8-sig", sep=";", decimal=",")  # mismo formato que limpiar_tarifas.py
    df["es_referencia_nacional"] = df["es_referencia_nacional"].astype(str).str.lower().eq("true")
    for c in ("precio_anual_eur", "precio_mensual_eur", "dias_espera_junio2026", "dias_espera_octubre2026"):
        df[c] = pd.to_numeric(df[c], errors="coerce")  # vacío -> NaN (nunca 0)
    return df


def cargar_tarifas_ccaa():
    """Tarifas definitivas por CCAA (CSV limpio). None si el archivo no está: la página sigue funcionando."""
    if not RUTA_TARIFAS_CCAA.exists():
        return None
    return _leer_tarifas_ccaa(str(RUTA_TARIFAS_CCAA), RUTA_TARIFAS_CCAA.stat().st_mtime)


def fmt_importe(x, mensual):
    """€ del comparador: N/D si no hay dato; 2 decimales al mes, sin decimales al año."""
    if x is None or pd.isna(x):
        return t("tcc_nd")
    return fmt_eur2(x) if mensual else fmt_eur(x)


def fmt_dias(x):
    return "—" if x is None or pd.isna(x) else f"{int(x)}"


def comparativa_ccaa(tcc, p, vista_t):
    """Comparador entre las 19 comunidades y ciudades autónomas, con España como referencia aparte."""
    mensual = vista_t != "anual"
    col_v = "precio_mensual_eur" if mensual else "precio_anual_eur"
    colores = paleta()
    a, b = st.columns([3, 2])
    cat = a.selectbox(t("categoria"), db.CATEGORIAS_GASTO, format_func=lambda x: t(f"c_{x}"), key="cmp_cat")
    ss.setdefault("cmp_grav", "moderado")
    grav = b.pills(t("gravedad"), GRAVEDADES, format_func=lambda x: t(f"grav_{x}"), key="cmp_grav") or "moderado"
    d = tcc[(tcc["categoria_clave"] == cat) & (tcc["gravedad"] == grav)]
    reg = d[~d["es_referencia_nacional"]].sort_values(col_v, na_position="first")
    esp = d[d["es_referencia_nacional"]]
    v_esp = esp[col_v].iloc[0] if not esp.empty else float("nan")
    propia = reg[reg["ccaa_clave"] == p["ccaa"]]

    m = st.columns(3)
    m[0].metric(t("tcc_tu_ccaa", ccaa=nombre_ccaa(p["ccaa"])),
                fmt_importe(propia[col_v].iloc[0], mensual) if not propia.empty else t("tcc_nd"))
    m[1].metric(t("tcc_espana"), fmt_importe(v_esp, mensual))
    validas = reg.dropna(subset=[col_v]).reset_index(drop=True)
    pos = validas.index[validas["ccaa_clave"] == p["ccaa"]]
    m[2].metric(t("tcc_posicion"), t("tcc_posicion_valor", n=int(pos[0]) + 1, total=len(validas)) if len(pos) else t("tcc_nd"))

    nombres = [nombre_ccaa(c) for c in reg["ccaa_clave"]]
    fig = go.Figure(go.Bar(
        y=nombres, x=reg[col_v].fillna(0), orientation="h",
        text=[fmt_importe(v, mensual) for v in reg[col_v]], textposition="outside", cliponaxis=False,
        marker_color=[colores["propia"] if c == p["ccaa"] else colores["otras"] for c in reg["ccaa_clave"]],
        hovertemplate="%{y}: %{text}<extra></extra>"))
    if pd.notna(v_esp):
        fig.add_vline(x=float(v_esp), line_dash="dash", line_width=2, line_color=colores["referencia"],
                      annotation_text=f"{t('ccaa_Espana')}: {fmt_importe(v_esp, mensual)}", annotation_position="top")
    maximo = max(float(reg[col_v].max() or 0), float(v_esp) if pd.notna(v_esp) else 0) or 1
    titulo = t("tcc_titulo_mensual" if mensual else "tcc_titulo_anual", cat=t(f"c_{cat}"), grav=t(f"grav_{grav}").lower())
    fila_px = 34 if ss.accesible else 26  # letra grande en Modo accesible
    fig.update_layout(height=170 + fila_px * len(reg), title=titulo, margin=dict(l=10, r=10, t=60, b=40), showlegend=False,
                      xaxis=dict(tickformat=",.0f", ticksuffix=" €", range=[0, maximo * 1.22]),
                      yaxis=dict(type="category"))
    mostrar_fig(fig, key="graf_tcc")
    if pd.isna(v_esp):
        st.caption("ℹ️ " + t("tcc_espana_nd", cat=t(f"c_{cat}").lower()))

    # Días de espera de la dependencia (no dependen de la categoría ni de la gravedad)
    dias = tcc[(tcc["categoria_clave"] == cat) & (tcc["gravedad"] == grav) & ~tcc["es_referencia_nacional"]]
    dias = dias.sort_values("dias_espera_octubre2026", na_position="first")
    nom_d = [nombre_ccaa(c) for c in dias["ccaa_clave"]]
    fig = go.Figure()
    fig.add_trace(go.Bar(y=nom_d, x=dias["dias_espera_octubre2026"].fillna(0), orientation="h", name=t("tcc_octubre"),
                         text=[fmt_dias(v) for v in dias["dias_espera_octubre2026"]], textposition="outside",
                         cliponaxis=False, hovertemplate="%{y}: %{text} d<extra></extra>",
                         marker_color=[colores["propia"] if c == p["ccaa"] else colores["otras"] for c in dias["ccaa_clave"]]))
    fig.add_trace(go.Scatter(y=nom_d, x=dias["dias_espera_junio2026"], mode="markers", name=t("tcc_junio"),
                             marker=dict(symbol="line-ns-open", size=18, color=colores["referencia"],
                                         line=dict(width=3, color=colores["referencia"])),
                             hovertemplate="%{y}: %{x} d<extra></extra>"))
    if not esp.empty and pd.notna(esp["dias_espera_octubre2026"].iloc[0]):
        de = int(esp["dias_espera_octubre2026"].iloc[0])
        fig.add_vline(x=de, line_dash="dash", line_width=2, line_color=colores["referencia"],
                      annotation_text=f"{t('ccaa_Espana')}: {de} d", annotation_position="top")
    fig.add_vline(x=ref.v("dias_ley"), line_dash="dot", line_width=2, line_color=colores["gt24"],
                  annotation_text=f"{t('ref_ley')} {ref.v('dias_ley')} d", annotation_position="bottom right")
    fig.update_layout(height=220 + fila_px * len(dias), title=t("tcc_dias_titulo"), margin=dict(l=10, r=10, t=60, b=90),
                      legend=dict(orientation="h", yanchor="top", y=-0.12, x=0), xaxis=dict(title=t("dias_espera")),
                      yaxis=dict(type="category"))
    mostrar_fig(fig, key="graf_tcc_dias")

    fila = propia.iloc[0] if not propia.empty else None
    st.caption("⚠️ " + t("tcc_aviso_sintetico"))
    st.caption(t("tcc_fuentes", ccaa=nombre_ccaa(p["ccaa"]),
                 precio=(fila["fuente_precio"] if fila is not None and pd.notna(fila["fuente_precio"]) else "—"),
                 dias=(fila["fuente_dias_espera"] if fila is not None and pd.notna(fila["fuente_dias_espera"]) else "—"),
                 espana=(esp["fuente_precio"].iloc[0] if not esp.empty and pd.notna(esp["fuente_precio"].iloc[0]) else "—")))
    with st.expander("📋 " + t("tcc_tabla")):
        per = t("tcc_per_mensual" if mensual else "tcc_per_anual")
        tabla = pd.concat([reg, esp]).sort_values(col_v, na_position="last")
        st.dataframe(pd.DataFrame({
            t("tcc_col_ccaa"): [nombre_ccaa(c) for c in tabla["ccaa_clave"]],
            t("tcc_col_valor", per=per): [fmt_importe(v, mensual) for v in tabla[col_v]],
            t("tcc_junio"): [fmt_dias(v) for v in tabla["dias_espera_junio2026"]],
            t("tcc_octubre"): [fmt_dias(v) for v in tabla["dias_espera_octubre2026"]],
        }), hide_index=True, width="stretch")


def pagina_coste(p):
    id_p = p["id_paciente"]
    hoy = date.today()
    st.header(t("coste_titulo"))
    g = db.gastos(id_p)
    tar = db.tarifas()
    vista = db.leer_vista("vw_coste_oculto")
    vista = vista[vista["id_paciente"] == id_p]
    tarifa_hora = tar[(tar["ccaa"] == p["ccaa"]) & (tar["categoria"] == "cuidados_informales")]["precio_referencia"]
    tarifa_hora = float(tarifa_hora.iloc[0]) if not tarifa_hora.empty else 0.0

    ss.setdefault("coste_vista", "mensual")
    vista_t = st.pills(t("vista_coste"), ("mensual", "anual"), format_func=lambda x: t(f"vista_{x}"),
                       key="coste_vista") or "mensual"

    if not g.empty:
        horas = g["horas_cuidado_familiar"].fillna(0).sum()
        m = st.columns(3)
        m[0].metric(t("gasto_total"), fmt_eur(g["importe"].sum()))
        m[1].metric(t("ayuda_total"), fmt_eur(g["ayuda_recibida"].sum()))
        m[2].metric(t("coste_neto"), fmt_eur(g["coste_neto"].sum()))
        m = st.columns(4)
        m[0].metric(t("horas_cuidado"), f"{horas:.0f} h")
        m[1].metric(t("valor_cuidado", ccaa=nombre_ccaa(p["ccaa"])), fmt_eur(horas * tarifa_hora))
        m[2].metric(t("dias_baja"), int(g["dias_baja_laboral"].fillna(0).sum()))
        m[3].metric(t("coste_espera"), fmt_eur(vista.loc[vista["en_espera_ayuda"] == 1, "coste_neto"].sum()))

        gm = g.copy()
        fechas = pd.to_datetime(gm["fecha"])
        nombres_mes = t("meses").split(",")
        if vista_t == "anual":
            gm["periodo"] = fechas.dt.year
            etiqueta = lambda a: f"{a} ({t('parcial')})" if a == hoy.year else str(a)  # noqa: E731
        else:
            gm["periodo"] = fechas.dt.year * 100 + fechas.dt.month
            etiqueta = lambda pm: f"{nombres_mes[pm % 100 - 1].strip()[:3].capitalize()} {pm // 100}"  # noqa: E731
        gm["valor"] = gm["coste_neto"]  # solo € de bolsillo (las horas se valoran aparte)
        piv = gm.groupby(["periodo", "categoria"])["valor"].sum().reset_index()
        orden = sorted(piv["periodo"].unique())
        fig = go.Figure()
        colores = ({"fisioterapia": "#FFD400", "desplazamientos": "#7DD3FC", "adaptaciones": "#D8B4FE",
                    "cuidados_informales": "#86EFAC"} if ss.accesible else
                   {"fisioterapia": "#1E40AF", "desplazamientos": "#D97706", "adaptaciones": "#7C3AED",
                    "cuidados_informales": "#0F766E"})
        for cat in db.CATEGORIAS_GASTO:
            serie = piv[piv["categoria"] == cat].set_index("periodo")["valor"].reindex(orden, fill_value=0)
            fig.add_trace(go.Bar(x=[etiqueta(x) for x in orden], y=serie, name=t(f"c_{cat}"),
                                 marker_color=colores[cat], hovertemplate="%{y:,.0f} €<extra>%{fullData.name}</extra>"))
        totales = piv.groupby("periodo")["valor"].sum().reindex(orden)
        if len(orden) <= 12:  # con más barras, el total queda en la ayuda emergente para no amontonar etiquetas
            fig.add_trace(go.Scatter(x=[etiqueta(x) for x in orden], y=totales, mode="text", showlegend=False,
                                     text=[fmt_eur(v) for v in totales], textposition="top center", hoverinfo="skip"))
        fig.update_layout(barmode="stack", height=340, title=t("por_anio" if vista_t == "anual" else "por_mes"),
                          margin=dict(l=10, r=10, t=50, b=10), legend=dict(orientation="h", y=-0.2),
                          xaxis=dict(type="category"),
                          yaxis=dict(title="€", tickformat=",.0f", range=[0, float(totales.max() or 1) * 1.18]))
        mostrar_fig(fig, key="graf_coste")
        if vista_t == "anual" and hoy.year in orden:
            st.caption(t("parcial_nota", anio=hoy.year))

    with st.expander("➕ " + t("nuevo_gasto")):
        with st.form("form_gasto", clear_on_submit=True):
            a, b, c = st.columns(3)
            fecha = a.date_input(t("fecha"), value=hoy, format="DD/MM/YYYY")
            cat = b.selectbox(t("categoria"), db.CATEGORIAS_GASTO, format_func=lambda x: t(f"c_{x}"))
            concepto = c.text_input(t("concepto"))
            a, b, c, d = st.columns(4)
            importe = a.number_input(t("importe"), 0.0, 100000.0, 0.0, step=5.0)
            ayuda = b.number_input(t("ayuda_recibida"), 0.0, 100000.0, 0.0, step=5.0)
            horas = c.number_input(t("horas_cuidado"), 0.0, 744.0, 0.0, step=1.0)
            baja = d.number_input(t("dias_baja"), 0, 365, 0)
            if st.form_submit_button(t("guardar")):
                db.guardar_gasto({"id_paciente": id_p, "fecha": fecha, "categoria": cat, "concepto": concepto,
                                  "importe": importe, "ayuda_recibida": ayuda, "horas_cuidado_familiar": horas,
                                  "dias_baja_laboral": int(baja)})
                st.rerun()

    # Alertas: cambio funcional <-> ayudas
    st.subheader(t("solicitudes_titulo"))
    sol = db.solicitudes(id_p)
    tend = tendencia_escalas(id_p)
    cambio = next(((n, v) for n in ("barthel", "alsfrs_r", "eq5d5l") if n in tend and (v := tend[n])[4] != "estable"), None)
    if cambio:
        nombre, (antes, ahora, f_antes, _, tnd) = cambio
        clave = "alerta_empeora" if tnd == "empeora" else "alerta_mejora"
        (st.warning if tnd == "empeora" else st.info)(t(clave, escala=t(nombre), antes=f"{antes:.0f}", ahora=f"{ahora:.0f}"))
        resueltas = sol.dropna(subset=["fecha_resolucion"]) if not sol.empty else sol
        if not resueltas.empty:
            fres = max(resueltas["fecha_resolucion"])
            frev = (pd.Timestamp(fres) + pd.DateOffset(months=ref.v("meses_revision"))).date()
            if frev > hoy:
                coste = g.loc[g["fecha"] >= f_antes, "coste_neto"].sum() if not g.empty else 0
                st.warning("⏳ " + t("alerta_revision", fres=fmt_fecha(fres), frev=fmt_fecha(frev),
                                     dias=(frev - hoy).days, coste=fmt_eur(coste).replace(" €", "")))
            else:
                st.success(t("alerta_revision_ya"))

    if not sol.empty:
        tabla = sol.copy()
        tabla["dias"] = [int(r.dias_espera) if pd.notna(r.dias_espera) else (hoy - r.fecha_solicitud).days
                         for r in tabla.itertuples()]
        for r in tabla.itertuples():
            if pd.isna(r.fecha_resolucion) and r.dias > ref.v("dias_pla_cura"):
                coste = g.loc[g["fecha"] >= r.fecha_solicitud, "coste_neto"].sum() if not g.empty else 0
                st.error(t("alerta_pendiente", dias=r.dias, tipo=t(f"t_{r.tipo}"), cura=ref.v("dias_pla_cura"),
                           coste=fmt_eur(coste).replace(" €", "")))
        etiquetas = [f"{t('t_' + r.tipo)} ({fmt_fecha(r.fecha_solicitud)})" for r in tabla.itertuples()]
        fig = go.Figure(go.Bar(
            y=etiquetas, x=tabla["dias"], orientation="h",
            marker_color=["#b00020" if d > ref.v("dias_ley") else ("#a35c00" if d > ref.v("dias_pla_cura") else "#1b7f3b")
                          for d in tabla["dias"]],
            text=[f"{d} d · " + (t("pendiente") if pd.isna(f) else fmt_fecha(f))
                  for d, f in zip(tabla["dias"], tabla["fecha_resolucion"])], textposition="auto"))
        for dias, nombre in ((ref.v("dias_pla_cura"), "Pla Cura"), (ref.v("dias_ley"), t("ref_ley")),
                             (ref.v("dias_espera_media"), t("ref_media"))):
            fig.add_vline(x=dias, line_dash="dash", annotation_text=f"{nombre} {dias} d", annotation_position="top")
        fig.update_layout(height=120 + 50 * len(tabla), margin=dict(l=10, r=10, t=40, b=10), xaxis_title=t("dias_espera"))
        mostrar_fig(fig, key="graf_espera")
        st.caption(t("espera_ref", cura=ref.v("dias_pla_cura"), ley=ref.v("dias_ley"), media=ref.v("dias_espera_media")))

    with st.expander("➕ " + t("nueva_solicitud")):
        with st.form("form_solicitud", clear_on_submit=True):
            a, b = st.columns(2)
            tipo = a.selectbox(t("tipo"), db.TIPOS_SOLICITUD, format_func=lambda x: t(f"t_{x}"))
            motivo = b.selectbox(t("motivo"), db.MOTIVOS_SOLICITUD, format_func=lambda x: t(f"m_{x}"))
            a, b, c = st.columns(3)
            fs = a.date_input(t("fecha_solicitud"), value=hoy, format="DD/MM/YYYY")
            resuelta = b.checkbox(t("resuelta_check"))
            fr = b.date_input(t("fecha_resolucion"), value=hoy, format="DD/MM/YYYY")
            grado = c.text_input(t("grado"))
            if st.form_submit_button(t("guardar")):
                try:
                    db.guardar_solicitud({"id_paciente": id_p, "tipo": tipo, "motivo": motivo, "fecha_solicitud": fs,
                                          "fecha_resolucion": fr if resuelta else None, "grado": grado or None})
                    st.rerun()
                except ValueError as ex:
                    st.error(t("error", e=ex))

    # Comparativa CCAA: tarifas definitivas (CSV limpio) y, aparte, los datos de la demo
    st.subheader(t("comparativa_titulo"))
    tcc = cargar_tarifas_ccaa()
    if tcc is None or tcc.empty:
        st.info(t("tcc_sin_archivo"))
    else:
        comparativa_ccaa(tcc, p, vista_t)

    with st.expander("🧪 " + t("tcc_demo")):
        a, b = st.columns(2)
        cat = a.selectbox(t("categoria"), db.CATEGORIAS_GASTO, format_func=lambda x: t(f"c_{x}"), key="cmp_cat_demo")
        d = tar[tar["categoria"] == cat]
        if not d.empty:
            col = paleta()
            fig = go.Figure(go.Bar(x=[nombre_ccaa(c) for c in d["ccaa"]], y=d["precio_referencia"],
                                   marker_color=[col["propia"] if c == p["ccaa"] else col["otras"] for c in d["ccaa"]],
                                   text=[f"{fmt_eur2(v)}/{nombre_limpio(u, 'u_')}" for v, u in zip(d["precio_referencia"], d["unidad"])],
                                   textposition="outside", textangle=0, cliponaxis=False,
                                   hovertemplate="%{x}: %{text}<extra></extra>"))
            fig.update_layout(height=300, title=t("tarifa_ref"), margin=dict(l=10, r=10, t=40, b=10),
                              yaxis=dict(tickformat=",.0f", title="€", range=[0, float(d["precio_referencia"].max()) * 1.2]))
            mostrar_fig(fig, a, key="graf_tarifas")
            if d["ilustrativo"].fillna(0).astype(int).any():
                a.caption("⚠️ " + t("aviso_ilustrativo"))
        vt = db.leer_vista("vw_coste_oculto")
        if not vt.empty:
            agg = vt.groupby("ccaa").agg(coste=("coste_neto", "sum"), personas=("id_paciente", "nunique")).reset_index()
            agg["por_persona"] = agg["coste"] / agg["personas"]
            col = paleta()
            fig = go.Figure(go.Bar(x=[nombre_ccaa(c) for c in agg["ccaa"]], y=agg["por_persona"],
                                   text=agg["por_persona"].map(fmt_eur), hovertemplate="%{x}: %{text}<extra></extra>",
                                   textposition="outside", textangle=0, cliponaxis=False,
                                   marker_color=[col["propia"] if c == p["ccaa"] else col["otras"] for c in agg["ccaa"]]))
            fig.update_layout(height=300, title=t("coste_medio_ccaa"), margin=dict(l=10, r=10, t=40, b=10),
                              yaxis=dict(tickformat=",.0f", title="€", range=[0, float(agg["por_persona"].max() or 1) * 1.2]))
            mostrar_fig(fig, b, key="graf_ccaa")
            b.caption("ℹ️ " + t("aviso_demo_ccaa"))

    with st.expander("📊 " + t("contexto_cifras")):
        filas = [
            (t("cx_coste_em"), f"{fmt_eur(ref.v('coste_em_leve'))} → {fmt_eur(ref.v('coste_em_grave'))}", ref.fuente("coste_em_leve")),
            (t("cx_coste_espana"), f"{ref.v('coste_em_espana_meur')} M€", ref.fuente("coste_em_espana_meur")),
            (t("cx_familias"), f"{fmt_eur(ref.v('familia_min'))} – {fmt_eur(ref.v('familia_max'))}", ref.fuente("familia_min")),
            (t("cx_cuidadores"), f"{ref.v('cuidadores_familiares_pct')} %", ref.fuente("cuidadores_familiares_pct")),
            (t("cx_ela_24h"), ref.v("ela_cuidados_mes"), ref.fuente("ela_cuidados_mes")),
            (t("cx_ela_cobertura"), f"{fmt_eur(ref.v('ela_ley_estatal_mes'))} / {ref.v('ela_extra_cat_mes')} €", ref.fuente("ela_extra_cat_mes")),
            (t("cx_muertes"), f"{ref.v('muertes_espera'):,}".replace(",", "."), ref.fuente("muertes_espera")),
            (t("cx_lista"), f"{ref.v('lista_espera'):,}".replace(",", "."), ref.fuente("lista_espera")),
            (t("cx_espera"), f"{ref.v('dias_espera_media')} / {ref.v('dias_ley')} / {ref.v('dias_pla_cura')}", ref.fuente("dias_espera_media")),
            (t("cx_em"), f"{ref.v('em_catalunya'):,}".replace(",", "."), ref.fuente("em_catalunya")),
            (t("cx_ela"), f"≈{ref.v('ela_catalunya')}", ref.fuente("ela_catalunya")),
        ]
        st.dataframe(pd.DataFrame(filas, columns=[t("cx_dato"), t("cx_valor"), t("fuente")]), hide_index=True, width="stretch")


# ------------------------------------------------------------------ PRIVACIDAD
def pagina_privacidad(p):
    st.header(t("priv_titulo"))
    st.write(t("priv_texto"))
    with st.form("consent"):
        # 1) Clima: informativo y siempre activo (es necesario para la previsión; no se guarda en la BBDD)
        st.toggle("🌤️ " + t("priv_clima_titulo"), value=True, disabled=True, key="priv_clima")
        st.caption(t("priv_clima_texto") + " " + t("priv_clima_nota"))
        # 2) Equipo médico: columna consiente_medico (alimenta vw_clinica_clima)
        med = st.toggle("🩺 " + t("priv_medico_titulo"), value=bool(p["consiente_medico"]))
        st.caption(t("priv_medico_texto"))
        # 3) Investigación: columna consiente_investigacion (exportación seudonimizada)
        inv = st.toggle("🔬 " + t("priv_inv_titulo"), value=bool(p["consiente_investigacion"]))
        st.caption(t("priv_inv_texto"))
        if st.form_submit_button(t("guardar")):
            db.actualizar_consentimientos(p["id_paciente"], med, inv)
            st.rerun()
    if p.get("fecha_consentimiento"):
        st.caption(t("consent_guardado", f=fmt_fecha(p["fecha_consentimiento"])))
    st.subheader(t("export_titulo"))
    st.write(t("export_texto"))
    anon = db.exportar_anonimizado()
    personas = anon["id_seudonimo"].nunique() if not anon.empty else 0
    st.caption(t("export_filas", n=len(anon), p=personas))
    st.download_button("⬇️ " + t("export_boton"), anon.to_csv(index=False).encode("utf-8"),
                       file_name="dema_millor_investigacion.csv", mime="text/csv", disabled=anon.empty)
    if not anon.empty:
        st.dataframe(anon.head(5), hide_index=True, width="stretch")
    st.info("🔐 " + t("priv_demo"))


# ------------------------------------------------------------------ CONECTOR BBDD
def pagina_conector():
    st.header(t("con_titulo"))
    st.write(t("con_texto"))
    info = db.info_motor()
    c = st.columns([1, 1, 3])
    c[0].metric(t("motor"), info["motor"])
    c[1].metric(t("driver"), info["driver"])
    c[2].text_input(t("url"), info["url"], disabled=True)
    if st.button("🔌 " + t("probar")):
        r = db.probar_conexion()
        (st.success(t("con_ok", ms=r["ms"], t=r["tablas"])) if r["ok"] else st.error(t("con_error", e=r["error"])))

    st.subheader(t("origen"))
    disponibles = db.origenes_disponibles()
    opciones = ["sqlite_demo", "mysql_local", "personalizada"]
    origen = st.radio(t("origen"), opciones, horizontal=True, label_visibility="collapsed",
                      format_func=lambda o: t(f"o_{o}"))
    url = None
    if origen == "personalizada":
        url = st.text_input(t("url_personalizada"), type="password", placeholder=t("url_ejemplo"))
    elif origen in disponibles:
        url = disponibles[origen]
        st.caption(db.url_enmascarada(url))
    else:
        st.caption(t("o_mysql_falta"))
    if st.button(t("conectar"), disabled=not url):
        r = db.probar_conexion(url)
        if r["ok"]:
            ss.db_url = url
            db.usar(url)
            st.success(t("conectado_a", u=db.url_enmascarada(url)))
            st.rerun()
        else:
            st.error(t("con_error", e=r["error"]))

    if not hay_esquema:
        if st.button("🛠️ " + t("crear_esquema"), type="primary"):
            db.sembrar_demo()
            st.success(t("esquema_creado"))
            st.rerun()
        return

    a, b = st.columns(2)
    a.markdown(f"**{t('filas')}**")
    a.dataframe(pd.DataFrame(db.contar_filas().items(), columns=["tabla", "filas"]), hide_index=True,
                width="stretch")
    b.markdown(f"**{t('vistas_pbi')}**")
    vista = b.selectbox("vista", list(db.VISTAS), label_visibility="collapsed")
    b.dataframe(db.leer_vista(vista).head(8), hide_index=True, width="stretch")

    st.subheader(t("tarifas_titulo"))
    subida = st.file_uploader(t("tarifas_subir"), type=["xlsx", "csv"])
    if subida is not None and ss.get("ult_subida") != (subida.name, subida.size):
        try:
            df = pd.read_csv(subida) if subida.name.endswith(".csv") else pd.read_excel(subida)
            n = db.reemplazar_tarifas(df)
            ss["ult_subida"] = (subida.name, subida.size)
            st.success(t("tarifas_ok", n=n))
        except Exception as ex:  # noqa: BLE001
            st.error(t("error", e=ex))
    tar = db.tarifas().drop(columns=["id"])
    st.dataframe(tar, hide_index=True, width="stretch")
    buf = io.BytesIO()
    tar.to_excel(buf, index=False)
    st.download_button("⬇️ " + t("tarifas_plantilla"), buf.getvalue(), file_name="tarifas_ccaa.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    with st.expander("♻️ " + t("reiniciar")):
        ok = st.checkbox(t("reiniciar_confirma"))
        if st.button(t("reiniciar"), disabled=not ok):
            db.sembrar_demo(forzar=True)
            st.rerun()


# ------------------------------------------------------------------ enrutado
if seccion == "conector" or not hay_esquema:
    pagina_conector()
elif paciente is None:
    st.info(t("sin_datos"))
elif seccion == "hoy":
    pagina_hoy(paciente)
elif seccion == "consulta":
    pagina_consulta(paciente)
elif seccion == "coste":
    pagina_coste(paciente)
elif seccion == "privacidad":
    pagina_privacidad(paciente)
