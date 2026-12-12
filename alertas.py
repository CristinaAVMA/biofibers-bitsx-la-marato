"""alertas.py · Qué alerta de mañana se muestra y qué se lee en voz alta (Fase 2 UX).

Sin Streamlit ni base de datos: se puede probar aislado (probar_app.py). La app pinta lo que devuelve
contenido_alerta() y lee en voz alta texto_audio(), así pantalla y voz dicen siempre lo mismo.
"""
from __future__ import annotations

import riesgo
from i18n import t

BLOQUE_FACTOR = {  # causa principal -> bloque de texto. Cualquier otro código cae en "energia".
    "calor": "calor", "noche_tropical": "calor", "calor_humedo": "calor",
    "estres_alto": "estres", "poco_sueno": "estres", "sueno_irregular": "estres",
    "primer_frio": "frio", "cambio_brusco": "frio", "temp_inestable": "frio", "amplitud": "frio", "presion": "frio",
    "exceso_actividad": "energia", "fatiga_arrastrada": "energia", "horas_luz": "energia",
}
UMBRAL_HUMEDAD_CALOR = 25  # °C de máxima prevista: humedad con calor -> CALOR; si no -> CAMBIO DE TIEMPO
# Avisos meteorológicos de la previsión (deciden si se puede decir «tiempo estable»)
AVISOS_CALOR = ("calor", "noche_tropical", "calor_humedo")
AVISOS_FRIO = ("primer_frio", "cambio_brusco", "temp_inestable", "amplitud")
UMBRAL_AMPLITUD = 15  # °C entre máxima y mínima previstas


def bloque_de(cod, clima_man):
    if cod == "humedad":
        tmax = (clima_man or {}).get("temp_max")
        return "calor" if tmax is not None and tmax == tmax and tmax >= UMBRAL_HUMEDAD_CALOR else "frio"
    return BLOQUE_FACTOR.get(cod, "energia")


def causa_principal(factores, clima_man):
    """Bloque con más puntos sumados; empate -> el del factor más fuerte. Sin factores -> energía (respaldo)."""
    puntos, orden = {}, []
    for cod, pts in factores:
        b = bloque_de(cod, clima_man)
        puntos[b] = puntos.get(b, 0) + pts
        if b not in orden:
            orden.append(b)
    if not puntos:
        return "energia"
    return max(orden, key=lambda b: (puntos[b], -orden.index(b)))


def avisos_meteo(clima_man, factores=()):
    """Avisos de la previsión de mañana: reglas de clima de riesgo.py + amplitud + los que señale el modelo.
    Ordenados con el calor primero."""
    cods = {c for c, _ in riesgo.factores_clima(clima_man)} if clima_man else set()
    if clima_man:
        tmax, tmin = clima_man.get("temp_max"), clima_man.get("temp_min")
        if tmax is not None and tmin is not None and tmax == tmax and tmin == tmin and tmax - tmin >= UMBRAL_AMPLITUD:
            cods.add("amplitud")
    cods |= {c for c, _ in factores if c in AVISOS_CALOR + AVISOS_FRIO}
    return [c for c in AVISOS_CALOR + AVISOS_FRIO if c in cods]


def contenido_alerta(res, clima_man, reg):
    """Devuelve lo que hay que mostrar: tipo (roja/amarilla/verde), título, mensaje, consejos y aviso alto."""
    if res["derivar_neurologia"]:
        return {"tipo": "roja", "titulo": t("rojo_titulo"), "mensaje": t("rojo_msg"), "accion": t("rojo_accion"),
                "consejos": [], "alto": None}
    nivel = res["nivel_riesgo"]
    alto = t("alto_aviso") if nivel == "alto" else None
    if nivel in ("medio", "alto") or reg.get("sintoma_duracion") == "lt24":
        b = causa_principal(res["factores"], clima_man)
        return {"tipo": "amarilla", "bloque": b, "titulo": t(f"b_{b}_titulo"), "mensaje": t(f"b_{b}_msg"),
                "consejos": [t(f"b_{b}_c{i}") for i in (1, 2, 3)], "alto": alto}
    avisos = avisos_meteo(clima_man, res["factores"])
    if not avisos:
        return {"tipo": "verde", "bloque": "verde", "titulo": t("verde_titulo"), "mensaje": t("verde_msg"),
                "consejos": [t("verde_c1"), t("verde_c2")], "alto": None}
    if avisos[0] in AVISOS_CALOR:  # si coinciden varios, prioriza el calor
        return {"tipo": "verde", "bloque": "verde_calor", "titulo": t("verde_aviso_titulo"),
                "mensaje": t("verde_calor_msg"), "consejos": [t("verde_c1"), t("verde_calor_c2")], "alto": None}
    return {"tipo": "verde", "bloque": "verde_frio", "titulo": t("verde_aviso_titulo"),
            "mensaje": t("verde_frio_msg"), "consejos": [t("verde_c1"), t("verde_c2")], "alto": None}


def texto_audio(res, clima_man, reg, factores_txt=(), ayudas_txt=()):
    """Texto que lee «Escuchar el resultado». En la alerta roja: solo título, mensaje y acción (sin factores
    ni consejos de autocuidado)."""
    c = contenido_alerta(res, clima_man, reg)
    if c["tipo"] == "roja":
        return f"{c['titulo']}. {c['mensaje']} {c['accion']}"
    partes = [f"{t('riesgo_titulo')}: {res['riesgo_pct']:.0f} %, {t('nivel_' + res['nivel_riesgo'])}."]
    if c["alto"]:
        partes.append(c["alto"])
    partes += [c["titulo"] + ".", c["mensaje"], t("consejos") + ":", *c["consejos"]]
    if factores_txt:
        partes.append(t("suben") + ": " + ", ".join(factores_txt) + ".")
    if ayudas_txt:
        partes.append(t("protegen") + ": " + ", ".join(ayudas_txt) + ".")
    return " ".join(partes)
