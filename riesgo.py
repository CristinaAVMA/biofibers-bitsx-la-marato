"""riesgo.py · Regla predictiva PROVISIONAL y explicable (Fase 1). La sustituirá modelo.py en la Fase 3
con la misma interfaz: calcular(...) -> dict y a_fila(...) -> dict para la tabla predicciones.

No accede a la BBDD. No diagnostica brotes: estima el riesgo de un día peor (fatiga o pseudobrote) a 24 h.
Justificación de cada factor en CLAUDE.md §6.
"""
from __future__ import annotations

import statistics

MODELO_VERSION = "regla_v0"
BASE = 15
TOPE = 95


def _f(d, k, defecto=None):
    if d is None:
        return defecto
    v = d.get(k, defecto)
    try:
        return defecto if v is None or v != v else v  # NaN -> defecto
    except Exception:
        return defecto


def factores_clima(c: dict | None) -> list[tuple[str, int]]:
    if not c:
        return []
    out = []
    cambio = abs(_f(c, "cambio_temp_24h", 0))
    if cambio >= 6:
        out.append(("cambio_brusco", 15))
    if _f(c, "variabilidad_temp_7d", 0) > 3:
        out.append(("temp_inestable", 8))
    if _f(c, "sensacion_termica_max", 0) >= 30:
        out.append(("calor", 12))
    if _f(c, "noche_tropical", 0) == 1 or _f(c, "temp_min", 0) > 20:
        out.append(("noche_tropical", 10))
    if _f(c, "temp_max", 0) >= 28 and _f(c, "humedad_media", 0) >= 70:
        out.append(("calor_humedo", 6))
    if _f(c, "temp_min", 99) <= 5 and _f(c, "cambio_temp_24h", 0) <= -4:
        out.append(("primer_frio", 8))
    return out


def factores_personales(r: dict, historial: list[dict]) -> list[tuple[str, int]]:
    out = []
    sueno = _f(r, "horas_sueno")
    if sueno is not None and sueno < 6:
        out.append(("poco_sueno", 12))
    horas = [h for h in (_f(x, "horas_sueno") for x in historial) if h is not None]
    if len(horas) >= 4 and statistics.pstdev(horas) > 1.5:
        out.append(("sueno_irregular", 10))
    if _f(r, "estres", 0) >= 7:
        out.append(("estres_alto", 12))
    if _f(r, "actividad_fisica", 0) >= 8:
        out.append(("exceso_actividad", 10))
    if _f(r, "fatiga", 0) >= 7:
        out.append(("fatiga_arrastrada", 8))
    return out


def empeoramiento_no_explicado(r: dict, historial: list[dict], clima_hoy: dict | None) -> bool:
    """Empeoramiento importante hoy que los desencadenantes registrados no explican."""
    previos = [x for x in historial if x.get("fecha") != r.get("fecha")]
    if len(previos) < 3:
        return False
    hoy = max(_f(r, "sintomas", 0), _f(r, "fatiga", 0))
    media = statistics.mean(max(_f(x, "sintomas", 0), _f(x, "fatiga", 0)) for x in previos)
    salto = hoy >= 6 and hoy - media >= 3
    # Desencadenantes del propio día (sin contar la fatiga arrastrada, que es el propio síntoma)
    puntos = sum(p for k, p in factores_clima(clima_hoy) + factores_personales(r, historial) if k != "fatiga_arrastrada")
    return bool(salto and puntos < 10)


def calcular(registro_hoy: dict, historial: list[dict], clima_hoy: dict | None, clima_manana: dict | None) -> dict:
    """registro_hoy (T) + historial (últimos 7 días, incluido hoy) + clima de mañana (T+1) -> riesgo de T+1."""
    factores = factores_clima(clima_manana) + factores_personales(registro_hoy, historial)
    factores.sort(key=lambda x: -x[1])
    riesgo = min(TOPE, BASE + sum(p for _, p in factores))
    nivel = "bajo" if riesgo < 35 else ("medio" if riesgo < 65 else "alto")
    return {
        "riesgo_pct": float(riesgo),
        "nivel_riesgo": nivel,
        "factores": factores,
        "top2": factores[:2],
        "flag_no_explicado": empeoramiento_no_explicado(registro_hoy, historial, clima_hoy),
        "derivar_neurologia": registro_hoy.get("sintoma_duracion") == "gt24"
        or (_f(registro_hoy, "duracion_sintoma_h", 0) or 0) > 24,
    }


def a_fila(res: dict, id_paciente: int, fecha_objetivo) -> dict:
    top = res["top2"] + [(None, None)] * (2 - len(res["top2"]))
    return {
        "id_paciente": id_paciente, "fecha_objetivo": fecha_objetivo,
        "riesgo_pct": res["riesgo_pct"], "nivel_riesgo": res["nivel_riesgo"],
        "factor_1": top[0][0], "factor_1_peso": top[0][1],
        "factor_2": top[1][0], "factor_2_peso": top[1][1],
        "flag_no_explicado": int(res["flag_no_explicado"]), "modelo_version": MODELO_VERSION,
    }


# Escenarios del "Modo Demo Clima" (se aplican sobre el clima de mañana; nunca se guardan)
def escenario(nombre: str, clima_hoy: dict | None) -> dict | None:
    base_media = _f(clima_hoy, "temp_media", 12.0)
    if nombre == "tropical":
        tmax, tmin, hum = 34.0, 24.5, 72
    elif nombre == "frio":
        tmax, tmin, hum = 6.0, 0.5, 65
    else:
        return None
    media = (tmax + tmin) / 2
    return {
        "temp_max": tmax, "temp_min": tmin, "temp_media": media, "amplitud_termica_dia": tmax - tmin,
        "sensacion_termica_max": tmax + 3 if nombre == "tropical" else tmax - 4, "humedad_media": hum,
        "presion_media": 1012.0 if nombre == "tropical" else 1026.0, "horas_luz": 14.2 if nombre == "tropical" else 9.1,
        "cambio_temp_24h": round(media - base_media, 1) if nombre == "frio" else 7.0,
        "variabilidad_temp_7d": 3.6, "noche_tropical": int(tmin > 20), "fuente": "simulado",
    }
