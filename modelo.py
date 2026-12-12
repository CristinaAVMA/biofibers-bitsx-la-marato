"""modelo.py · Fase 3: modelo personal, interpretable y explicable por paciente (sustituye a riesgo.py).

Misma interfaz que riesgo.py para la app:
    m = modelo.entrenar_todos()                         # {id_paciente: ModeloPaciente}
    res = modelo.calcular(m, id_p, registro_hoy, historial, clima_hoy, clima_manana)
    fila = modelo.a_fila(res, id_p, fecha_objetivo)      # para la tabla predicciones
res = {riesgo_pct, nivel_riesgo, factores, top2, flag_no_explicado, derivar_neurologia, modelo_version}

Solo numpy (sin scikit-learn: el control de aplicaciones de Windows lo bloquea en el PC de la demo).

Qué predice: si MAÑANA (T+1) será un "día peor" para ESA persona, es decir, si el máximo de síntomas y
fatiga de T+1 supera en ≥ 2 puntos su mediana personal de los 28 días anteriores. No diagnostica brotes.

Cómo (válido para cualquier id_paciente, sin reglas por nombre):
  · Variables: las columnas numéricas reales de registros_diarios (día T) y clima_diario (día T+1), más las
    derivadas de abajo. Las columnas nuevas del esquema entran solas.
  · Nivel habitual (mediana de 28 días, la misma que define el "día peor") como variable de CONTROL, y
    cuánto pasa de 8 (a partir de ahí, +2 puntos ya no caben en la escala 0–10). En un verano largo lo
    habitual sube hasta casi 10 y es difícil superarlo: sin este control el modelo aprendía que el calor o la
    noche tropical protegen. La fatiga de hoy entra como diferencia frente a lo habitual.
  · Colinealidad: temp_max, temp_min, temp_media y sensación térmica se mueven juntas (r ≈ 0,99). Se resumen
    en dos variables con los umbrales de CLAUDE.md §6: grados de calor (sensación > 30) y de frío (mínima < 5).
    Además se quita, con los datos de entrenamiento, toda variable con |r| > 0,85 respecto a otra ya elegida.
  · Signo clínico: los desencadenantes con apoyo en CLAUDE.md §6 (calor, noche tropical, cambio brusco, estrés,
    poco sueño…) pueden sumar riesgo o no pesar nada, pero no restarlo (SIGNO). Es un supuesto clínico, no un
    hallazgo de los datos: un coeficiente 0 significa "en esta persona no se ve efecto".
  · Desbalanceo: los días peores son ~10–20 %. Se entrena con pesos de clase balanceados (cada clase pesa
    lo mismo) y luego se corrige el intercepto con la prevalencia real, para que el % mostrado siga siendo
    una probabilidad honesta.
  · Regularización L2 elegida por validación temporal interna (rejilla de C).
  · Umbral de decisión personal: el nivel "medio" empieza en el umbral que mejor equilibra sensibilidad y
    especificidad (índice de Youden) en validación temporal; "alto" a medio camino entre ese umbral y 100 %.
  · Evaluación temporal por ORIGEN MÓVIL: la segunda mitad del histórico se parte en 5 tramos seguidos;
    cada tramo se predice con un modelo entrenado solo con el pasado (C y umbral elegidos también solo con
    ese pasado). Las métricas se calculan sobre todos los tramos juntos, no sobre un único 20 % que puede
    tener 1–2 días peores.
  · Explicación LOCAL: para el día concreto, cuántos puntos sube el riesgo cada factor frente al día
    "típico" de la persona (riesgo real menos riesgo con ese factor en su valor medio).
  · Alerta médica: un síntoma > 24 h activa SIEMPRE el aviso de contactar con neurología.
  · Fallback seguro a riesgo.py (regla_v0) con pocos datos, una sola clase o cualquier error.

Uso por consola:  python modelo.py      (métricas por perfil + coherencia de factores + ejemplos)
"""
from __future__ import annotations

import math
import statistics
import sys
from dataclasses import dataclass, field
from datetime import timedelta

import numpy as np
import pandas as pd

import db
import riesgo

MODELO_VERSION = "logreg_np_v1"
MIN_FILAS = 60          # ejemplos (pares T → T+1) mínimos para entrenar un modelo personal
MIN_POSITIVOS = 8       # días peores mínimos en el histórico
VENTANA_BASE = 28       # días para la mediana personal
UMBRAL_PEOR = 2         # puntos por encima de la mediana personal = "día peor"
REJILLA_C = (0.03, 0.1, 0.3, 1.0)   # inversa de la penalización L2
MAX_CORR = 0.85         # |r| máximo entre dos variables del modelo
TRAMOS_EVAL = 5         # tramos de la evaluación por origen móvil
TRAMOS_INTERNOS = 3     # tramos de la validación interna (elegir C y umbral)

# Columnas que NO son variables predictoras (identificadores, metadatos o texto)
_EXCLUIR = {"id", "id_paciente", "fecha", "creado_en", "segundos_registro", "duracion_sintoma_h", "fuente"}


def _numericas(tabla) -> list[str]:
    out = []
    for c in tabla.columns:
        if c.name in _EXCLUIR:
            continue
        try:
            if c.type.python_type in (int, float):
                out.append(c.name)
        except NotImplementedError:
            pass
    return out


VARS_REGISTRO = _numericas(db.registros_diarios)   # sintomas, fatiga, horas_sueno, estres, actividad_fisica
VARS_CLIMA = _numericas(db.clima_diario)           # temp_max … noche_tropical (clima de MAÑANA)
VARS_DERIVADAS = ["nivel_habitual", "cerca_del_techo", "fatiga_sobre_nivel", "sueno_de_7d", "man_grados_calor",
                  "man_grados_frio", "abs_cambio_temp_24h"]
# Columnas que ya están representadas por una derivada (usarlas a la vez solo añade colinealidad)
_RESUMIDAS = {"sintomas", "fatiga", "man_temp_max", "man_temp_min", "man_temp_media", "man_sensacion_termica_max",
              "man_cambio_temp_24h"}
VARIABLES = [v for v in VARS_REGISTRO + [f"man_{c}" for c in VARS_CLIMA] if v not in _RESUMIDAS] + VARS_DERIVADAS
UMBRAL_CALOR, UMBRAL_FRIO = 30.0, 5.0   # los mismos que la regla (CLAUDE.md §6)

# Sentido clínico permitido: +1 = solo puede subir el riesgo, -1 = solo puede bajarlo. Sin entrada = libre.
SIGNO = {"fatiga_sobre_nivel": 1, "estres": 1, "actividad_fisica": 1, "horas_sueno": -1, "sueno_de_7d": 1,
         "man_grados_calor": 1, "man_grados_frio": 1, "man_noche_tropical": 1, "abs_cambio_temp_24h": 1,
         "man_variabilidad_temp_7d": 1, "man_horas_luz": -1}

# Orden de preferencia al podar colinealidad: la primera de cada grupo correlacionado se queda.
# Las columnas nuevas del esquema que no estén aquí van al final (se usan si no son redundantes).
_PREFERENCIA = ["nivel_habitual", "fatiga_sobre_nivel", "cerca_del_techo", "estres", "horas_sueno", "actividad_fisica",
                "sueno_de_7d",
                "man_grados_calor", "man_noche_tropical", "abs_cambio_temp_24h", "man_grados_frio",
                "man_variabilidad_temp_7d", "man_humedad_media", "man_presion_media", "man_amplitud_termica_dia",
                "man_horas_luz"]
ORDEN = [v for v in _PREFERENCIA if v in VARIABLES] + [v for v in VARIABLES if v not in _PREFERENCIA]


def _factor(var: str, z: float, fila: dict) -> str | None:
    """Traduce una variable (y el sentido de su desviación) a un factor comprensible (códigos de i18n)."""
    v = var.removeprefix("man_")
    alto = z > 0
    if v in ("nivel_habitual", "cerca_del_techo"):
        return None  # variables de control: no son desencadenantes
    if v == "fatiga_sobre_nivel":
        return "fatiga_arrastrada" if alto else None
    if v == "horas_sueno":
        return "poco_sueno" if not alto else None
    if v == "sueno_de_7d":
        return "sueno_irregular" if alto else None
    if v == "estres":
        return "estres_alto" if alto else None
    if v == "actividad_fisica":
        return "exceso_actividad" if alto else None
    if v == "abs_cambio_temp_24h":
        return "cambio_brusco" if alto else None
    if v == "variabilidad_temp_7d":
        return "temp_inestable" if alto else None
    if v == "grados_calor":
        return "calor" if alto else None
    if v == "grados_frio":
        return "primer_frio" if alto else None
    if v == "noche_tropical":
        return "noche_tropical" if alto else None
    if v == "humedad_media":
        return "calor_humedo" if alto and (fila.get("man_temp_max") or 0) >= 25 else "humedad"
    if v == "amplitud_termica_dia":
        return "amplitud" if alto else None
    if v == "presion_media":
        return "presion"
    if v == "horas_luz":
        return "horas_luz" if not alto else None
    return v  # una columna nueva del esquema: se muestra con su nombre hasta que tenga texto en i18n


# --------------------------------------------------------------------------------------------
# Regresión logística ponderada con L2 y signo acotado (numpy puro: IRLS + descenso por coordenadas)
# --------------------------------------------------------------------------------------------
class LogRegNumpy:
    def __init__(self, C: float = 0.3, balanceada: bool = True):
        self.C, self.balanceada = C, balanceada

    def fit(self, X: np.ndarray, y: np.ndarray, signos: list[int] | None = None):
        y = y.astype(float)
        self.media_, self.escala_ = X.mean(0), X.std(0)
        self.escala_[self.escala_ == 0] = 1
        Z = np.c_[np.ones(len(X)), (X - self.media_) / self.escala_]
        self.prevalencia_ = float(np.clip(y.mean(), 1e-3, 1 - 1e-3))
        if self.balanceada:  # cada clase suma el mismo peso total
            peso = np.where(y == 1, 0.5 / self.prevalencia_, 0.5 / (1 - self.prevalencia_))
        else:
            peso = np.ones(len(y))
        lam = np.eye(Z.shape[1]) / self.C
        lam[0, 0] = 0  # el intercepto no se penaliza
        w = np.zeros(Z.shape[1])
        sg = np.r_[0, signos if signos is not None else np.zeros(X.shape[1])]
        lo, hi = np.where(sg > 0, 0.0, -np.inf), np.where(sg < 0, 0.0, np.inf)
        for _ in range(100):
            p = 1 / (1 + np.exp(-np.clip(Z @ w, -30, 30)))
            H = Z.T @ (Z * (peso * p * (1 - p))[:, None]) + lam
            g = Z.T @ (peso * (p - y)) + lam @ w
            nuevo, grad = w.copy(), g.copy()     # problema cuadrático local con cotas
            for _ in range(500):
                mayor = 0.0
                for j in range(len(w)):
                    v = min(hi[j], max(lo[j], nuevo[j] - grad[j] / H[j, j]))
                    d = v - nuevo[j]
                    if d:
                        nuevo[j] = v
                        grad += H[:, j] * d
                        mayor = max(mayor, abs(d))
                if mayor < 1e-9:
                    break
            paso = np.abs(nuevo - w).max()
            w = nuevo
            if paso < 1e-7:
                break
        self.coef_ = w[1:]
        # Corrección del intercepto: con clases balanceadas el modelo "cree" que la prevalencia es 50 %;
        # se devuelve a la prevalencia real para que la probabilidad sea honesta (corrección de priors).
        self.intercept_ = w[0] + (math.log(self.prevalencia_ / (1 - self.prevalencia_)) if self.balanceada else 0.0)
        return self

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        logit = self.intercept_ + ((X - self.media_) / self.escala_) @ self.coef_
        p = 1 / (1 + np.exp(-np.clip(logit, -30, 30)))
        return np.c_[1 - p, p]


# --------------------------------------------------------------------------------------------
# Construcción de ejemplos
# --------------------------------------------------------------------------------------------
def _sigmoide(x):
    return 1 / (1 + math.exp(-max(-30.0, min(30.0, x))))


def _num(v, defecto=np.nan):
    try:
        return defecto if v is None or v != v else float(v)
    except (TypeError, ValueError):
        return defecto


def _fila_variables(registro: dict, historial: list[dict], clima_manana: dict | None, habitual: float) -> dict:
    """Variables de un día: registro de T + clima de T+1 + derivadas. Sirve igual para entrenar y en vivo.
    historial = últimos 7 días (incluido T); habitual = mediana personal de 28 días (incluido T)."""
    f = {c: _num(registro.get(c)) for c in VARS_REGISTRO}
    for c in VARS_CLIMA:
        f[f"man_{c}"] = _num((clima_manana or {}).get(c))
    horas = [h for h in (_num(x.get("horas_sueno")) for x in historial) if not np.isnan(h)]
    f["sueno_de_7d"] = statistics.pstdev(horas) if len(horas) >= 2 else 0.0
    f["nivel_habitual"] = habitual
    f["cerca_del_techo"] = max(0.0, habitual - (10 - UMBRAL_PEOR))
    f["fatiga_sobre_nivel"] = _peor(registro) - habitual
    sens, tmin = f.get("man_sensacion_termica_max", np.nan), f.get("man_temp_min", np.nan)
    f["man_grados_calor"] = max(0.0, sens - UMBRAL_CALOR) if not np.isnan(sens) else np.nan
    f["man_grados_frio"] = max(0.0, UMBRAL_FRIO - tmin) if not np.isnan(tmin) else np.nan
    cambio = f.get("man_cambio_temp_24h", np.nan)
    f["abs_cambio_temp_24h"] = abs(cambio) if not np.isnan(cambio) else np.nan
    return f


def _peor(r: dict) -> float:
    return max(_num(r.get("sintomas"), 0), _num(r.get("fatiga"), 0))


def _habitual(por_fecha: dict, d) -> tuple[float, int]:
    """(mediana de síntomas/fatiga de los 28 días que acaban en d, nº de días con registro)."""
    previos = [_peor(por_fecha[d - timedelta(days=k)]) for k in range(VENTANA_BASE)
               if d - timedelta(days=k) in por_fecha]
    return (statistics.median(previos) if previos else np.nan), len(previos)


def construir_ejemplos(id_paciente: int) -> pd.DataFrame:
    """Un ejemplo por cada registro de T que tenga registro en T+1 y clima de T+1. Ordenado por fecha."""
    p = db.obtener_paciente(id_paciente)
    regs = db.registros(id_paciente)
    if p is None or regs.empty:
        return pd.DataFrame()
    cli = db.clima(p["ciudad"], min(regs["fecha"]), max(regs["fecha"]) + timedelta(days=1))
    clima_por_fecha = {r["fecha"]: r for r in cli.to_dict("records")}
    por_fecha = {r["fecha"]: r for r in regs.to_dict("records")}
    filas = []
    for d, r in sorted(por_fecha.items()):
        man = d + timedelta(days=1)
        if man not in por_fecha or man not in clima_por_fecha:
            continue
        habitual, n_previos = _habitual(por_fecha, d)
        if n_previos < 7:
            continue
        hist = [por_fecha[d - timedelta(days=k)] for k in range(6, -1, -1) if d - timedelta(days=k) in por_fecha]
        f = _fila_variables(r, hist, clima_por_fecha[man], habitual)
        f["fecha"] = d
        f["y"] = int(_peor(por_fecha[man]) - habitual >= UMBRAL_PEOR)
        f["riesgo_regla"] = riesgo.calcular(r, hist, clima_por_fecha.get(d), clima_por_fecha[man])["riesgo_pct"]
        filas.append(f)
    return pd.DataFrame(filas)


# --------------------------------------------------------------------------------------------
# Métricas y validación temporal
# --------------------------------------------------------------------------------------------
def _auc(y, s) -> float | None:
    y, s = np.asarray(y), np.asarray(s, dtype=float)
    pos, neg = s[y == 1], s[y == 0]
    if len(pos) == 0 or len(neg) == 0:
        return None
    rangos = pd.Series(np.r_[pos, neg]).rank().to_numpy()
    return float((rangos[:len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))


def _sens_espec(y, prob, umbral) -> tuple[float, float]:
    y, pred = np.asarray(y), (np.asarray(prob) >= umbral).astype(int)
    sens = float(pred[y == 1].mean()) if (y == 1).any() else float("nan")
    espec = float(1 - pred[y == 0].mean()) if (y == 0).any() else float("nan")
    return sens, espec


def _umbral_youden(y, prob) -> float:
    """Umbral que maximiza sensibilidad + especificidad − 1, acotado entre 5 % y 60 %."""
    y, prob = np.asarray(y), np.asarray(prob)
    if (y == 1).sum() == 0 or (y == 0).sum() == 0:
        return 0.5
    candidatos = np.unique(np.quantile(prob, np.linspace(0.05, 0.95, 37)))
    mejor, umbral = -1.0, 0.5
    for u in candidatos:
        s, e = _sens_espec(y, prob, u)
        if s + e - 1 > mejor:
            mejor, umbral = s + e - 1, float(u)
    return float(np.clip(umbral, 0.05, 0.6))


def seleccionar_variables(X: pd.DataFrame) -> list[str]:
    """Poda de colinealidad: recorre ORDEN y descarta lo constante o con |r| > MAX_CORR con algo ya elegido."""
    corr = X.corr().abs()
    elegidas: list[str] = []
    for v in ORDEN:
        if v not in X.columns or X[v].isna().all() or not (X[v].std() > 0):
            continue
        if all(not (corr.loc[v, e] > MAX_CORR) for e in elegidas):
            elegidas.append(v)
    return elegidas


def _bloques(n: int, inicio: int, k: int) -> list[tuple[int, int]]:
    """k tramos consecutivos de [inicio, n): devuelve (desde, hasta)."""
    bordes = np.linspace(inicio, n, k + 1).astype(int)
    return [(int(a), int(b)) for a, b in zip(bordes[:-1], bordes[1:]) if b > a]


def _ajustar(X: pd.DataFrame, y: np.ndarray, C: float):
    vars_ = seleccionar_variables(X)
    relleno = X[vars_].mean().fillna(0)
    est = LogRegNumpy(C=C).fit(X[vars_].fillna(relleno).to_numpy(float), y, [SIGNO.get(v, 0) for v in vars_])
    return est, vars_, relleno.to_dict()


def _predecir(est, vars_, relleno, X: pd.DataFrame) -> np.ndarray:
    return est.predict_proba(X[vars_].fillna(pd.Series(relleno)).to_numpy(float))[:, 1]


def _elegir_hiperparametros(X: pd.DataFrame, y: np.ndarray) -> tuple[float, float]:
    """C y umbral por validación temporal interna (origen móvil sobre el último 40 % de estos datos)."""
    n = len(y)
    bloques = _bloques(n, int(n * 0.6), TRAMOS_INTERNOS)
    mejor_auc, mejor_c, oof = -1.0, 0.3, None
    for C in REJILLA_C:
        probs, ys = [], []
        for a, b in bloques:
            if len(np.unique(y[:a])) < 2:
                continue
            est, vars_, relleno = _ajustar(X.iloc[:a], y[:a], C)
            probs.append(_predecir(est, vars_, relleno, X.iloc[a:b]))
            ys.append(y[a:b])
        if not probs:
            continue
        p_, y_ = np.concatenate(probs), np.concatenate(ys)
        auc = _auc(y_, p_)
        if auc is not None and auc > mejor_auc + 1e-6:
            mejor_auc, mejor_c, oof = auc, C, (y_, p_)
    umbral = _umbral_youden(*oof) if oof else 0.5
    return mejor_c, umbral


def evaluar_temporal(ej: pd.DataFrame) -> dict:
    """Origen móvil: la 2.ª mitad en TRAMOS_EVAL tramos; cada uno se predice con un modelo (C, umbral y
    variables) elegido solo con el pasado. Métricas sobre todos los tramos juntos."""
    X, y = ej[VARIABLES].astype(float), ej["y"].to_numpy()
    probs, ys, regla, umbrales, por_tramo = [], [], [], [], []
    for a, b in _bloques(len(y), len(y) // 2, TRAMOS_EVAL):
        if len(np.unique(y[:a])) < 2:
            continue
        C, u = _elegir_hiperparametros(X.iloc[:a], y[:a])
        est, vars_, relleno = _ajustar(X.iloc[:a], y[:a], C)
        p = _predecir(est, vars_, relleno, X.iloc[a:b])
        probs.append(p)
        ys.append(y[a:b])
        regla.append(ej["riesgo_regla"].to_numpy()[a:b])
        umbrales.append(np.full(b - a, u))
        por_tramo.append({"desde": str(ej["fecha"].iloc[a]), "hasta": str(ej["fecha"].iloc[b - 1]),
                          "positivos": int(y[a:b].sum()), "auc": _auc(y[a:b], p)})
    if not probs:
        return {}
    p, yy, r, uu = map(np.concatenate, (probs, ys, regla, umbrales))
    pred = (p >= uu).astype(int)
    sens = float(pred[yy == 1].mean()) if (yy == 1).any() else float("nan")
    espec = float(1 - pred[yy == 0].mean()) if (yy == 0).any() else float("nan")
    s_r, e_r = _sens_espec(yy, r, 35)
    return {"n_test": int(len(yy)), "positivos": int(yy.sum()), "prevalencia": float(yy.mean()),
            "auc": _auc(yy, p), "auc_regla": _auc(yy, r), "brier": float(np.mean((p - yy) ** 2)),
            "sensibilidad": sens, "especificidad": espec, "exactitud_equilibrada": (sens + espec) / 2,
            "sens_regla": s_r, "espec_regla": e_r, "tramos": por_tramo,
            "desde_test": por_tramo[0]["desde"], "hasta_test": por_tramo[-1]["hasta"]}


# --------------------------------------------------------------------------------------------
# Modelo por paciente
# --------------------------------------------------------------------------------------------
@dataclass
class ModeloPaciente:
    id_paciente: int
    usa_regla: bool = True
    motivo: str = ""
    estimador: object = None
    variables: list = field(default_factory=list)
    medias_relleno: dict = field(default_factory=dict)
    metricas: dict = field(default_factory=dict)
    n_filas: int = 0
    C: float = 0.3
    umbral_medio: float = 0.35
    umbral_alto: float = 0.65

    @property
    def version(self) -> str:
        return riesgo.MODELO_VERSION if self.usa_regla else MODELO_VERSION


def entrenar(id_paciente: int, evaluar: bool = True) -> ModeloPaciente:
    m = ModeloPaciente(id_paciente)
    try:
        ej = construir_ejemplos(id_paciente)
        m.n_filas = len(ej)
        if len(ej) < MIN_FILAS:
            m.motivo = f"pocos registros ({len(ej)} < {MIN_FILAS})"
            return m
        if ej["y"].nunique() < 2 or ej["y"].sum() < MIN_POSITIVOS:
            m.motivo = f"una sola clase o pocos días peores ({int(ej['y'].sum())})"
            return m
        if evaluar:
            m.metricas = evaluar_temporal(ej)
        X, y = ej[VARIABLES].astype(float), ej["y"].to_numpy()
        m.C, m.umbral_medio = _elegir_hiperparametros(X, y)
        m.umbral_alto = m.umbral_medio + (1 - m.umbral_medio) / 2
        m.estimador, m.variables, m.medias_relleno = _ajustar(X, y, m.C)  # modelo final: todo el histórico
        m.usa_regla = False
    except Exception as ex:  # noqa: BLE001  (fallback seguro: nunca rompe la app)
        m.usa_regla, m.motivo = True, f"error al entrenar: {str(ex).splitlines()[0][:120]}"
    return m


def entrenar_todos(evaluar: bool = False) -> dict[int, ModeloPaciente]:
    """La app no necesita la evaluación (es lo más lento); python modelo.py sí la calcula."""
    pac = db.listar_pacientes()
    return {int(i): entrenar(int(i), evaluar) for i in pac["id_paciente"]} if not pac.empty else {}


def _probabilidad_y_explicacion(m: ModeloPaciente, fila: dict) -> tuple[float, list[tuple[str, int]]]:
    x = np.array([fila.get(v, np.nan) for v in m.variables], dtype=float)
    x = np.where(np.isnan(x), [m.medias_relleno[v] for v in m.variables], x)
    est = m.estimador
    z = (x - est.media_) / est.escala_
    aporte = est.coef_ * z                       # log-odds de cada variable frente al día típico
    logit = est.intercept_ + aporte.sum()
    p = _sigmoide(logit)
    grupos: dict[str, float] = {}
    for v, a, zi in zip(m.variables, aporte, z):
        cod = _factor(v, zi, fila)
        if cod is not None:
            grupos[cod] = grupos.get(cod, 0.0) + a
    # Contribución local en puntos: riesgo real menos riesgo con ese factor en su valor típico
    factores = [(cod, int(round(100 * (p - _sigmoide(logit - a))))) for cod, a in grupos.items()]
    factores = sorted([f for f in factores if f[1] >= 1], key=lambda f: -f[1])
    return p, factores


def _registros_28d(id_paciente: int, registro_hoy: dict, historial: list[dict]) -> tuple[dict, object]:
    """{fecha: registro} de los últimos 28 días (+1, para poder mirar el día anterior) y la fecha de T.
    El registro de hoy y el historial recibidos mandan sobre lo guardado (pueden no estar guardados aún)."""
    fecha = registro_hoy.get("fecha") or max(x["fecha"] for x in historial if x.get("fecha"))
    regs = db.registros(int(id_paciente), fecha - timedelta(days=VENTANA_BASE), fecha)
    por_fecha = {r["fecha"]: r for r in regs.to_dict("records")}
    por_fecha.update({x["fecha"]: x for x in historial if x.get("fecha")})
    por_fecha[fecha] = registro_hoy
    return por_fecha, fecha


def calcular(modelos: dict, id_paciente: int, registro_hoy: dict, historial: list[dict],
             clima_hoy: dict | None, clima_manana: dict | None) -> dict:
    """Predicción T+1 explicada. Misma salida que riesgo.calcular (+ modelo_version)."""
    m = modelos.get(int(id_paciente)) if modelos else None
    derivar = registro_hoy.get("sintoma_duracion") == "gt24" or (_num(registro_hoy.get("duracion_sintoma_h"), 0) > 24)
    if m is None or m.usa_regla or clima_manana is None:
        res = riesgo.calcular(registro_hoy, historial, clima_hoy, clima_manana)
        return {**res, "derivar_neurologia": derivar, "modelo_version": riesgo.MODELO_VERSION,
                "motivo_regla": m.motivo if m else "sin modelo"}
    try:
        por_fecha, fecha = _registros_28d(id_paciente, registro_hoy, historial)
        fila = _fila_variables(registro_hoy, historial, clima_manana, _habitual(por_fecha, fecha)[0])
        p, factores = _probabilidad_y_explicacion(m, fila)
        pct = float(round(min(riesgo.TOPE, max(1.0, 100 * p))))
        nivel = "bajo" if p < m.umbral_medio else ("medio" if p < m.umbral_alto else "alto")
        return {"riesgo_pct": pct, "nivel_riesgo": nivel, "factores": factores, "top2": factores[:2],
                "flag_no_explicado": _no_explicado(m, registro_hoy, historial, clima_hoy, por_fecha),
                "derivar_neurologia": derivar,  # la alerta médica va POR ENCIMA del modelo
                "modelo_version": MODELO_VERSION, "metricas": m.metricas}
    except Exception:  # noqa: BLE001
        res = riesgo.calcular(registro_hoy, historial, clima_hoy, clima_manana)
        return {**res, "derivar_neurologia": derivar, "modelo_version": riesgo.MODELO_VERSION}


def _no_explicado(m: ModeloPaciente, registro_hoy: dict, historial: list[dict], clima_hoy: dict | None,
                  por_fecha: dict) -> bool:
    """Salto importante hoy (≥ 6 y ≥ 3 sobre la media de 7 días) que el modelo NO esperaba (por debajo de
    su umbral personal) con el registro de ayer y el clima de hoy. Sin registro de ayer, criterio de la regla."""
    previos = [x for x in historial if x.get("fecha") != registro_hoy.get("fecha")]
    if len(previos) < 3:
        return False
    hoy_v = _peor(registro_hoy)
    if not (hoy_v >= 6 and hoy_v - statistics.mean(_peor(x) for x in previos) >= 3):
        return False
    fecha = registro_hoy.get("fecha")
    ayer = next((x for x in previos if fecha and x.get("fecha") == fecha - timedelta(days=1)), None)
    if ayer is None or clima_hoy is None:
        return riesgo.empeoramiento_no_explicado(registro_hoy, historial, clima_hoy)
    hist_ayer = [x for x in previos if x.get("fecha") and x["fecha"] <= ayer["fecha"]][-7:]
    p_esperada, _ = _probabilidad_y_explicacion(m, _fila_variables(ayer, hist_ayer, clima_hoy, _habitual(por_fecha, ayer["fecha"])[0]))
    return bool(p_esperada < m.umbral_medio)


def a_fila(res: dict, id_paciente: int, fecha_objetivo) -> dict:
    fila = riesgo.a_fila(res, id_paciente, fecha_objetivo)
    fila["modelo_version"] = res.get("modelo_version", riesgo.MODELO_VERSION)
    for k in ("factor_1_peso", "factor_2_peso"):
        if fila[k] is not None:
            fila[k] = float(fila[k])
    return fila


def escenario(nombre: str, clima_hoy: dict | None) -> dict | None:
    """Modo Demo Clima: los mismos escenarios de riesgo.py (nunca se guardan)."""
    return riesgo.escenario(nombre, clima_hoy)


# --------------------------------------------------------------------------------------------
def coherencia(m: ModeloPaciente, regs: pd.DataFrame, clima_por_fecha: dict) -> tuple[list[str], list[str]]:
    """Sentido clínico (genérico) de los escenarios del Modo Demo Clima en todos los días TEMPLADOS del
    histórico (sin calor, noche tropical ni frío: si no, "simular frío" en agosto quita el calor y es
    correcto que baje el riesgo). Devuelve (avisos, datos): es aviso si el escenario baja el riesgo > 1 punto
    en más del 5 % de los días; el resto es información (en quien pesa más el estrés, el clima no sale)."""
    filas = regs.to_dict("records")
    por_fecha = {f["fecha"]: f for f in filas}
    avisos, datos = [], []
    for nombre in ("tropical", "frio"):
        termicos = {"cambio_brusco", "temp_inestable", "amplitud"}
        termicos |= {"calor", "noche_tropical", "calor_humedo"} if nombre == "tropical" else {"primer_frio"}
        difs, con_clima = [], 0
        for k in range(6, len(filas)):
            reg, hist, ch = filas[k], filas[k - 6:k + 1], clima_por_fecha.get(filas[k]["fecha"])
            if ch is None or ch["noche_tropical"] or ch["sensacion_termica_max"] >= UMBRAL_CALOR \
                    or ch["temp_min"] <= UMBRAL_FRIO:
                continue
            hab = _habitual(por_fecha, reg["fecha"])[0]
            p0, _ = _probabilidad_y_explicacion(m, _fila_variables(reg, hist, ch, hab))
            p1, fac = _probabilidad_y_explicacion(m, _fila_variables(reg, hist, escenario(nombre, ch), hab))
            difs.append(p1 - p0)
            con_clima += any(c in termicos for c, _ in fac[:2])
        if not difs:
            continue
        baja, n = sum(d < -0.01 for d in difs), len(difs)
        datos.append(f"{nombre}: {100 * statistics.mean(difs):+.0f} puntos de media en {n} días templados, baja en {baja}, "
                     f"factor climático entre los 2 principales en el {con_clima / n:.0%}")
        if baja / n > 0.05:
            avisos.append(f"«{nombre}» baja el riesgo en {baja} de {n} días")
    return avisos, datos


def _informe() -> int:
    import i18n

    db.usar()
    print(f"Motor: {db.info_motor()['motor']} · {db.url_enmascarada()} · numpy · {MODELO_VERSION}")
    print(f"Variables candidatas ({len(VARIABLES)}): {', '.join(VARIABLES)}")
    modelos = {int(i): entrenar(int(i), evaluar=True) for i in db.listar_pacientes()["id_paciente"]}
    pac = db.listar_pacientes().set_index("id_paciente")
    fmt = lambda v: "—" if v is None or v != v else f"{v:.2f}"  # noqa: E731
    total_avisos = 0
    for id_p, m in modelos.items():
        p = pac.loc[id_p]
        print(f"\n── Perfil id={id_p} ({p['patologia']}, {p['ciudad']}) · {m.n_filas} ejemplos · {m.version}")
        if m.usa_regla:
            print(f"   Fallback a la regla provisional: {m.motivo}")
        else:
            q = m.metricas
            print(f"   Evaluación temporal por origen móvil: {q['n_test']} días predichos ({q['desde_test']} → "
                  f"{q['hasta_test']}) en {len(q['tramos'])} tramos · {q['positivos']} días peores ({q['prevalencia']:.0%})")
            print(f"   AUC modelo {fmt(q['auc'])} (regla {fmt(q['auc_regla'])}) · sensibilidad {fmt(q['sensibilidad'])} "
                  f"(regla {fmt(q['sens_regla'])}) · especificidad {fmt(q['especificidad'])} (regla {fmt(q['espec_regla'])}) · "
                  f"exactitud equilibrada {fmt(q['exactitud_equilibrada'])} · Brier {q['brier']:.3f}")
            print("   AUC por tramo: " + " · ".join(f"{t['desde'][2:7]}: {fmt(t['auc'])} ({t['positivos']}+)" for t in q["tramos"]))
            print(f"   Modelo final: C={m.C} · umbral personal medio {m.umbral_medio:.0%} / alto {m.umbral_alto:.0%} · "
                  f"{len(m.variables)} variables tras quitar colinealidad (fuera: "
                  f"{', '.join(v for v in VARIABLES if v not in m.variables) or 'ninguna'})")
            top = sorted(zip(m.variables, m.estimador.coef_), key=lambda t: -abs(t[1]))
            print("   Pesos globales (estandarizados): " + ", ".join(f"{v} {c:+.2f}" for v, c in top))
        regs = db.registros(id_p)
        if len(regs) < 2:
            continue
        ult = regs.iloc[-1].to_dict()
        hist = regs.iloc[-7:].to_dict("records")
        cli_hoy = db.clima_dia(p["ciudad"], ult["fecha"])
        cli_man = db.clima_dia(p["ciudad"], ult["fecha"] + timedelta(days=1))
        if cli_man is None or cli_hoy is None:
            continue
        for nombre, cm in (("real", cli_man), ("tropical", escenario("tropical", cli_hoy)), ("frio", escenario("frio", cli_hoy))):
            r = calcular(modelos, id_p, ult, hist, cli_hoy, cm)
            textos = {}
            for lang in ("es", "ca"):
                i18n.set_idioma(lang)
                textos[lang] = ", ".join(f"{i18n.t('f_' + c)} +{v}" for c, v in r["top2"]) or i18n.t("sin_motivos")
            print(f"   Ejemplo {ult['fecha']} → mañana [{nombre:<8}] {r['riesgo_pct']:.0f} % {r['nivel_riesgo']:<5}"
                  f"{' · ⚠ >24 h: contactar con neurología' if r['derivar_neurologia'] else ''}")
            print(f"      ES: {textos['es']}\n      CA: {textos['ca']}")
        if not m.usa_regla:
            cli = db.clima(p["ciudad"], min(regs["fecha"]), max(regs["fecha"]))
            avisos, datos = coherencia(m, regs, {c["fecha"]: c for c in cli.to_dict("records")})
            total_avisos += len(avisos)
            print("   Coherencia clínica: " + ("OK" if not avisos else "AVISO " + "; ".join(avisos)))
            for d in datos:
                print(f"      {d}")
    print(f"\nCoherencia: {'sin avisos' if total_avisos == 0 else f'{total_avisos} avisos (revisar arriba)'}")
    return 0


if __name__ == "__main__":
    sys.exit(_informe())
