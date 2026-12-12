"""voz.py · Accesibilidad por voz: dictado (Web Speech API, en el navegador) y lectura en voz alta (speechSynthesis).

El audio no sale de Python: el reconocimiento lo hace el navegador (Chrome/Edge; necesita localhost o HTTPS).
"""
from __future__ import annotations

import html
import json
import re
import unicodedata
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

_dictado = components.declare_component("dictado", path=str(Path(__file__).parent / "componentes" / "dictado"))

LANG_BCP47 = {"es": "es-ES", "ca": "ca-ES"}


def dictado(idioma: str, etiqueta: str, escuchando: str, no_soportado: str, key: str):
    """Devuelve {'texto': str, 'ts': int} cuando termina un dictado, o None."""
    return _dictado(lang=LANG_BCP47.get(idioma, "es-ES"), etiqueta=etiqueta, escuchando=escuchando,
                    no_soportado=no_soportado, key=key, default=None)


def leer(texto: str, idioma: str, etiqueta: str, key: str = "tts"):
    """Botón que lee el texto en voz alta con la voz del sistema."""
    lang = LANG_BCP47.get(idioma, "es-ES")
    st.iframe(f"""
<button id="b" style="font-size:1.1rem;padding:.6rem 1.1rem;border-radius:.6rem;border:2px solid #1f4e79;
 background:#fff;color:#1f4e79;cursor:pointer;min-height:2.8rem">{html.escape(etiqueta)}</button>
<script>
const t = {json.dumps(texto)};
document.getElementById("b").onclick = () => {{
  speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(t); u.lang = "{lang}"; u.rate = 0.95;
  const v = speechSynthesis.getVoices().find(x => x.lang && x.lang.toLowerCase().startsWith("{lang[:2]}"));
  if (v) u.voice = v;
  speechSynthesis.speak(u);
}};
</script>""", height=64)


# ------------------------------------------------------------------ análisis del dictado
_NUMEROS = {
    "cero": 0, "zero": 0, "uno": 1, "una": 1, "un": 1, "u": 1, "dos": 2, "dues": 2, "tres": 3, "cuatro": 4,
    "quatre": 4, "cinco": 5, "cinc": 5, "seis": 6, "sis": 6, "siete": 7, "set": 7, "ocho": 8, "vuit": 8,
    "nueve": 9, "nou": 9, "diez": 10, "deu": 10, "once": 11, "onze": 11, "doce": 12, "dotze": 12,
}
_CAMPOS = {
    "sintomas": r"sintoma\w*|simptoma\w*|simptomes|dolor",
    "fatiga": r"fatiga|cansancio|cansament|cansada|cansado|cansat\w*",
    "horas_sueno": r"dormi\w*|dormit|sueno|son|hores de son|horas de sueno",
    "estres": r"estres\w*",
    "actividad_fisica": r"actividad|activitat|ejercicio|exercici|deporte|esport",
}


def _normalizar(txt: str) -> str:
    txt = unicodedata.normalize("NFKD", txt.lower())
    txt = "".join(c for c in txt if not unicodedata.combining(c))
    txt = re.sub(r"(\d+)\s*(?:y|i)\s*media|(\d+)\s*(?:i)\s*mitja", lambda m: f"{m.group(1) or m.group(2)}.5", txt)
    palabras = []
    for p in re.findall(r"[a-z]+|\d+(?:[.,]\d+)?|[,;.]", txt):
        if p in ",;.":
            palabras.append("|")  # separador: un dato no "salta" de una frase a otra
        else:
            palabras.append(str(_NUMEROS[p]) if p in _NUMEROS else p.replace(",", "."))
    txt = " ".join(palabras)
    return re.sub(r"(\d+) (?:(horas|hores) )?(?:y|i) (?:media|mitja)", lambda m: f"{m.group(1)}.5 {m.group(2) or ''}", txt)


def parsear(texto: str) -> dict:
    """«fatiga siete, dormí seis horas y media, estrés cuatro» -> {'fatiga': 7, 'horas_sueno': 6.5, 'estres': 4}."""
    t = _normalizar(texto)
    out = {}
    for campo, patron in _CAMPOS.items():
        m = re.search(rf"(\d+(?:\.\d+)?)\s+(?:de|d)\s+(?:{patron})\b", t)  # «siete de fatiga»
        if not m:  # «fatiga siete», «he dormido seis horas»
            m = re.search(rf"\b(?:{patron})\b(?:\s+(?!y\b|i\b)[a-z]+){{0,3}}?\s+(\d+(?:\.\d+)?)", t)
        if m:
            valor = float(m.group(1))
            if campo == "horas_sueno":
                out[campo] = min(24.0, valor)
            else:
                out[campo] = int(min(10, round(valor)))
    return out
