"""cargar_datos.py · Fase 2: clima real (Open-Meteo) + datos sintéticos calibrados, todo vía db.py.

Idempotente: se puede ejecutar las veces que haga falta sin duplicar filas.
  · clima_diario: upsert por (ciudad, fecha).
  · pacientes: por alias. Resto de tablas: solo se insertan las filas cuya clave natural no existe
    (db.CLAVES_NATURALES). Un registro que hayas hecho tú en la app NO se pisa.
  · tarifas_ccaa: si existe tarifas_ccaa.xlsx (o --tarifas RUTA) se recarga desde el Excel;
    si no, se ponen las provisionales SOLO si la tabla está vacía o solo tiene valores ilustrativos.

Uso:
    python cargar_datos.py                 carga / actualiza todo contra DATABASE_URL de .env
    python cargar_datos.py --reset         borra las 8 tablas y las vistas y lo vuelve a cargar todo
    python cargar_datos.py --sin-clima     no descarga clima (usa el que ya hay en la BBDD)
    python cargar_datos.py --tarifas tarifas_ccaa.xlsx
    python cargar_datos.py --cache carpeta guarda las respuestas de Open-Meteo y las reutiliza
    python cargar_datos.py --verificar     solo imprime la verificación (conteos, clima y vistas)

Fuentes de calibración (CLAUDE.md §2 y §6): Uhthoff 60–80 % sensibles al calor; Chacko 2021 (DE de la
temperatura, temperatura × humedad, lag 0–1); Romero 2024 (noches tropicales); Novak 2023 (estrés →
peor sueño → más fatiga); mentora (cambios bruscos, primeros fríos, regularidad del sueño, actividad sin
excesos, revisión de grado a los 6 meses); dependencia: 261 días de espera media frente a 180 legales.
Los DATOS DE PACIENTES SON SINTÉTICOS. El clima es real.
"""
from __future__ import annotations

import argparse
import json
import math
import random
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

import db
import riesgo

BASE_DIR = Path(__file__).resolve().parent

# ------------------------------------------------------------------------------------------------
# Clima real · Open-Meteo
# ------------------------------------------------------------------------------------------------
COORDENADAS = {  # ciudad -> (latitud, longitud). Las ciudades deben coincidir con db.CIUDADES
    "Barcelona": (41.3874, 2.1686),
    "Bilbao": (43.2630, -2.9350),
    "Madrid": (40.4168, -3.7038),
    "Sevilla": (37.3891, -5.9845),
}
ARCHIVO_DESDE = date(2025, 1, 1)
CALENTAMIENTO = 7  # días previos que se descargan solo para calcular cambio 24 h y variabilidad 7 d
URL_ARCHIVO = "https://archive-api.open-meteo.com/v1/archive"
URL_PREVISION = "https://api.open-meteo.com/v1/forecast"
VARIABLES = ["temperature_2m_max", "temperature_2m_min", "temperature_2m_mean", "apparent_temperature_max",
             "relative_humidity_2m_mean", "pressure_msl_mean", "daylight_duration"]
COLUMNAS_CLIMA = ["temp_max", "temp_min", "temp_media", "amplitud_termica_dia", "sensacion_termica_max",
                  "humedad_media", "presion_media", "horas_luz", "cambio_temp_24h", "variabilidad_temp_7d",
                  "noche_tropical"]


def _get_json(url: str, params: dict, cache: Path | None, nombre: str) -> dict:
    if cache:
        f = cache / f"{nombre}.json"
        if f.exists():
            return json.loads(f.read_text(encoding="utf-8"))
    consulta = url + "?" + urllib.parse.urlencode(params, safe=",")
    ultimo = None
    for intento in range(4):
        try:
            req = urllib.request.Request(consulta, headers={"User-Agent": "dema-millor/2.0"})
            with urllib.request.urlopen(req, timeout=90) as r:
                datos = json.loads(r.read().decode("utf-8"))
            if datos.get("error"):
                raise RuntimeError(datos.get("reason"))
            if cache:
                cache.mkdir(parents=True, exist_ok=True)
                (cache / f"{nombre}.json").write_text(json.dumps(datos), encoding="utf-8")
            return datos
        except (urllib.error.URLError, TimeoutError, RuntimeError) as ex:
            ultimo = ex
            time.sleep(2 * (intento + 1))
    raise RuntimeError(f"No se pudo descargar {nombre} de Open-Meteo: {ultimo}")


def _filas_open_meteo(datos: dict, ciudad: str, fuente: str) -> dict:
    d = datos["daily"]
    out = {}
    for i, dia in enumerate(d["time"]):
        out[date.fromisoformat(dia)] = {
            "ciudad": ciudad, "fecha": date.fromisoformat(dia), "fuente": fuente,
            "temp_max": d["temperature_2m_max"][i], "temp_min": d["temperature_2m_min"][i],
            "temp_media": d["temperature_2m_mean"][i], "sensacion_termica_max": d["apparent_temperature_max"][i],
            "humedad_media": d["relative_humidity_2m_mean"][i], "presion_media": d["pressure_msl_mean"][i],
            "horas_luz": None if d["daylight_duration"][i] is None else round(d["daylight_duration"][i] / 3600, 2),
        }
    return out


def _completa(f: dict) -> bool:
    return all(f.get(k) is not None for k in ("temp_max", "temp_min", "temp_media", "sensacion_termica_max",
                                              "humedad_media", "presion_media", "horas_luz"))


def _derivar(filas: list[dict]) -> list[dict]:
    """Derivadas sobre la serie continua de UNA ciudad (misma definición que db._derivar_clima)."""
    medias = []
    for i, f in enumerate(filas):
        if f["temp_media"] is None and f["temp_max"] is not None and f["temp_min"] is not None:
            f["temp_media"] = round((f["temp_max"] + f["temp_min"]) / 2, 1)
        f["amplitud_termica_dia"] = round(f["temp_max"] - f["temp_min"], 1)
        medias.append(f["temp_media"])
        f["cambio_temp_24h"] = round(medias[i] - medias[i - 1], 1) if i else 0.0
        ventana = medias[max(0, i - 6): i + 1]
        m = sum(ventana) / len(ventana)
        f["variabilidad_temp_7d"] = round(math.sqrt(sum((x - m) ** 2 for x in ventana) / len(ventana)), 2)
        f["noche_tropical"] = int(f["temp_min"] > 20)
    return filas


def descargar_clima(hoy: date, cache: Path | None) -> tuple[list[dict], list[str]]:
    """Archivo (ARCHIVO_DESDE → hoy-7) + previsión (hoy-7 → hoy+1). El solapamiento de hoy-7 se deduplica
    por (ciudad, fecha): gana el archivo si viene completo; si no, la previsión."""
    archivo_hasta = hoy - timedelta(days=7)
    todas, informe = [], []
    for ciudad, (lat, lon) in COORDENADAS.items():
        comunes = {"latitude": lat, "longitude": lon, "daily": ",".join(VARIABLES), "timezone": "Europe/Madrid"}
        arch = _filas_open_meteo(_get_json(URL_ARCHIVO, {
            **comunes, "start_date": (ARCHIVO_DESDE - timedelta(days=CALENTAMIENTO)).isoformat(),
            "end_date": archivo_hasta.isoformat()}, cache, f"{ciudad}_archive_{archivo_hasta}"), ciudad, "archive")
        prev = _filas_open_meteo(_get_json(URL_PREVISION, {**comunes, "past_days": 7, "forecast_days": 2},
                                           cache, f"{ciudad}_forecast_{hoy}"), ciudad, "forecast")
        solape = sorted(set(arch) & set(prev))
        serie = dict(arch)
        for dia, f in prev.items():
            if dia not in serie or not _completa(serie[dia]):
                serie[dia] = f
        dias = sorted(serie)
        huecos = [d for d in (dias[0] + timedelta(days=k) for k in range((dias[-1] - dias[0]).days + 1)) if d not in serie]
        if huecos:
            raise RuntimeError(f"{ciudad}: faltan días en Open-Meteo: {huecos[:5]}…")
        incompletos = [d for d in dias if not _completa(serie[d])]
        if incompletos:
            raise RuntimeError(f"{ciudad}: días con null tras combinar archivo y previsión: {incompletos[:10]}")
        filas = [f for f in _derivar([serie[d] for d in dias]) if f["fecha"] >= ARCHIVO_DESDE]
        todas += filas
        informe.append(f"  {ciudad:<9} {filas[0]['fecha']} → {filas[-1]['fecha']}  {len(filas)} días · "
                       f"solape deduplicado: {', '.join(map(str, solape)) or 'ninguno'} · "
                       f"últimos 8 días sin null: {all(_completa(f) for f in filas[-8:])}")
    return todas, informe


# ------------------------------------------------------------------------------------------------
# Perfiles sintéticos (los 3 de la Fase 1)
# ------------------------------------------------------------------------------------------------
PERFILES = [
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

# Parámetros de cada perfil (escala 0–10). Laia: muy sensible al calor (Uhthoff) y con excesos de
# actividad el fin de semana. Iñaki: sueño irregular y sensible a los primeros fríos. Rocío (ELA): fatiga
# basal alta y progresión lenta; el calor le pesa menos (no es Uhthoff) y registra por voz.
PARAM = {
    "Laia": dict(fatiga=2.4, progresion=0.0, calor=1.0, frio=0.3, sueno=7.3, sueno_de=0.55, estres=4.0,
                 actividad=5.0, exceso=0.06, exceso_finde=0.18, voz=0.08),
    "Iñaki": dict(fatiga=3.9, progresion=0.6, calor=0.5, frio=1.0, sueno=6.7, sueno_de=1.55, estres=5.0,
                  actividad=3.5, exceso=0.03, exceso_finde=0.05, voz=0.15),
    "Rocío": dict(fatiga=3.9, progresion=2.0, calor=0.6, frio=0.3, sueno=6.5, sueno_de=0.7, estres=4.5,
                  actividad=2.2, exceso=0.01, exceso_finde=0.01, voz=0.85),
}


def _clip(x, lo, hi):
    return max(lo, min(hi, x))


def generar_registros(id_p: int, alias: str, clima: dict, desde: date, hoy: date, rnd: random.Random) -> list[dict]:
    """Un registro por día (desde → ayer) con ~3 % de días sin registrar (nunca en los últimos 30)."""
    P = PARAM[alias]
    total = (hoy - desde).days
    filas, sueno_hist, fat_prev, act_prev, estres_prev = [], [], 0.0, 0, P["estres"]
    episodio_estres = 0
    # Episodio sin desencadenantes con síntoma > 24 h (para el aviso de "consultar neurología" y el de
    # "empeoramiento no explicado"): Laia, ~14 meses antes de hoy, 3 días.
    episodio_laia = {hoy - timedelta(days=430 - k) for k in range(3)} if alias == "Laia" else set()
    for k in range(total):
        d = desde + timedelta(days=k)
        c, cy = clima.get(d), clima.get(d - timedelta(days=1)) or clima.get(d)
        if c is None:
            continue
        laborable = d.weekday() < 5
        # Estrés: proceso persistente + episodios (cierres de trimestre, gestiones, etc.)
        if episodio_estres == 0 and rnd.random() < 0.015:
            episodio_estres = rnd.randint(5, 12)
        extra = 2.8 if episodio_estres else 0.0
        episodio_estres = max(0, episodio_estres - 1)
        estres = 0.5 * estres_prev + 0.5 * (P["estres"] + (0.6 if laborable else -0.6)) + extra + rnd.gauss(0, 1.1)
        estres_prev = estres
        # Sueño (Novak): peor con estrés, noches tropicales y calor
        sueno = (P["sueno"] - 0.3 * (estres - P["estres"]) - 0.8 * c["noche_tropical"]
                 - 0.15 * max(0, c["sensacion_termica_max"] - 28) + rnd.gauss(0, P["sueno_de"]))
        sueno = round(_clip(sueno, 3, 10.5) * 2) / 2
        # Actividad física: más en primavera/otoño, menos con calor extremo; excesos puntuales
        estacion = 0.6 * math.cos((d.timetuple().tm_yday - 120) / 365 * 2 * math.pi)
        actividad = P["actividad"] + estacion - 0.1 * max(0, c["sensacion_termica_max"] - 30) + rnd.gauss(0, 1.1)
        if rnd.random() < (P["exceso_finde"] if not laborable else P["exceso"]):
            actividad = rnd.choice([8, 8, 9, 10])
        if alias == "Rocío":
            actividad -= 1.2 * k / total
        actividad = int(round(_clip(actividad, 0, 10)))
        # Efecto del clima (lag 0–1, Chacko): calor, noche tropical, calor húmedo, cambios bruscos, frío
        calor = min(2.5, max(0, max(c["sensacion_termica_max"], cy["sensacion_termica_max"]) - 27) / 3)
        ef = P["calor"] * (calor + 0.8 * max(c["noche_tropical"], cy["noche_tropical"])
                           + (0.5 if c["temp_max"] >= 28 and c["humedad_media"] >= 70 else 0))
        cambio = max(abs(c["cambio_temp_24h"]), abs(cy["cambio_temp_24h"]))
        ef += 1.5 if cambio >= 6 else (0.6 if cambio >= 4 else 0)
        ef += 0.7 if c["variabilidad_temp_7d"] > 3 else 0
        ef += P["frio"] * ((1.2 if c["temp_min"] <= 5 and c["cambio_temp_24h"] <= -4 else 0)
                           + (0.6 if c["temp_min"] <= 3 else 0))
        # Factores personales: poco sueño, sueño irregular (DE 7 días), estrés alto, exceso de actividad (lag 1)
        sueno_hist = (sueno_hist + [sueno])[-7:]
        ef += 1.2 if sueno < 6 else 0
        ef += 0.8 if len(sueno_hist) >= 4 and statistics.pstdev(sueno_hist) > 1.5 else 0
        ef += 1.0 if estres >= 7 else 0
        ef += (1.3 if act_prev >= 8 else 0) + (0.5 if actividad >= 8 else 0)
        # Inercia: parte del mal día de ayer se arrastra (desviación + 30 % de los desencadenantes de ayer)
        base = P["fatiga"] + P["progresion"] * k / total
        fatiga = base + ef + fat_prev + rnd.gauss(0, 0.8)
        fat_prev = 0.35 * _clip(fatiga - base - ef, -2, 2) + 0.3 * ef
        act_prev = actividad
        sintomas = fatiga - (0.6 if alias == "Rocío" else 1.0) + rnd.gauss(0, 0.8)
        fatiga, sintomas = int(round(_clip(fatiga, 0, 10))), int(round(_clip(sintomas, 0, 10)))
        estres_i = int(round(_clip(estres, 0, 10)))
        dur, horas = "no", None
        umbral_ef = 1.5 if alias != "Rocío" else 3.0  # en ELA no hay Uhthoff: solo días muy cargados
        if max(fatiga, sintomas) >= 7 and ef >= umbral_ef:
            dur, horas = "lt24", float(rnd.randint(3, 20))  # pseudobrote/empeoramiento que cede en < 24 h
        if d in episodio_laia:
            sueno, estres_i, actividad, fatiga, sintomas = 7.5, 3, 4, 8 + (d == min(episodio_laia)), 8
            dur, horas = "gt24", 30.0 + 24 * sorted(episodio_laia).index(d)
        if (hoy - d).days > 30 and rnd.random() < 0.02:
            continue  # día sin registrar (realista; la racha reciente queda intacta)
        filas.append(dict(
            id_paciente=id_p, fecha=d, sintomas=sintomas, fatiga=fatiga, horas_sueno=sueno, estres=estres_i,
            actividad_fisica=actividad, sintoma_duracion=dur, duracion_sintoma_h=horas,
            canal="voz" if rnd.random() < P["voz"] else "tactil", segundos_registro=round(rnd.uniform(9, 28), 1),
            creado_en=datetime.combine(d, datetime.min.time()) + timedelta(hours=rnd.randint(19, 22),
                                                                             minutes=rnd.randint(0, 59))))
    if alias == "Iñaki":  # registro de HOY con síntoma > 24 h: la pestaña Hoy muestra el aviso de derivación
        c = clima.get(hoy)
        filas.append(dict(id_paciente=id_p, fecha=hoy, sintomas=7, fatiga=7, horas_sueno=5.5, estres=6,
                          actividad_fisica=2, sintoma_duracion="gt24", duracion_sintoma_h=30.0, canal="voz",
                          segundos_registro=17.4, creado_en=datetime.combine(hoy, datetime.min.time())
                          + timedelta(hours=9, minutes=12)))
        if c is None:
            filas.pop()
    return filas


def generar_predicciones(id_p: int, regs: list[dict], clima: dict) -> list[dict]:
    """Predicción T+1 con la regla provisional (riesgo.py) para cada registro con clima de T y T+1."""
    out = []
    por_fecha = {r["fecha"]: r for r in regs}
    for r in regs:
        objetivo = r["fecha"] + timedelta(days=1)
        if r["fecha"] not in clima or objetivo not in clima:
            continue
        hist = [por_fecha[r["fecha"] - timedelta(days=k)] for k in range(6, -1, -1)
                if r["fecha"] - timedelta(days=k) in por_fecha]
        res = riesgo.calcular(r, hist, clima[r["fecha"]], clima[objetivo])
        fila = riesgo.a_fila(res, id_p, objetivo)
        fila["fecha_calculo"] = r["creado_en"]
        out.append(fila)
    return out


def _eq5d(eva: float, rnd: random.Random) -> str:
    """Perfil EQ-5D-5L (movilidad, autocuidado, actividades, dolor, ansiedad) coherente con la EVA."""
    nivel = 1 + (100 - eva) / 20
    return "".join(str(int(_clip(round(nivel + rnd.uniform(-0.8, 0.6)), 1, 5))) for _ in range(5))


def generar_escalas(ids: dict, hoy: date, desde: date, rnd: random.Random) -> list[dict]:
    """Barthel y EQ-5D-5L trimestrales (EM y ELA) + ALSFRS-R mensual autoinformada (ELA, BRAINTEASER).
    Las dos últimas valoraciones se fijan para que la app muestre los avisos de cambio funcional."""
    out = []
    trimestres = [desde + timedelta(days=14 + 91 * q) for q in range(8) if desde + timedelta(days=14 + 91 * q) < hoy - timedelta(days=60)]
    n = len(trimestres)
    # Laia: autónoma (Barthel 100); EVA ~80 con bajón en verano; la última cae a 60 (empeora ≥ 10)
    for i, f in enumerate(trimestres):
        eva = 80 - (6 if f.month in (7, 8, 9) else 0) + rnd.choice([-3, 0, 2])
        out += [dict(id_paciente=ids["Laia"], fecha=f, escala="barthel", puntuacion=100),
                dict(id_paciente=ids["Laia"], fecha=f, escala="eq5d5l", puntuacion=eva, detalle=_eq5d(eva, rnd))]
    out += [dict(id_paciente=ids["Laia"], fecha=hoy - timedelta(days=5), escala="barthel", puntuacion=100),
            dict(id_paciente=ids["Laia"], fecha=hoy - timedelta(days=5), escala="eq5d5l", puntuacion=60,
                 detalle="22232")]
    # Iñaki: EDSS 5,5. Barthel 90 → 85; la última (profesional) cae a 70 → aviso + bloqueo de 6 meses
    for i, f in enumerate(trimestres):
        b = 90 if i < n // 2 else 85
        eva = round(60 - 8 * i / max(1, n - 1) + rnd.choice([-3, 0, 3]))
        out += [dict(id_paciente=ids["Iñaki"], fecha=f, escala="barthel", puntuacion=b),
                dict(id_paciente=ids["Iñaki"], fecha=f, escala="eq5d5l", puntuacion=eva, detalle=_eq5d(eva, rnd))]
    out += [dict(id_paciente=ids["Iñaki"], fecha=hoy - timedelta(days=4), escala="barthel", puntuacion=70,
                 administrada_por="profesional"),
            dict(id_paciente=ids["Iñaki"], fecha=hoy - timedelta(days=4), escala="eq5d5l", puntuacion=48,
                 detalle="33332", administrada_por="profesional")]
    # Rocío (ELA): ALSFRS-R mensual en la app; pérdida ~0,55 puntos/mes (ILUSTRATIVO, a validar con la
    # mentora y BRAINTEASER). Barthel y EQ-5D trimestrales descendentes; última Barthel 70 → 60.
    meses = (hoy - desde).days // 30
    for m in range(meses + 1):
        f = desde + timedelta(days=10 + 30 * m)
        if f >= hoy:
            break
        alsfrs = round(_clip(42 - 0.55 * m + rnd.choice([-1, 0, 0, 1]), 0, 48))
        out.append(dict(id_paciente=ids["Rocío"], fecha=f, escala="alsfrs_r", puntuacion=alsfrs,
                        administrada_por="profesional" if m % 3 == 0 else "paciente"))
    for i, f in enumerate(trimestres):
        b = 90 - 5 * round(4 * i / max(1, n - 1))
        eva = round(65 - 15 * i / max(1, n - 1) + rnd.choice([-2, 0, 2]))
        out += [dict(id_paciente=ids["Rocío"], fecha=f, escala="barthel", puntuacion=b),
                dict(id_paciente=ids["Rocío"], fecha=f, escala="eq5d5l", puntuacion=eva, detalle=_eq5d(eva, rnd))]
    out += [dict(id_paciente=ids["Rocío"], fecha=hoy - timedelta(days=3), escala="barthel", puntuacion=60,
                 administrada_por="profesional"),
            dict(id_paciente=ids["Rocío"], fecha=hoy - timedelta(days=3), escala="eq5d5l", puntuacion=45,
                 detalle="44343", administrada_por="profesional")]
    return out


def generar_solicitudes(ids: dict, hoy: date) -> list[dict]:
    """Casos que la app debe contar: espera real de 261 días, bloqueo de 6 meses tras una resolución
    y una solicitud pendiente por encima de la media; tiempos distintos por CCAA (ilustrativos)."""
    d = lambda n: hoy - timedelta(days=n)  # noqa: E731
    return [
        # Laia · Catalunya: discapacidad resuelta tras 261 días (media oficial). Hace > 6 meses → puede pedir revisión
        dict(id_paciente=ids["Laia"], tipo="discapacidad", motivo="inicial", fecha_solicitud=d(670),
             fecha_resolucion=d(670 - 261), resultado="reconocida", grado="33%"),
        # Iñaki · País Vasco: dependencia inicial (201 días) y revisión por empeoramiento resuelta hace 60 días
        # → la nueva caída de Barthel queda BLOQUEADA hasta cumplir 6 meses desde esa resolución
        dict(id_paciente=ids["Iñaki"], tipo="dependencia", motivo="inicial", fecha_solicitud=d(560),
             fecha_resolucion=d(560 - 201), resultado="concedida", grado="Grado I", importe_mensual=180.0),
        dict(id_paciente=ids["Iñaki"], tipo="revision_grado", motivo="empeoramiento", fecha_solicitud=d(170),
             fecha_resolucion=d(60), resultado="concedida", grado="Grado II", importe_mensual=320.0),
        # Rocío · Andalucía: discapacidad (150 días), ayuda técnica (95 días) y dependencia PENDIENTE (> 261 días)
        dict(id_paciente=ids["Rocío"], tipo="discapacidad", motivo="inicial", fecha_solicitud=d(690),
             fecha_resolucion=d(690 - 150), resultado="reconocida", grado="65%"),
        dict(id_paciente=ids["Rocío"], tipo="prestacion", motivo="empeoramiento", fecha_solicitud=d(400),
             fecha_resolucion=d(400 - 95), resultado="concedida (silla de ruedas, 600 €)"),
        dict(id_paciente=ids["Rocío"], tipo="dependencia", motivo="empeoramiento", fecha_solicitud=d(275)),
    ]


def generar_gastos(ids: dict, regs_por_alias: dict, hoy: date, desde: date, precios: dict) -> list[dict]:
    """Gasto mensual por categoría con precios de la tarifa de su CCAA. Las ayudas solo aparecen tras
    resolverse la solicitud correspondiente; los días de baja salen de los días con fatiga alta."""
    out = []
    meses = []
    f = date(desde.year, desde.month, 5)
    while f <= hoy:
        meses.append(f)
        f = date(f.year + (f.month == 12), f.month % 12 + 1, 5)
    for alias in ("Laia", "Iñaki", "Rocío"):
        id_p, ccaa = ids[alias], next(p["ccaa"] for p in PERFILES if p["alias"] == alias)
        fisio, km, _, hora = (precios[ccaa][c] for c in db.CATEGORIAS_GASTO)
        fatiga_alta = pd.Series([r["fecha"] for r in regs_por_alias[alias] if r["fatiga"] >= 7], dtype="object")
        for i, m in enumerate(meses):
            prog = i / max(1, len(meses) - 1)
            fin_mes = date(m.year + (m.month == 12), m.month % 12 + 1, 1)
            dias_malos = int(sum(1 for x in fatiga_alta if date(m.year, m.month, 1) <= x < fin_mes))
            if alias == "Laia":
                ses = 6 if m.month in (6, 7, 8, 9) else 4
                out += [
                    dict(id_paciente=id_p, fecha=m, categoria="fisioterapia", concepto=f"{ses} sesiones",
                         importe=ses * fisio, ayuda_recibida=0),
                    dict(id_paciente=id_p, fecha=m, categoria="desplazamientos", concepto="Km a rehabilitación + taxi",
                         importe=round(110 * km + (25 if dias_malos else 0), 2), ayuda_recibida=0,
                         dias_baja_laboral=dias_malos // 3),
                    dict(id_paciente=id_p, fecha=m, categoria="cuidados_informales", concepto="Ayuda de su pareja",
                         importe=0, ayuda_recibida=0, horas_cuidado_familiar=4 + 2 * dias_malos),
                ]
            elif alias == "Iñaki":
                prest = 320.0 if m >= hoy - timedelta(days=60) else (180.0 if m >= hoy - timedelta(days=359) else 0.0)
                out += [
                    dict(id_paciente=id_p, fecha=m, categoria="fisioterapia", concepto="8 sesiones",
                         importe=8 * fisio, ayuda_recibida=80),
                    dict(id_paciente=id_p, fecha=m, categoria="desplazamientos", concepto="Km al hospital",
                         importe=round(200 * km, 2), ayuda_recibida=0, dias_baja_laboral=2 + dias_malos // 3),
                    dict(id_paciente=id_p, fecha=m, categoria="cuidados_informales", concepto="Ayuda de su pareja",
                         importe=0, ayuda_recibida=0, horas_cuidado_familiar=round(40 + 35 * prog)),
                ]
                if prest:
                    h = 20 if prest < 300 else 30
                    out.append(dict(id_paciente=id_p, fecha=m, categoria="cuidados_informales",
                                    concepto=f"Cuidador profesional {h} h", importe=h * hora, ayuda_recibida=prest))
            else:  # Rocío
                out += [
                    dict(id_paciente=id_p, fecha=m, categoria="fisioterapia", concepto="Fisioterapia respiratoria 8 sesiones",
                         importe=8 * fisio, ayuda_recibida=0),
                    dict(id_paciente=id_p, fecha=m, categoria="desplazamientos", concepto="Km a la unidad de ELA",
                         importe=round(150 * km, 2), ayuda_recibida=0),
                    dict(id_paciente=id_p, fecha=m, categoria="cuidados_informales", concepto="Cuidado de su hija",
                         importe=0, ayuda_recibida=0, horas_cuidado_familiar=round(90 + 210 * prog)),
                ]
                if prog > 0.4:  # contrata horas mientras espera la dependencia (sin ayuda: coste en espera)
                    h = int(round(40 + 40 * (prog - 0.4) / 0.6))
                    out.append(dict(id_paciente=id_p, fecha=m, categoria="cuidados_informales",
                                    concepto=f"Cuidadora profesional {h} h", importe=h * hora, ayuda_recibida=0))
    d = lambda n: hoy - timedelta(days=n)  # noqa: E731
    out += [
        dict(id_paciente=ids["Laia"], fecha=d(520), categoria="adaptaciones", concepto="Aire acondicionado (calor)",
             importe=690, ayuda_recibida=0),
        dict(id_paciente=ids["Laia"], fecha=d(160), categoria="adaptaciones", concepto="Chaleco refrigerante",
             importe=140, ayuda_recibida=0),
        dict(id_paciente=ids["Iñaki"], fecha=d(300), categoria="adaptaciones", concepto="Plato de ducha adaptado",
             importe=1450, ayuda_recibida=0),
        dict(id_paciente=ids["Iñaki"], fecha=d(50), categoria="adaptaciones", concepto="Agarraderas baño + caminador",
             importe=420, ayuda_recibida=0),
        dict(id_paciente=ids["Rocío"], fecha=d(305), categoria="adaptaciones", concepto="Silla de ruedas ligera",
             importe=1850, ayuda_recibida=600),
        dict(id_paciente=ids["Rocío"], fecha=d(120), categoria="adaptaciones", concepto="Grúa de traslado",
             importe=1200, ayuda_recibida=0),
        dict(id_paciente=ids["Rocío"], fecha=d(20), categoria="adaptaciones", concepto="Comunicador por voz",
             importe=390, ayuda_recibida=0),
    ]
    return out


# ------------------------------------------------------------------------------------------------
# Tarifas por CCAA
# ------------------------------------------------------------------------------------------------
TARIFAS_PROVISIONALES = {  # (fisioterapia €/sesión, €/km, adaptación €/unidad, cuidado €/hora) · ILUSTRATIVAS
    "Catalunya": (42, 0.26, 120, 15.5), "Pais Vasco": (44, 0.26, 125, 16.5),
    "Madrid": (40, 0.26, 115, 14.5), "Andalucia": (32, 0.26, 105, 11.5),
}
CONCEPTOS = {"fisioterapia": ("Sesión de fisioterapia privada", "sesion"),
             "desplazamientos": ("Coste por km en vehículo propio", "km"),
             "adaptaciones": ("Kit básico de agarraderas de baño", "unidad"),
             "cuidados_informales": ("Hora de cuidado profesional a domicilio", "hora")}


def cargar_tarifas(ruta: Path | None, hoy: date) -> str:
    ruta = ruta or (BASE_DIR / "tarifas_ccaa.xlsx")
    if ruta.exists():
        df = pd.read_csv(ruta) if ruta.suffix.lower() == ".csv" else pd.read_excel(ruta)
        return f"recargadas desde {ruta.name}: {db.reemplazar_tarifas(df)} filas"
    actual = db.tarifas()
    if not actual.empty and (actual["ilustrativo"].fillna(1).astype(int) == 0).any():
        return f"se mantienen las {len(actual)} tarifas cargadas por ti (no ilustrativas)"
    filas = [dict(ccaa=ccaa, categoria=cat, concepto=CONCEPTOS[cat][0], precio_referencia=precio,
                  unidad=CONCEPTOS[cat][1], ano=hoy.year, fuente="Provisional · pendiente de fuente oficial",
                  ilustrativo=1)
             for ccaa, valores in TARIFAS_PROVISIONALES.items() for cat, precio in zip(db.CATEGORIAS_GASTO, valores)]
    return f"provisionales (ilustrativas): {db.reemplazar_tarifas(pd.DataFrame(filas))} filas"


def precios_por_ccaa() -> dict:
    t = db.tarifas()
    out = {ccaa: dict(zip(db.CATEGORIAS_GASTO, v)) for ccaa, v in TARIFAS_PROVISIONALES.items()}
    for r in t.itertuples():
        out.setdefault(r.ccaa, {})[r.categoria] = float(r.precio_referencia)
    return out


# ------------------------------------------------------------------------------------------------
# Verificación
# ------------------------------------------------------------------------------------------------
def verificar(hoy: date) -> bool:
    ok = True
    print(f"\n=== Verificación · {db.version_servidor()} · {db.url_enmascarada()} ===")
    print("\nFilas por tabla:")
    for t, n in db.contar_filas().items():
        print(f"  {t:<22} {n:>6}")
        ok &= n > 0
    print("\nClima por ciudad (desde 2025-01-01):")
    rc = db.resumen_clima(ARCHIVO_DESDE)
    if rc.empty:
        print("  (sin clima)")
        ok = False
    else:
        print(rc.to_string(index=False))
        ok &= int(rc["filas_con_nulos"].sum()) == 0 and int(rc["huecos"].sum()) == 0
        ultimos = db.clima_rango(hoy - timedelta(days=7))
        print(f"  Últimos días ({hoy - timedelta(days=7)} → {max(ultimos['fecha']) if not ultimos.empty else '-'}): "
              f"{int(ultimos[COLUMNAS_CLIMA].isna().sum().sum())} null")
    clima_cols = ["temp_max", "temp_min", "temp_media", "humedad_media", "presion_media", "horas_luz",
                  "cambio_temp_24h", "variabilidad_temp_7d", "noche_tropical"]
    for v in db.VISTAS:
        q = db.calidad_vista(v)
        print(f"\nVista {v}: {q['filas']} filas · {q['columnas']} columnas")
        print("  Nulos por columna: " + (", ".join(f"{k}={n}" for k, n in q["nulos"].items()) or "ninguno"))
        if v == "vw_clinica_clima":
            sucios = {k: n for k, n in q["nulos"].items() if k in clima_cols + ["sintomas", "fatiga", "fecha"]}
            print("  Clima y registro sin nulos: " + ("sí" if not sucios else f"NO {sucios}"))
            print("  (factor_1/factor_2 vacíos = día sin desencadenantes; riesgo vacío = el día anterior no hubo registro, así que no se calculó predicción)")
            ok &= not sucios and q["filas"] > 0
        else:
            ok &= not q["nulos"].keys() - {"concepto"} and q["filas"] > 0
        print(q["muestra"].to_string(index=False, max_colwidth=18))
    print("\nRESULTADO:", "OK, listo para Power BI" if ok else "HAY PROBLEMAS (revisa arriba)")
    return ok


# ------------------------------------------------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--reset", action="store_true", help="borra las tablas y vistas y recarga todo")
    ap.add_argument("--sin-clima", action="store_true", help="no descarga Open-Meteo")
    ap.add_argument("--tarifas", type=Path, help="Excel/CSV de tarifas por CCAA (por defecto tarifas_ccaa.xlsx)")
    ap.add_argument("--cache", type=Path, help="carpeta para guardar/reutilizar las respuestas de Open-Meteo")
    ap.add_argument("--verificar", action="store_true", help="solo verificación")
    a = ap.parse_args()

    hoy = date.today()
    t0 = time.perf_counter()
    nombre_bd = db.crear_base_datos()  # solo MySQL: CREATE DATABASE IF NOT EXISTS (utf8mb4)
    db.usar()
    print(f"Motor: {db.info_motor()['motor']} · {db.url_enmascarada()}" + (f" · base de datos `{nombre_bd}` lista" if nombre_bd else ""))
    if a.verificar:
        return 0 if verificar(hoy) else 1
    if a.reset:
        db.borrar_todo()
        print("Tablas y vistas borradas (--reset).")
    db.crear_esquema()
    print(f"Esquema: {len(db.TABLAS)} tablas + vistas {', '.join(db.VISTAS)} creadas/comprobadas.")

    if not a.sin_clima:
        print("\nDescargando clima real de Open-Meteo…")
        filas, informe = descargar_clima(hoy, a.cache)
        print("\n".join(informe))
        r = db.guardar_clima(filas)
        print(f"  clima_diario: {r['insertadas']} insertadas, {r['actualizadas']} actualizadas (upsert por ciudad+fecha)")

    print("\nTarifas:", cargar_tarifas(a.tarifas, hoy))
    precios = precios_por_ccaa()

    desde = ARCHIVO_DESDE
    rnd = random.Random(2026)
    ids, regs_por_alias = {}, {}
    print("\nDatos sintéticos (perfiles de la Fase 1):")
    for p in PERFILES:
        id_p, creado = db.asegurar_paciente({**p, "fecha_consentimiento": desde, "fecha_alta": desde})
        ids[p["alias"]] = id_p
        cli = {f["fecha"]: f for f in db.clima(p["ciudad"], desde - timedelta(days=1), hoy + timedelta(days=1)).to_dict("records")}
        if len(cli) < 30:
            raise SystemExit(f"No hay clima de {p['ciudad']} en la BBDD: ejecuta sin --sin-clima.")
        regs = generar_registros(id_p, p["alias"], cli, desde, hoy, random.Random(f"{p['alias']}-2026"))
        regs_por_alias[p["alias"]] = regs
        n_r = db.insertar_faltantes("registros_diarios", regs)
        # Predicciones sobre lo que hay realmente en la BBDD (incluye registros hechos en la app)
        en_bd = db.registros(id_p).to_dict("records")
        n_p = db.insertar_faltantes("predicciones", generar_predicciones(id_p, en_bd, cli))
        print(f"  {p['alias']:<6} ({p['patologia']}, {p['ciudad']}) id={id_p}{' nuevo' if creado else ''}: "
              f"{len(regs)} días generados · {n_r} registros nuevos · {n_p} predicciones nuevas")

    n_e = db.insertar_faltantes("escalas_funcionales", generar_escalas(ids, hoy, desde, rnd))
    n_s = db.insertar_faltantes("solicitudes_ayuda", generar_solicitudes(ids, hoy))
    n_g = db.insertar_faltantes("gastos_ayudas", generar_gastos(ids, regs_por_alias, hoy, desde, precios))
    print(f"  escalas nuevas: {n_e} · solicitudes nuevas: {n_s} · gastos nuevos: {n_g}")
    print(f"\nCarga terminada en {time.perf_counter() - t0:.1f} s.")
    return 0 if verificar(hoy) else 1


if __name__ == "__main__":
    sys.exit(main())
