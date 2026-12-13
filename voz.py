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


_UNIDADES = {"es": {"h": "horas", "%": " por ciento", "°C": " grados", "°": " grados"},
             "ca": {"h": "hores", "%": " per cent", "°C": " graus", "°": " graus"}}


def preparar_texto(texto: str, idioma: str) -> str:
    """Texto para la voz: «7.5 h» -> «7,5 horas», «40 %» -> «40 por ciento». Así el lector no hace pausa en el
    punto decimal ni corta la frase ahí."""
    u = _UNIDADES.get(idioma, _UNIDADES["es"])
    texto = re.sub(r"(\d)\.(\d)", r"\1,\2", texto)
    texto = re.sub(r"(\d)\s*°C", lambda m: m.group(1) + u["°C"], texto)
    texto = re.sub(r"(\d)\s*°", lambda m: m.group(1) + u["°"], texto)
    texto = re.sub(r"(\d)\s*%", lambda m: m.group(1) + u["%"], texto)
    return re.sub(r"(\d)\s*h\b", lambda m: m.group(1) + " " + u["h"], texto)


_PLANTILLA = r"""<html><body style="margin:0;padding:2px 0;background:transparent;font-family:sans-serif">
<button id="b" type="button" aria-pressed="false" style="__ESTILO__;cursor:pointer">__ETIQUETA_HTML__</button>
<span id="aviso" role="status" style="__ESTILO_AVISO__"></span>
<script>
const TEXTO = __TEXTO__, LANG = __LANG__, ESCUCHAR = __ETIQUETA__, PARAR = __PARAR__;
const SIN_VOZ = __SIN_VOZ__, REMOTAS = __REMOTAS__;
const BASE = LANG.slice(0, 2).toLowerCase();
const sintesis = window.speechSynthesis, b = document.getElementById("b"), aviso = document.getElementById("aviso");
let leyendo = false, empezo = false;
function estado(on) { leyendo = on; b.textContent = on ? PARAR : ESCUCHAR; b.setAttribute("aria-pressed", on); }
function idiomaDe(x) { return (x.lang || "").toLowerCase().replace("_", "-"); }
function voces(soloLocal) {
  // SOLO voces del mismo idioma: el catalán nunca se lee con una voz española
  const vs = (sintesis.getVoices() || []).filter(x => idiomaDe(x).startsWith(BASE) && (!soloLocal || x.localService));
  const exactas = vs.filter(x => idiomaDe(x) === LANG.toLowerCase());
  return exactas.concat(vs.filter(x => !exactas.includes(x)));
}
function elegir() {
  const locales = voces(true);
  if (locales.length) return locales;
  return REMOTAS ? voces(false) : [];
}
function frases() {
  // corta solo tras . ! ? : seguidos de espacio; los decimales ya llegan como «7,5»
  return TEXTO.replace(/([.!?:])\s+/g, "$1\n").split("\n").filter(Boolean);
}
function hablar(v) {
  const fs = frases();
  fs.forEach((f, i) => {
    const u = new SpeechSynthesisUtterance(f);
    if (v) { u.voice = v; u.lang = v.lang; } else { u.lang = LANG; }
    u.rate = 0.95;
    u.onstart = () => { empezo = true; };
    if (i === fs.length - 1) { u.onend = () => estado(false); }
    u.onerror = () => estado(false);
    sintesis.speak(u);
  });
}
function empezar(intento) {
  const lista = elegir();
  if (!lista.length) {
    if (!(sintesis.getVoices() || []).length && intento < 3) { setTimeout(() => empezar(intento + 1), 400); return; }
    if (BASE !== "es") { estado(false); aviso.textContent = SIN_VOZ; return; }  // sin voz catalana: lo dice
  }
  aviso.textContent = "";
  estado(true);
  empezo = false;
  setTimeout(() => { sintesis.resume(); hablar(lista[0] || null); }, 120);
  // si en 2,5 s no ha empezado a sonar, reintenta con OTRA voz del mismo idioma
  setTimeout(() => {
    if (leyendo && !empezo) {
      sintesis.cancel();
      if (lista.length > 1) { setTimeout(() => hablar(lista[1]), 120); }
      else if (BASE === "es") { setTimeout(() => hablar(null), 120); }
      else { estado(false); aviso.textContent = SIN_VOZ; }
    }
  }, 2500);
}
b.onclick = () => {
  if (!sintesis) { aviso.textContent = SIN_VOZ; return; }
  if (leyendo) { sintesis.cancel(); estado(false); return; }
  sintesis.cancel();
  empezar(0);
};
if (sintesis) { sintesis.getVoices(); sintesis.onvoiceschanged = () => sintesis.getVoices(); }
</script></body></html>"""


def html_lector(texto: str, idioma: str, etiqueta: str, etiqueta_parar: str, accesible: bool = False,
                sin_voz: str = "", permitir_remotas: bool = False) -> str:
    """HTML del botón «Escuchar / Detener» (separado de leer() para poder probarlo)."""
    if accesible:
        estilo = ("font-size:1.25rem;padding:.7rem 1.2rem;border-radius:10px;border:3px solid #fff;"
                  "background:#ffd400;color:#000;font-weight:800;min-height:3.2rem")
    else:
        estilo = ("font-size:1rem;padding:.5rem 1rem;border-radius:10px;border:2px solid #2563EB;"
                  "background:#fff;color:#1E40AF;font-weight:600;min-height:2.6rem")
    aviso = ("display:block;margin-top:.3rem;font-size:1.1rem;font-weight:700;color:#ffd400" if accesible
             else "display:block;margin-top:.3rem;font-size:.9rem;color:#92400E")
    valores = {"__ESTILO__": estilo, "__ESTILO_AVISO__": aviso, "__SIN_VOZ__": json.dumps(sin_voz),
               "__REMOTAS__": "true" if permitir_remotas else "false", "__ETIQUETA_HTML__": html.escape(etiqueta),
               "__TEXTO__": json.dumps(preparar_texto(texto, idioma)),
               "__LANG__": json.dumps(LANG_BCP47.get(idioma, "es-ES")),
               "__ETIQUETA__": json.dumps(etiqueta), "__PARAR__": json.dumps(etiqueta_parar)}
    out = _PLANTILLA
    for k, v in valores.items():
        out = out.replace(k, v)
    return out


def leer(texto: str, idioma: str, etiqueta: str, etiqueta_parar: str, key: str = "tts", accesible: bool = False,
         sin_voz: str = "", permitir_remotas: bool = False):
    """Botón «Escuchar / Detener» que lee el texto con la voz del navegador (speechSynthesis), sin rerun.

    Historia: antes no sonaba porque se llamaba a cancel() y a speak() en el mismo instante (Chrome/Edge
    descartan ese speak()). Después: espera tras cancel(), lectura por frases y voces LOCALES (localService).
    ux-fase3b: solo se usan voces del MISMO idioma; si en catalán no hay voz catalana, el botón lo dice
    (sin_voz) en vez de leer con una voz española. Las voces remotas (envían el texto fuera) solo si
    permitir_remotas=True.
    """
    components.html(html_lector(texto, idioma, etiqueta, etiqueta_parar, accesible, sin_voz, permitir_remotas),
                    height=(104 if accesible else 84))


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
