"""app.py · Demà, millor (Streamlit). Todo acceso a datos pasa por db.py.

Lanzar:  streamlit run app.py
"""
from __future__ import annotations

import hashlib
import io
import time
from collections import Counter
from datetime import date, timedelta

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

import db
import modelo
import referencias as ref
import riesgo  # solo para los disparadores descriptivos del histórico (Consulta)
import voz
from i18n import idioma, set_idioma, t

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


COLOR_NIVEL = {"bajo": "#1b7f3b", "medio": "#a35c00", "alto": "#b00020"}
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
.chip{background:#ffd400 !important;color:#000 !important}
.chip *{color:#000 !important}
[data-testid="stSlider"] [role="slider"]{width:1.6rem !important;height:1.6rem !important}
[data-testid="stMetric"],[data-testid="stExpander"] details,[data-testid="stVerticalBlockBorderWrapper"]{background:#000 !important;border:2px solid #fff !important}
.st-key-nav [data-testid="stBaseButton-secondary"]{background:#000 !important;border:3px solid #ffd400 !important}
.st-key-nav [data-testid="stBaseButton-secondary"] *{color:#ffd400 !important}
.st-key-nav [data-testid="stBaseButton-primary"]{background:#ffd400 !important;border:4px solid #fff !important}
[data-testid="stAlertContainer"]{background:#111 !important;border:2px solid #fff !important}
</style>"""
st.markdown(CSS_BASE + (CSS_ACCESIBLE if ss.accesible else ""), unsafe_allow_html=True)


def nombre_factor(codigo):
    return t(f"f_{codigo}")


def texto_nivel(n):
    return t(f"nivel_{n}")


def fmt_eur(x):
    return f"{x:,.0f} €".replace(",", ".")


def fmt_fecha(d):
    return pd.to_datetime(d).strftime("%d/%m/%Y")


# ------------------------------------------------------------------ comprobación de esquema
try:
    hay_esquema = db.esquema_existe()
except Exception as ex:  # noqa: BLE001
    hay_esquema = False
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


def tarjeta_riesgo(res, clima_man, p, modo):
    color = COLOR_NIVEL[res["nivel_riesgo"]]
    st.markdown(
        f"<div class='tarjeta-riesgo' style='background:{color}' role='status' aria-live='polite'>"
        f"<div>{t('manana')} · {t('riesgo_titulo')}</div>"
        f"<div class='pct'>{res['riesgo_pct']:.0f} %</div>"
        f"<div class='niv'>{texto_nivel(res['nivel_riesgo'])}</div></div>", unsafe_allow_html=True)
    if modo != "real":
        st.info(t("simulacion_aviso"))
    st.subheader(t("motivos"))
    if res["top2"]:
        for cod, pts in res["top2"]:
            st.markdown(f"<span class='chip'>{nombre_factor(cod)} · +{pts}</span>", unsafe_allow_html=True)
        st.markdown(f"**{t('ideas')}:** " + " ".join(t(f"i_{c}") for c, _ in res["top2"]))
        resto = res["factores"][2:]
        if resto:
            st.caption(", ".join(f"{nombre_factor(c)} (+{p_})" for c, p_ in resto))
    else:
        st.write(t("sin_motivos"))
    if res["derivar_neurologia"]:
        st.error("⚠️ " + t("aviso_24h"))
    if res["flag_no_explicado"]:
        st.warning("ℹ️ " + t("aviso_no_explicado"))
    st.caption(t("modelo_regla") if res.get("modelo_version", riesgo.MODELO_VERSION) == riesgo.MODELO_VERSION
               else f"{t('modelo_ml')} · {res['modelo_version']}")

    lectura = f"{t('riesgo_titulo')}: {res['riesgo_pct']:.0f} por ciento, {texto_nivel(res['nivel_riesgo'])}. "
    if res["top2"]:
        lectura += f"{t('motivos')}: " + ", ".join(nombre_factor(c) for c, _ in res["top2"]) + ". "
        lectura += " ".join(t(f"i_{c}") for c, _ in res["top2"])
    if res["derivar_neurologia"]:
        lectura += " " + t("aviso_24h")
    if res["flag_no_explicado"]:
        lectura += " " + t("aviso_no_explicado")
    voz.leer(lectura, idioma(), t("leer_voz"), key="tts_riesgo")

    if clima_man:
        st.markdown(f"**{t('clima_manana', ciudad=p['ciudad'])}**")
        c = st.columns(5)
        c[0].metric(t("m_maxmin"), f"{clima_man['temp_max']:.0f}° / {clima_man['temp_min']:.0f}°",
                    f"{clima_man['cambio_temp_24h']:+.1f} °C")
        c[1].metric(t("m_sensacion"), f"{clima_man['sensacion_termica_max']:.0f}°")
        c[2].metric(t("m_humedad"), f"{clima_man['humedad_media']:.0f} %")
        c[3].metric(t("m_presion"), f"{clima_man['presion_media']:.0f} hPa")
        c[4].metric(t("m_luz"), f"{clima_man['horas_luz']:.1f} h")


# ------------------------------------------------------------------ HOY
def racha(id_p):
    df = db.registros(id_p, date.today() - timedelta(days=90), date.today())
    fechas = set(df["fecha"]) if not df.empty else set()
    d = date.today() if date.today() in fechas else date.today() - timedelta(days=1)
    n = 0
    while d in fechas:
        n += 1
        d -= timedelta(days=1)
    return n


def pagina_hoy(p):
    hoy = date.today()
    id_p = p["id_paciente"]
    st.header(t("hoy_titulo"))
    n = racha(id_p)
    c1, c2 = st.columns([3, 2])
    c1.markdown(f"🔥 **{t('racha', n=n)}**")
    if n >= 7:
        c2.success("🏅 " + t("insignia"))

    existente = db.registros(id_p, hoy, hoy)
    existente = existente.iloc[0].to_dict() if not existente.empty else None
    clave = f"{id_p}_{hoy.isoformat()}"
    if ss.get("form_clave") != clave:  # nuevo perfil o nuevo día: precargar valores
        base = existente or DEFECTOS
        for campo in CAMPOS_REGISTRO:
            ss[f"f_{campo}"] = float(base[campo]) if campo == "horas_sueno" else int(base[campo])
        ss["f_duracion"] = (existente or {}).get("sintoma_duracion", "no")
        ss["canal"] = "tactil"
        ss["t0"] = time.time()
        ss["form_clave"] = clave
    if existente:
        st.info(t("ya_registrado"))

    with st.expander("🎙️ " + t("dictado_titulo"), expanded=ss.accesible):
        st.caption(t("dictado_ayuda"))
        val = voz.dictado(idioma(), t("dictado_titulo"), "…", t("dictado_no_soportado"),
                          key=f"dictado_{id_p}")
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

    with st.form("registro"):
        a, b = st.columns(2)
        a.slider(t("sintomas"), 0, 10, key="f_sintomas")
        a.slider(t("fatiga"), 0, 10, key="f_fatiga")
        a.slider(t("horas_sueno"), 0.0, 14.0, step=0.5, key="f_horas_sueno")
        b.slider(t("estres"), 0, 10, key="f_estres")
        b.slider(t("actividad_fisica"), 0, 10, key="f_actividad_fisica")
        b.radio(t("sintoma_duracion"), list(db.DURACIONES), key="f_duracion", horizontal=True,
                format_func=lambda d: t(f"dur_{d}"))
        horas = b.number_input(t("duracion_h"), min_value=0.0, max_value=720.0, value=None, step=1.0)
        enviado = st.form_submit_button("✅ " + t("guardar_registro"), width="stretch", type="primary")

    if enviado:
        segundos = round(time.time() - ss["t0"], 1)
        registro = {"id_paciente": id_p, "fecha": hoy, **{c: ss[f"f_{c}"] for c in CAMPOS_REGISTRO},
                    "sintoma_duracion": ss["f_duracion"], "duracion_sintoma_h": horas, "canal": ss["canal"],
                    "segundos_registro": segundos}
        try:
            db.guardar_registro(registro)
        except ValueError as ex:
            st.error(t("error", e=ex))
            return
        res, _ = contexto_prediccion(p, registro, modo_clima)
        if modo_clima == "real":
            db.guardar_prediccion(modelo.a_fila(res, id_p, hoy + timedelta(days=1)))
        st.success(t("registro_segundos", s=segundos))
        ss["t0"] = time.time()
        existente = registro

    if existente:
        res, clima_man = contexto_prediccion(p, existente, modo_clima)
        tarjeta_riesgo(res, clima_man, p, modo_clima)
    else:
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


def pagina_consulta(p):
    id_p = p["id_paciente"]
    st.header(t("consulta_titulo"))
    st.caption("👁️ " + t("misma_vista"))
    todos = db.registros(id_p)
    if todos.empty:
        st.info(t("sin_datos"))
        return
    c1, c2 = st.columns(2)
    desde = c1.date_input(t("desde"), value=min(todos["fecha"]), format="DD/MM/YYYY")
    hasta = c2.date_input(t("hasta"), value=date.today(), format="DD/MM/YYYY")
    df = db.registros_con_clima(id_p, desde - timedelta(days=6), hasta)
    if df.empty:
        st.info(t("sin_datos"))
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

    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_trace(go.Scatter(x=df["fecha"], y=df["sintomas"], name=t("sintomas").split("(")[0].strip(),
                             mode="lines+markers", line=dict(color="#1f4e79", width=3)), secondary_y=False)
    fig.add_trace(go.Scatter(x=df["fecha"], y=df["fatiga"], name=t("fatiga").split("(")[0].strip(),
                             mode="lines+markers", line=dict(color="#c0392b", width=3)), secondary_y=False)
    fig.add_trace(go.Bar(x=df["fecha"], y=df["riesgo_pct"] / 10, name=t("riesgo_previsto") + " ÷10",
                         marker_color="rgba(160,160,160,.35)",
                         customdata=df["riesgo_pct"], hovertemplate="%{customdata:.0f} %<extra></extra>"),
                  secondary_y=False)
    fig.add_trace(go.Scatter(x=df["fecha"], y=df["temp_media"], name=t("temp_media"), mode="lines",
                             line=dict(color="#e67e22", dash="dot", width=2)), secondary_y=True)
    con_d = df[df["disparadores"].map(len) > 0]
    fig.add_trace(go.Scatter(
        x=con_d["fecha"], y=[10.8] * len(con_d), mode="markers", name=t("desencadenantes"),
        marker=dict(symbol="triangle-down", size=14, color="#8e44ad"),
        text=[", ".join(nombre_factor(c) for c in d) for d in con_d["disparadores"]],
        hovertemplate="%{x|%d/%m}: %{text}<extra></extra>"), secondary_y=False)
    g24 = df[df["sintoma_duracion"] == "gt24"]
    if not g24.empty:
        fig.add_trace(go.Scatter(x=g24["fecha"], y=[11.6] * len(g24), mode="markers", name="> 24 h",
                                 marker=dict(symbol="x", size=16, color="#b00020")), secondary_y=False)
    ne = df[df["fecha"].isin(no_expl)]
    if not ne.empty:
        fig.add_trace(go.Scatter(x=ne["fecha"], y=[11.6] * len(ne), mode="markers", name=t("dias_no_explicados"),
                                 marker=dict(symbol="diamond-open", size=16, color="#000", line=dict(width=3))),
                      secondary_y=False)
    fig.update_yaxes(range=[0, 12.2], title_text="0–10", secondary_y=False)
    fig.update_yaxes(title_text="°C", secondary_y=True, showgrid=False)
    fig.update_layout(height=460, hovermode="x unified", legend=dict(orientation="h", y=-0.2),
                      margin=dict(l=10, r=10, t=30, b=10))
    st.plotly_chart(fig, width="stretch")

    st.subheader(t("resumen_periodo"))
    dificiles = df[df["fatiga"] >= 7]
    cont = Counter(c for d in dificiles["disparadores"] for c in d)
    m = st.columns(5)
    m[0].metric(t("dias_registrados"), len(df))
    m[1].metric(t("dias_dificiles"), len(dificiles))
    m[2].metric(t("desencadenante_frecuente"), nombre_factor(cont.most_common(1)[0][0]) if cont else "—")
    m[3].metric(t("dias_no_explicados"), len(ne))
    m[4].metric(t("dias_mas_24h"), len(g24))

    # Escalas
    st.subheader(t("escalas_titulo"))
    st.caption(t("escalas_ayuda"))
    esc = db.escalas(id_p)
    tend = tendencia_escalas(id_p)
    if not esc.empty:
        cols = st.columns(max(1, esc["escala"].nunique()))
        for col, (nombre, g) in zip(cols, esc.groupby("escala")):
            ult = g.iloc[-1]["puntuacion"]
            if nombre in tend:
                antes, ahora, _, _, tnd = tend[nombre]
                icono = {"empeora": "🔻", "mejora": "🔺", "estable": "➖"}[tnd]
                col.metric(t(nombre), f"{ahora:.0f}", f"{ahora - antes:+.0f} · {icono} {t('tendencia_' + tnd)}",
                           delta_color="normal" if tnd != "estable" else "off")
            else:
                col.metric(t(nombre), f"{ult:.0f}")
            fig_e = go.Figure(go.Scatter(x=g["fecha"], y=g["puntuacion"], mode="lines+markers+text",
                                         text=g["puntuacion"].map(lambda x: f"{x:.0f}"), textposition="top center"))
            fig_e.update_layout(height=200, margin=dict(l=10, r=10, t=10, b=10),
                                yaxis=dict(range=list(db.RANGO_ESCALA[nombre])))
            col.plotly_chart(fig_e, width="stretch", key=f"esc_{nombre}")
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

    if not g.empty:
        horas = g["horas_cuidado_familiar"].fillna(0).sum()
        m = st.columns(3)
        m[0].metric(t("gasto_total"), fmt_eur(g["importe"].sum()))
        m[1].metric(t("ayuda_total"), fmt_eur(g["ayuda_recibida"].sum()))
        m[2].metric(t("coste_neto"), fmt_eur(g["coste_neto"].sum()))
        m = st.columns(4)
        m[0].metric(t("horas_cuidado"), f"{horas:.0f} h")
        m[1].metric(t("valor_cuidado", ccaa=p["ccaa"]), fmt_eur(horas * tarifa_hora))
        m[2].metric(t("dias_baja"), int(g["dias_baja_laboral"].fillna(0).sum()))
        m[3].metric(t("coste_espera"), fmt_eur(vista.loc[vista["en_espera_ayuda"] == 1, "coste_neto"].sum()))

        gm = g.copy()
        gm["mes"] = pd.to_datetime(gm["fecha"]).dt.to_period("M").astype(str)
        gm["valor"] = gm["coste_neto"]  # solo € de bolsillo (las horas se valoran aparte)
        piv = gm.groupby(["mes", "categoria"])["valor"].sum().reset_index()
        fig = go.Figure()
        colores = {"fisioterapia": "#1f4e79", "desplazamientos": "#e67e22", "adaptaciones": "#8e44ad",
                   "cuidados_informales": "#16a085"}
        for cat in db.CATEGORIAS_GASTO:
            d = piv[piv["categoria"] == cat]
            fig.add_trace(go.Bar(x=d["mes"], y=d["valor"], name=t(f"c_{cat}"), marker_color=colores[cat]))
        fig.update_layout(barmode="stack", height=320, title=t("por_mes"), margin=dict(l=10, r=10, t=40, b=10),
                          legend=dict(orientation="h", y=-0.25), yaxis_title="€")
        st.plotly_chart(fig, width="stretch")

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
        st.plotly_chart(fig, width="stretch")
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

    # Comparativa CCAA
    st.subheader(t("comparativa_titulo"))
    a, b = st.columns(2)
    cat = a.selectbox(t("categoria"), db.CATEGORIAS_GASTO, format_func=lambda x: t(f"c_{x}"), key="cmp_cat")
    d = tar[tar["categoria"] == cat]
    if not d.empty:
        fig = go.Figure(go.Bar(x=d["ccaa"], y=d["precio_referencia"],
                               marker_color=["#1f4e79" if c == p["ccaa"] else "#9fb6cd" for c in d["ccaa"]],
                               text=[f"{v:.2f} €/{u}" for v, u in zip(d["precio_referencia"], d["unidad"])]))
        fig.update_layout(height=280, title=t("tarifa_ref"), margin=dict(l=10, r=10, t=40, b=10))
        a.plotly_chart(fig, width="stretch")
        if d["ilustrativo"].fillna(0).astype(int).any():
            a.caption("⚠️ " + t("aviso_ilustrativo"))
    vt = db.leer_vista("vw_coste_oculto")
    if not vt.empty:
        agg = vt.groupby("ccaa").agg(coste=("coste_neto", "sum"), personas=("id_paciente", "nunique")).reset_index()
        agg["por_persona"] = agg["coste"] / agg["personas"]
        fig = go.Figure(go.Bar(x=agg["ccaa"], y=agg["por_persona"], text=agg["por_persona"].map(fmt_eur),
                               marker_color=["#c0392b" if c == p["ccaa"] else "#e6a5a0" for c in agg["ccaa"]]))
        fig.update_layout(height=280, title=t("coste_medio_ccaa"), margin=dict(l=10, r=10, t=40, b=10))
        b.plotly_chart(fig, width="stretch")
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
        med = st.toggle(t("consiente_medico"), value=bool(p["consiente_medico"]))
        inv = st.toggle(t("consiente_investigacion"), value=bool(p["consiente_investigacion"]))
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
