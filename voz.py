"""voz.py · Accesibilidad por voz: dictado (Web Speech API, en el navegador) y lectura en voz alta (speechSynthesis).

El audio no sale de Python: el reconocimiento lo hace el navegador (Chrome/Edge; necesita localhost o HTTPS).
"""
from __future__ import annotations

import html
import json
import re
import unicodedata
from pathlib import Path

import streamlit.components.v1 as components

_dictado = components.declare_component("dictado", path=str(Path(__file__).parent / "componentes" / "dictado"))

LANG_BCP47 = {"es": "es-ES", "ca": "ca-ES"}


def dictado(idioma: str, etiqueta: str, escuchando: str, no_soportado: str, key: str):
    """Devuelve {'texto': str, 'ts': int} cuando termina un dictado, o None."""
    return _dictado(lang=LANG_BCP47.get(idioma, "es-ES"), etiqueta=etiqueta, escuchando=escuchando,
                    no_soportado=no_soportado, key=key, default=None)


def leer(texto: str, idioma: str, etiqueta: str, etiqueta_parar: str, key: str = "tts", accesible: bool = False):
    """Botón «Escuchar / Detener» que lee el texto con la voz del sistema (speechSynthesis), sin rerun de Streamlit.

    Por qué antes no sonaba: se llamaba a speechSynthesis.cancel() y, en el mismo instante, a speak(); Chrome y
    Edge descartan en silencio el speak() que llega justo tras un cancel(). Además se fijaba lang = "ca-ES"
    aunque Windows no tenga voz catalana (sin voz válida el navegador puede no leer nada) y el texto largo
    iba en un solo bloque, que Chrome corta a los ~15 s. Ahora: cancel() -> espera breve -> speak(), voz de
    respaldo ca-ES -> es-ES -> voz por defecto (también si getVoices() llega vacío) y lectura por frases.
    """
    lang = LANG_BCP47.get(idioma, "es-ES")
    if accesible:
        estilo = ("font-size:1.25rem;padding:.7rem 1.2rem;border-radius:10px;border:3px solid #fff;"
                  "background:#ffd400;color:#000;font-weight:800;min-height:3.2rem")
        alto = 72
    else:
        estilo = ("font-size:1rem;padding:.5rem 1rem;border-radius:10px;border:2px solid #2563EB;"
                  "background:#fff;color:#1E40AF;font-weight:600;min-height:2.6rem")
        alto = 56
    components.html(f"""
<html><body style="margin:0;padding:2px 0;background:transparent;font-family:sans-serif">
<button id="b" type="button" aria-pressed="false" style="{estilo};cursor:pointer">{html.escape(etiqueta)}</button>
<script>
const TEXTO = {json.dumps(texto)}, LANG = {json.dumps(lang)};
const ESCUCHAR = {json.dumps(etiqueta)}, PARAR = {json.dumps(etiqueta_parar)};
const sintesis = window.speechSynthesis, b = document.getElementById("b");
let leyendo = false;
function estado(on) {{ leyendo = on; b.textContent = on ? PARAR : ESCUCHAR; b.setAttribute("aria-pressed", on); }}
function voz() {{
  const vs = sintesis.getVoices() || [];
  const pref = [LANG, LANG.slice(0, 2), "es-ES", "es"];
  for (const p of pref) {{
    const v = vs.find(x => x.lang && x.lang.toLowerCase().replace("_", "-").startsWith(p.toLowerCase()));
    if (v) return v;
  }}
  return null;  // sin voces cargadas: el navegador usa su voz por defecto
}}
function hablar() {{
  const frases = TEXTO.match(/[^.!?:]+[.!?:]*/g) || [TEXTO];
  const v = voz();
  frases.forEach((f, i) => {{
    const u = new SpeechSynthesisUtterance(f.trim());
    if (v) {{ u.voice = v; u.lang = v.lang; }} else {{ u.lang = LANG.startsWith("ca") ? "es-ES" : LANG; }}
    u.rate = 0.95;
    if (i === frases.length - 1) {{ u.onend = () => estado(false); }}
    u.onerror = () => estado(false);
    sintesis.speak(u);
  }});
}}
b.onclick = () => {{
  if (!sintesis) return;
  if (leyendo) {{ sintesis.cancel(); estado(false); return; }}
  sintesis.cancel();
  estado(true);
  setTimeout(() => {{ sintesis.resume(); hablar(); }}, 120);
}};
if (sintesis) {{ sintesis.getVoices(); sintesis.onvoiceschanged = () => sintesis.getVoices(); }}
</script></body></html>""", height=alto)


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
