"""probar_app.py · Prueba automática de la app (Streamlit AppTest), sin navegador.

    python probar_app.py                         usa DATABASE_URL de .env (p. ej. tu MySQL)
    python probar_app.py --sqlite                usa sqlite:///dema_millor_demo.db SOLO en este proceso
                                                 (no lee ni modifica la URL de tu .env)
    python probar_app.py --url "sqlite:///otra.db"

Recorre todas las secciones × todos los perfiles × Español y Català (y los 3 modos de Demo Clima en "Hoy")
y comprueba: que no hay excepciones, que no quedan claves de i18n sin traducir, qué motor y qué modelo
muestra la barra lateral, y que el aviso de síntoma > 24 h sigue saliendo cuando toca. Es de solo lectura:
no envía formularios, así que no escribe nada en la base de datos.
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sqlite", action="store_true", help="probar contra sqlite:///dema_millor_demo.db")
    ap.add_argument("--url", help="URL de base de datos solo para esta prueba")
    a = ap.parse_args()
    copia_sqlite = None
    if a.sqlite or a.url:
        # load_dotenv() no pisa variables ya definidas: .env queda intacto y sin usar para DATABASE_URL
        url = a.url or "sqlite:///dema_millor_demo.db"
        if url.startswith("sqlite:///"):
            # SQLite: se prueba sobre una COPIA temporal, así las pruebas de «Guardar» no tocan tu base de demo
            import shutil
            import tempfile
            origen = Path(url[len("sqlite:///"):])
            if origen.exists():
                copia_sqlite = Path(tempfile.mkdtemp()) / "prueba.db"
                shutil.copy(origen, copia_sqlite)
                url = f"sqlite:///{copia_sqlite.as_posix()}"
        os.environ["DATABASE_URL"] = url
    os.environ.setdefault("DISABLE_SQLALCHEMY_CEXT_RUNTIME", "1")

    from streamlit.testing.v1 import AppTest

    import db
    import i18n

    db.usar()
    print(f"Motor de la prueba: {db.url_enmascarada()}")
    try:
        ids = [int(i) for i in db.listar_pacientes()["id_paciente"]] if db.esquema_existe() else []
    except Exception as ex:  # noqa: BLE001
        print(f"✗ No se puede leer la base de datos: {ex}")
        return 1
    claves = set(i18n.T)
    fallos, pruebas, t0 = [], 0, time.perf_counter()

    def ejecutar(lang, seccion, id_p=None, modo="real"):
        nonlocal pruebas
        at = AppTest.from_file(str(BASE_DIR / "app.py"), default_timeout=120)
        at.session_state["lang"], at.session_state["seccion"], at.session_state["modo_clima"] = lang, seccion, modo
        if id_p is not None:
            at.session_state["id_paciente"] = id_p
        at.run()
        pruebas += 1
        etiqueta = f"[{lang}] {seccion} perfil={id_p} clima={modo}"
        if at.exception:
            fallos.append(f"{etiqueta}: EXCEPCIÓN {at.exception[0].value[:200]}")
        textos = [e.value for grupo in (at.markdown, at.caption, at.error, at.warning, at.info, at.success,
                                         at.subheader, at.header) for e in grupo if isinstance(e.value, str)]
        crudas = sorted({x for x in textos if x.strip() in claves})
        if crudas:
            fallos.append(f"{etiqueta}: claves sin traducir {crudas}")
        return at

    if not ids:
        at = ejecutar("es", "conector")
        print("Sin datos: solo se ha probado el Conector BBDD.")
    for lang in ("es", "ca"):
        i18n.set_idioma(lang)
        aviso_24h = i18n.t("rojo_titulo")  # Fase 2: la alerta roja es un bloque propio (antes st.error)
        for id_p in ids:
            for seccion in ("hoy", "consulta", "coste", "privacidad", "conector"):
                modos = ("real", "tropical", "frio") if seccion == "hoy" else ("real",)
                for modo in modos:
                    at = ejecutar(lang, seccion, id_p, modo)
                    if seccion == "hoy" and modo == "real":
                        cap = next((c.value for c in at.sidebar.caption if "·" in c.value), "?")
                        hoy_gt24 = any(aviso_24h in e.value for e in at.markdown)
                        if any(i18n.t("modelo_ml") in c.value or i18n.t("modelo_regla") in c.value for c in at.caption):
                            fallos.append(f"[{lang}] perfil {id_p}: Avui sigue mostrando el texto técnico del modelo")
                        print(f"  [{lang}] perfil {id_p}: barra lateral «{cap}»"
                              f"{' · aviso > 24 h visible' if hoy_gt24 else ''}")
    # Fase 1 UX: navegación con botones, idioma, Demo Clima en el desplegable y Modo accesible
    for lang in ("es", "ca"):
        i18n.set_idioma(lang)
        at = AppTest.from_file(str(BASE_DIR / "app.py"), default_timeout=120)
        at.session_state["lang"] = lang
        if ids:
            at.session_state["id_paciente"] = ids[-1]
        at.run()
        pruebas += 1
        if at.exception:
            fallos.append(f"[{lang}] navegación: EXCEPCIÓN {at.exception[0].value[:200]}")
            continue
        if any(r.label == "Idioma / Idioma" for r in at.sidebar.radio):
            fallos.append(f"[{lang}] sigue la etiqueta «Idioma / Idioma»")
        if not any(i18n.t("no_diagnostica") in e.value for e in at.sidebar.info):
            fallos.append(f"[{lang}] falta el aviso de seguridad en la barra lateral")
        # Los dos apartados informativos van justo debajo de «Detalles técnicos», también en modo accesible
        esperados = ["⚙️ " + i18n.t("ajustes_demo"), "📚 " + i18n.t("datos_titulo"), "📈 " + i18n.t("riesgo_info_titulo")]
        for acc in (False, True):
            at.session_state["accesible"] = acc
            at.run()
            pruebas += 1
            if [e.label for e in at.sidebar.expander][-3:] != esperados:
                fallos.append(f"[{lang}] accesible={acc}: faltan los apartados de datos y modelo de riesgo")
            cuerpo = [m.value for m in at.sidebar.markdown]
            if i18n.t("datos_texto") not in cuerpo or i18n.t("riesgo_info_texto") not in cuerpo:
                fallos.append(f"[{lang}] accesible={acc}: falta el texto de los apartados de datos o modelo de riesgo")
        at.session_state["accesible"] = False
        at.run()
        destinos = ("hoy", "consulta", "coste", "privacidad", "conector") if ids else ("conector",)
        nav = [b.key for b in at.sidebar.button if str(b.key).startswith("nav_")]
        if nav != [f"nav_{d}" for d in destinos]:
            fallos.append(f"[{lang}] botones de navegación inesperados: {nav}")
        for destino in reversed(destinos):
            at.button(key=f"nav_{destino}").click().run()
            pruebas += 1
            if at.exception or at.session_state["seccion"] != destino:
                fallos.append(f"[{lang}] el botón «{destino}» no navega"
                              + (f": {at.exception[0].value[:200]}" if at.exception else ""))
            elif at.button(key=f"nav_{destino}").proto.type != "primary":
                fallos.append(f"[{lang}] el botón activo «{destino}» no se resalta")
        if ids:
            at.button(key="nav_hoy").click().run()
            at.sidebar.radio(key="modo_clima").set_value("tropical").run()
            at.selectbox(key="id_paciente").set_value(ids[0]).run()
            pruebas += 2
            if at.exception or at.session_state["modo_clima"] != "tropical" or at.session_state["seccion"] != "hoy":
                fallos.append(f"[{lang}] se pierde sección o Demo Clima al cambiar de perfil")
        at.session_state["accesible"] = True
        for destino in destinos:
            at.session_state["seccion"] = destino
            at.run()
            pruebas += 1
            if at.exception:
                fallos.append(f"[{lang}] modo accesible en «{destino}»: EXCEPCIÓN {at.exception[0].value[:200]}")
        print(f"  [{lang}] navegación por botones, Demo Clima y modo accesible revisados")

    # Fase 2 UX: formulario oculto tras registrar, edición, alerta roja sin autocuidado, racha y Privacidad
    def md(at):
        return " ".join(e.value for e in at.markdown if isinstance(e.value, str))

    for lang in ("es", "ca"):
        i18n.set_idioma(lang)
        T = i18n.t
        for id_p in ids:
            at = AppTest.from_file(str(BASE_DIR / "app.py"), default_timeout=120)
            at.session_state["lang"], at.session_state["seccion"], at.session_state["id_paciente"] = lang, "hoy", id_p
            at.run()
            pruebas += 1
            et = f"[{lang}] Fase 2 perfil={id_p}"
            if at.exception:
                fallos.append(f"{et}: EXCEPCIÓN {at.exception[0].value[:200]}")
                continue
            texto = md(at)
            if T("intro_titulo") not in " ".join(e.label for e in at.expander):
                fallos.append(f"{et}: falta «¿Qué es Demà, millor?»")
            registrado = T("resumen_hoy") in texto
            if not registrado:
                if not at.slider:
                    fallos.append(f"{et}: sin registro hoy y sin formulario")
                print(f"  [{lang}] perfil {id_p}: sin registro hoy → formulario visible")
                continue
            if at.slider:
                fallos.append(f"{et}: el formulario sigue visible con el registro ya guardado")
            rojo = T("rojo_titulo") in texto
            if rojo:
                if T("consejos") in texto or "class='chip chip-sube'" in texto or "%</div>" in texto:
                    fallos.append(f"{et}: la alerta roja muestra porcentaje, factores o consejos")
                if not at.get("download_button"):
                    fallos.append(f"{et}: falta la descarga del resumen imprimible")
                boton_editar = "editar_rojo"
            else:
                bloques = [b for b in ("verde", "b_calor", "b_estres", "b_frio", "b_energia")
                           if T(f"{b}_titulo") in texto]
                if len(bloques) != 1:
                    fallos.append(f"{et}: se esperaba un bloque de alerta y hay {bloques}")
                boton_editar = "editar_resumen"
            at.button(key=boton_editar).click().run()
            pruebas += 1
            if at.exception or not at.slider:
                fallos.append(f"{et}: «Editar registro» no reabre el formulario")
            at.selectbox(key="id_paciente").set_value(ids[0] if id_p != ids[0] else ids[-1]).run()
            at.selectbox(key="id_paciente").set_value(id_p).run()
            pruebas += 2
            if at.exception or at.slider:
                fallos.append(f"{et}: al cambiar de perfil no se cierra la edición")
            resumen = []
            for modo in ("tropical", "frio", "real"):
                at.sidebar.radio(key="modo_clima").set_value(modo).run()
                pruebas += 1
                texto = md(at)
                if at.exception or at.slider or T("resumen_hoy") not in texto:
                    fallos.append(f"{et}: Demo Clima «{modo}» no actualiza la predicción con el formulario oculto")
                b = next((b for b in ("rojo", "verde", "verde_aviso", "b_calor", "b_estres", "b_frio", "b_energia")
                          if T(f"{b}_titulo") in texto), "?")
                alto = " + aviso alto" if T("alto_aviso") in texto else ""
                resumen.append(f"{modo}: {b}{alto}")
            at.button(key="ocultar_racha").click().run()
            ok_ocultar = not at.exception and any(b.key == "mostrar_racha" for b in at.button)
            at.button(key="mostrar_racha").click().run()
            at.button(key="ver_mes").click().run()
            pruebas += 3
            if not ok_ocultar or at.exception or T("ley_rojo") not in md(at):
                fallos.append(f"{et}: ocultar/mostrar racha o calendario mensual con leyenda fallan")
            at.session_state["accesible"] = True
            at.run()
            pruebas += 1
            if at.exception:
                fallos.append(f"{et}: modo accesible: EXCEPCIÓN {at.exception[0].value[:200]}")
            print(f"  [{lang}] perfil {id_p}: {'ROJA' if rojo else 'registrado'} · " + " · ".join(resumen))
        if ids:
            at = AppTest.from_file(str(BASE_DIR / "app.py"), default_timeout=120)
            at.session_state["lang"], at.session_state["seccion"] = lang, "privacidad"
            at.run()
            pruebas += 1
            if at.exception or len(at.toggle) < 4 or not at.toggle(key="priv_clima").value:
                fallos.append(f"[{lang}] Privacidad: faltan los 3 controles (clima activo)")

    # ux-fase2d: voz. Texto preparado (decimales y unidades) y JavaScript del botón sin errores de sintaxis
    import json
    import shutil
    import subprocess
    import tempfile as _tmp
    import voz as _voz
    casos_voz = {"es": ("Has dormido bien (7.5 h). Riesgo: 40 %.", "7,5 horas", "40 por ciento"),
                 "ca": ("Has dormit bé (7.5 h). L'estrès: 40 %.", "7,5 hores", "40 per cent")}
    for lang, (entrada, h_esp, pct_esp) in casos_voz.items():
        listo = _voz.preparar_texto(entrada, lang)
        if h_esp not in listo or pct_esp not in listo or "7.5" in listo:
            fallos.append(f"[{lang}] voz: decimales/unidades mal preparados: {listo!r}")
        pagina = _voz.html_lector(entrada, lang, "Escuchar", "Detener", accesible=(lang == "ca"), sin_voz="SIN VOZ")
        js = pagina[pagina.index("<script>") + 8:pagina.index("</script>")]
        linea = next((x for x in js.splitlines() if "TEXTO.replace" in x), "")
        if '"$1\\n"' not in linea or "localService" not in js:
            fallos.append(f"[{lang}] voz: el JavaScript del botón no es el esperado ({linea.strip()[:80]})")
        if shutil.which("node"):  # si hay Node, comprueba la sintaxis real del JavaScript
            with _tmp.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as fjs:
                fjs.write(js)
            r = subprocess.run(["node", "--check", fjs.name], capture_output=True, text=True)
            if r.returncode != 0:
                fallos.append(f"[{lang}] voz: JavaScript con error de sintaxis: {r.stderr[:200]}")
    # ux-fase3b: el catalán solo se lee con voz catalana; si no la hay, el botón lo dice (simulado con Node)
    simulador = r"""
const salida = {habla: [], aviso: ""};
const el = {b: {textContent: "", setAttribute() {}, onclick: null}, aviso: {set textContent(v) { salida.aviso = v; }}};
global.document = {getElementById: id => el[id]};
global.window = {speechSynthesis: {getVoices: () => VOCES, speak: u => salida.habla.push(u.voice ? u.voice.name : "defecto"),
                                    cancel() {}, resume() {}, set onvoiceschanged(f) {}}};
global.SpeechSynthesisUtterance = function (t) { this.text = t; };
setTimeout(() => el.b.onclick(), 10);
setTimeout(() => { console.log(JSON.stringify(salida)); process.exit(0); }, 900);
"""
    casos_catalan = {
        "solo_espanola": ([{"name": "Helena", "lang": "es-ES", "localService": True}], "aviso"),
        "con_herena": ([{"name": "Helena", "lang": "es-ES", "localService": True},
                        {"name": "Herena", "lang": "ca-ES", "localService": True}], "Herena"),
        "catalana_remota": ([{"name": "Helena", "lang": "es-ES", "localService": True},
                             {"name": "Joana Online", "lang": "ca-ES", "localService": False}], "aviso"),
    }
    if shutil.which("node"):
        pagina = _voz.html_lector("Demà: risc baix.", "ca", "Escoltar", "Aturar", sin_voz="SIN VOZ")
        js = pagina[pagina.index("<script>") + 8:pagina.index("</script>")]
        for caso, (voces_sim, esperado) in casos_catalan.items():
            with _tmp.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as fjs:
                fjs.write(f"const VOCES = {json.dumps(voces_sim)};\n" + simulador + js)
            r = subprocess.run(["node", fjs.name], capture_output=True, text=True, timeout=30)
            try:
                res = json.loads(r.stdout.strip().splitlines()[-1])
            except Exception:  # noqa: BLE001
                fallos.append(f"[ca] voz simulada «{caso}»: no se pudo ejecutar ({r.stderr[:150]})")
                continue
            ok = (res["aviso"] == "SIN VOZ" and not res["habla"]) if esperado == "aviso" else \
                (res["habla"] and set(res["habla"]) == {esperado} and not res["aviso"])
            if not ok:
                fallos.append(f"[ca] voz simulada «{caso}»: {res}")
    print("  voz: decimales, unidades y JavaScript del botón revisados"
          + (" · catalán solo con voz catalana (simulado con Node)" if shutil.which("node") else "")
          + (" (sintaxis comprobada con Node)" if shutil.which("node") else ""))

    # ux-fase2c: reproduce un servidor Streamlit con un voz.py ANTERIOR en memoria (caso real del TypeError).
    # Cada AppTest importa los modulos frescos, por eso las pruebas pasaban aunque el servidor fallara.
    import inspect
    import voz as voz_mod
    if "sin_voz" not in inspect.signature(voz_mod.leer).parameters:
        fallos.append("voz.py del disco no tiene la firma nueva de leer()")
    original = voz_mod.leer

    def leer_antiguo(texto, idioma, etiqueta, etiqueta_parar, key="tts", accesible=False):  # firma de ux-fase2d
        return None

    voz_mod.leer = leer_antiguo
    try:
        for id_p in ids:
            at = AppTest.from_file(str(BASE_DIR / "app.py"), default_timeout=120)
            at.session_state["seccion"], at.session_state["id_paciente"] = "hoy", id_p
            at.run()
            pruebas += 1
            if at.exception:
                fallos.append(f"perfil {id_p}: con un voz.py viejo en memoria Avui falla: {at.exception[0].value[:160]}")
    finally:
        sys.modules["voz"].leer = original if sys.modules["voz"].leer is leer_antiguo else sys.modules["voz"].leer
    print("  Avui con un voz.py antiguo en memoria: revisado (la app lo recarga)")

    # ux-fase2b: texto de audio, formulario reactivo con horas condicionales y Guardar (solo en copia SQLite)
    import alertas
    from datetime import date
    for lang in ("es", "ca"):
        i18n.set_idioma(lang)
        T = i18n.t
        calor = {"temp_max": 34, "temp_min": 22, "sensacion_termica_max": 36, "cambio_temp_24h": 1,
                 "variabilidad_temp_7d": 1, "noche_tropical": 1, "humedad_media": 50}
        suave = {"temp_max": 18, "temp_min": 10, "sensacion_termica_max": 18, "cambio_temp_24h": 1,
                 "variabilidad_temp_7d": 1, "noche_tropical": 0, "humedad_media": 60}
        frio = dict(suave, temp_min=3, cambio_temp_24h=-7)
        base = {"riesgo_pct": 10.0, "nivel_riesgo": "bajo", "factores": [], "top2": [],
                "flag_no_explicado": False, "derivar_neurologia": False}
        reg = {"sintoma_duracion": "no"}
        casos = {"verde": (base, suave), "verde_calor": (base, calor), "verde_frio": (base, frio)}
        for esperado, (r, c) in casos.items():
            got = alertas.contenido_alerta(r, c, reg)["bloque"]
            if got != esperado:
                fallos.append(f"[{lang}] alerta verde con clima {esperado}: sale {got}")
        if T("verde_calor_c2") not in alertas.texto_audio(base, calor, reg):
            fallos.append(f"[{lang}] el audio no lee el consejo de calor")
        rojo = dict(base, derivar_neurologia=True, factores=[("calor", 20)])
        audio_rojo = alertas.texto_audio(rojo, calor, {"sintoma_duracion": "gt24"}, ["x"], ["y"])
        if T("consejos") in audio_rojo or T("suben") in audio_rojo or T("rojo_accion") not in audio_rojo:
            fallos.append(f"[{lang}] el audio de la alerta roja lee factores o consejos")
        alto = dict(base, nivel_riesgo="alto", riesgo_pct=80.0, factores=[("noche_tropical", 30)])
        c_alto = alertas.contenido_alerta(alto, calor, reg)
        if c_alto["bloque"] != "calor" or not c_alto["alto"]:
            fallos.append(f"[{lang}] riesgo alto con calor no da bloque CALOR + aviso alto")

        for id_p in ids:
            at = AppTest.from_file(str(BASE_DIR / "app.py"), default_timeout=120)
            at.session_state["lang"], at.session_state["seccion"], at.session_state["id_paciente"] = lang, "hoy", id_p
            at.run()
            et = f"[{lang}] fase2b perfil={id_p}"
            registrado = not at.slider
            if registrado:
                if any(b.key == "cancelar_edicion" for b in at.button):
                    fallos.append(f"{et}: «Cancelar» visible sin estar editando")
                boton = "editar_rojo" if any(b.key == "editar_rojo" for b in at.button) else "editar_resumen"
                if sum(b.key in ("editar_rojo", "editar_resumen") for b in at.button) != 1:
                    fallos.append(f"{et}: botón Editar duplicado o ausente")
                at.button(key=boton).click().run()
                if not any(b.key == "cancelar_edicion" for b in at.button):
                    fallos.append(f"{et}: falta «Cancelar» al editar")
            elif any(b.key == "cancelar_edicion" for b in at.button):
                fallos.append(f"{et}: «Cancelar» en el primer registro del día")
            if not registrado and any(b.key in ("editar_rojo", "editar_resumen") for b in at.button):
                fallos.append(f"{et}: «Editar registro de hoy» visible sin registro guardado hoy")
            if any(e.label.startswith("🎙") for e in at.expander):
                fallos.append(f"{et}: el dictado sigue dentro de un desplegable")
            claves = lambda: {n.key for n in at.number_input}  # noqa: E731
            pasos = [("lt24", {"f_horas_lt24"}), ("gt24", {"f_horas_gt24"}), ("no", set()), ("lt24", {"f_horas_lt24"})]
            for dur, esperado in pasos:
                at.radio(key="f_duracion").set_value(dur).run()
                pruebas += 1
                if at.exception or claves() != esperado:
                    fallos.append(f"{et}: horas con «{dur}»: {sorted(claves())}"
                                  + (f" EXCEPCIÓN {at.exception[0].value[:150]}" if at.exception else ""))
            if at.number_input(key="f_horas_lt24").value != 6 and not registrado:
                fallos.append(f"{et}: < 24 h no empieza en 6 h")
            at.radio(key="f_duracion").set_value("gt24").run()
            if at.number_input(key="f_horas_gt24").value < 25:
                fallos.append(f"{et}: > 24 h por debajo del umbral de la alerta roja")
            if copia_sqlite:  # Guardar de verdad, solo sobre la copia temporal
                at.radio(key="f_duracion").set_value("no").run()
                at.slider(key="f_fatiga").set_value(5).run()
                at.button(key="guardar_registro").click().run()
                pruebas += 3
                hoy_reg = db.registros(id_p, date.today(), date.today())
                h = hoy_reg.iloc[0]["duracion_sintoma_h"] if not hoy_reg.empty else "sin fila"
                if at.exception or at.slider or hoy_reg.empty or hoy_reg.iloc[0]["sintoma_duracion"] != "no" \
                        or (h is not None and h == h):
                    fallos.append(f"{et}: Guardar con «No» no oculta el formulario o deja horas residuales ({h})")
                at.button(key="editar_resumen").click().run()
                at.radio(key="f_duracion").set_value("lt24").run()
                at.number_input(key="f_horas_lt24").set_value(9).run()
                at.button(key="guardar_registro").click().run()
                at.button(key="editar_resumen").click().run()
                pruebas += 5
                if at.exception or at.radio(key="f_duracion").value != "lt24" or at.number_input(key="f_horas_lt24").value != 9:
                    fallos.append(f"{et}: al editar no se precargan las horas guardadas")
                at.button(key="cancelar_edicion").click().run()
                if at.exception or at.slider:
                    fallos.append(f"{et}: «Cancelar» no cierra el formulario")
            print(f"  [{lang}] perfil {id_p}: formulario reactivo y horas condicionales revisados"
                  + (" (+ Guardar en copia SQLite)" if copia_sqlite else ""))


    # ux-fase3: Per a la consulta (píldoras, métricas, tarjeta, escalas) y Cost ocult (Mensual/Anual, nombres, €)
    import re
    from datetime import date as _date

    def figuras(at):
        out = {}
        for el in at.get("plotly_chart"):
            try:
                spec = json.loads(el.proto.spec)
            except Exception:  # noqa: BLE001
                continue
            out[el.proto.id] = spec
        return out

    def textos_fig(spec):
        partes = []
        for tr in spec.get("data", []):
            for k in ("x", "text", "name"):
                v = tr.get(k)
                if isinstance(v, list):
                    partes += [str(x) for x in v]
                elif v is not None:
                    partes.append(str(v))
        return partes

    nombres_crudos = [c for c in db.CCAA if c not in ("Madrid", "Catalunya")]  # los que llevan tilde
    for lang in ("es", "ca"):
        i18n.set_idioma(lang)
        T = i18n.t
        for id_p in ids:
            et = f"[{lang}] fase3 perfil={id_p}"
            for acc in (False, True):
                at = AppTest.from_file(str(BASE_DIR / "app.py"), default_timeout=120)
                at.session_state["lang"], at.session_state["seccion"] = lang, "consulta"
                at.session_state["id_paciente"], at.session_state["accesible"] = id_p, acc
                at.run()
                pruebas += 1
                if at.exception:
                    fallos.append(f"{et} consulta acc={acc}: EXCEPCIÓN {at.exception[0].value[:200]}")
                    continue
                if db.registros(id_p).empty:
                    continue
                per = at.button_group(key="c_periodo")
                if per.options != [T(f"periodo_{x}") for x in ("7", "30", "90", "tot")] or per.value != "30":
                    fallos.append(f"{et}: píldoras de periodo inesperadas {per.options} = {per.value}")
                for x in ("7", "90", "tot", "30"):
                    per.set_value(x).run()
                    pruebas += 1
                    if at.exception:
                        fallos.append(f"{et}: periodo {x}: EXCEPCIÓN {at.exception[0].value[:200]}")
                met = at.button_group(key="c_metricas")
                for sel in (["temp"], [], ["sintomas", "fatiga", "riesgo", "temp"]):
                    met.set_value(sel).run()
                    pruebas += 1
                    if at.exception:
                        fallos.append(f"{et}: métricas {sel}: EXCEPCIÓN {at.exception[0].value[:200]}")
                texto = md(at)
                tarjeta = re.search(r"tarjeta-dato destacada.*?td-valor'>(.*?)</div>", texto)
                if not tarjeta or "_" in tarjeta.group(1):
                    fallos.append(f"{et}: tarjeta del desencadenante ausente o con guiones bajos")
                if any(not (m.label or "").strip() for m in at.metric):
                    fallos.append(f"{et}: métrica sin etiqueta")
                esc = db.escalas(id_p)
                for nombre, g in esc.groupby("escala"):
                    estable = len(g) > 1 and g["puntuacion"].nunique() == 1
                    if estable and f"{T('tendencia_estable')} · " not in texto:
                        fallos.append(f"{et}: {nombre} constante sin tarjeta «Estable»")
                    if len(g) > 1 and not estable and T("escala_banda", n=1, base=0).split("±")[0] not in texto + \
                            " ".join(c.value for c in at.caption):
                        fallos.append(f"{et}: {nombre} variable sin banda de cambio")
                figs = figuras(at)
                if acc and figs and not all(f.get("layout", {}).get("paper_bgcolor") == "#0B0F19" for f in figs.values()):
                    fallos.append(f"{et}: gráficos sin fondo oscuro en Modo accesible")

                at.session_state["seccion"] = "coste"
                at.run()
                pruebas += 1
                if at.exception:
                    fallos.append(f"{et} coste acc={acc}: EXCEPCIÓN {at.exception[0].value[:200]}")
                    continue
                todo = " ".join(x for f in figuras(at).values() for x in textos_fig(f))
                crudos = [c for c in nombres_crudos if re.search(rf"(?<![\wí]){c}(?!\w)", todo)]
                if crudos or "_" in todo:
                    fallos.append(f"{et}: nombres sin limpiar en Coste: {crudos or 'guion bajo'}")
                if re.search(r"\d\.\d\d €/", todo) or (todo and not re.search(r"\d,\d\d €/", todo)):
                    fallos.append(f"{et}: las tarifas unitarias no salen con 2 decimales y coma")
                if not db.gastos(id_p).empty:
                    vista = at.button_group(key="coste_vista")
                    if vista.value != "mensual":
                        fallos.append(f"{et}: Coste no empieza en Mensual")
                    vista.set_value("anual").run()
                    pruebas += 1
                    anios = {f.year for f in db.gastos(id_p)["fecha"]}
                    todo = " ".join(x for f in figuras(at).values() for x in textos_fig(f))
                    if at.exception:
                        fallos.append(f"{et}: vista Anual: EXCEPCIÓN {at.exception[0].value[:200]}")
                    elif _date.today().year in anios and f"{_date.today().year} ({T('parcial')})" not in todo:
                        fallos.append(f"{et}: el año en curso no sale marcado como parcial")
                    if re.search(r"\d,\d+ €(?!/)", " ".join(m.value for m in at.metric)):
                        fallos.append(f"{et}: totales en € con decimales")
            # Hoy: decimales visibles con coma (7,5 h), nunca «7.5 h»
            at = AppTest.from_file(str(BASE_DIR / "app.py"), default_timeout=120)
            at.session_state["lang"], at.session_state["seccion"], at.session_state["id_paciente"] = lang, "hoy", id_p
            at.run()
            pruebas += 1
            visibles = md(at) + " " + " ".join(f"{m.value} {m.proto.delta}" for m in at.metric)
            if re.search(r"\d\.\d+ h\b", visibles):
                malos = re.findall(r"\d+\.\d+ h", visibles)[:3]
                fallos.append(f"{et}: Avui muestra decimales con punto: {malos}")
        print(f"  [{lang}] Per a la consulta y Cost ocult (píldoras, métricas, tarjeta, escalas, € y nombres) revisados")


    # Tarifas definitivas por CCAA (tarifas_ccaa_limpio.csv): 19 territorios + España, N/D y nombres limpios
    import pandas as _pd
    ruta_tcc = BASE_DIR / "tarifas_ccaa_limpio.csv"
    if not ruta_tcc.exists():
        fallos.append("Falta tarifas_ccaa_limpio.csv (ejecuta py limpiar_tarifas.py)")
    else:
        crudo = ruta_tcc.read_bytes()
        if not crudo.startswith(b"\xef\xbb\xbf"):
            fallos.append("tarifas_ccaa_limpio.csv no está en UTF-8 con BOM (Power BI)")
        tcc = _pd.read_csv(ruta_tcc, encoding="utf-8-sig", sep=";", decimal=",")
        numericas = ("precio_anual_eur", "precio_mensual_eur", "dias_espera_junio2026", "dias_espera_octubre2026")
        no_num = [c for c in numericas if not _pd.api.types.is_numeric_dtype(tcc[c])]
        if no_num:
            fallos.append(f"CSV de tarifas: columnas que no se leen como número: {no_num}")
        ref_nac = tcc["es_referencia_nacional"].astype(str).str.lower().eq("true")
        claves = sorted(set(tcc["ccaa_clave"]))
        if len(tcc) != 240 or len(claves) != 20 or set(tcc.loc[ref_nac, "ccaa_clave"]) != {"Espana"} \
                or tcc.loc[~ref_nac, "ccaa_clave"].nunique() != 19:
            fallos.append(f"CSV de tarifas: se esperaban 240 filas, 19 territorios + España ({len(tcc)} filas, {len(claves)} claves)")
        despl_es = tcc[ref_nac & tcc["categoria_clave"].eq("desplazamientos")]["precio_anual_eur"]
        if despl_es.notna().any() or (tcc["precio_anual_eur"] == 0).any():
            fallos.append("CSV de tarifas: Desplazamientos de España debe quedar vacío (nunca 0)")
        dif = (tcc["precio_anual_eur"] / 12).round(2) - tcc["precio_mensual_eur"]
        if dif.abs().max() > 0.005:
            fallos.append("CSV de tarifas: precio_mensual_eur no es anual/12 con 2 decimales")
        perfiles = set(db.listar_pacientes()["ccaa"]) if ids else set()
        if not perfiles <= set(claves):
            fallos.append(f"CSV de tarifas: claves de perfiles sin tarifa {sorted(perfiles - set(claves))}")
        for lang in ("es", "ca"):
            i18n.set_idioma(lang)
            sin_nombre = [c for c in claves if f"ccaa_{c}" not in i18n.T or "_" in i18n.t(f"ccaa_{c}")]
            if sin_nombre:
                fallos.append(f"[{lang}] comunidades sin nombre traducido: {sin_nombre}")
        crudos_tcc = ("Euskadi", "Pais Vasco", "Andalucia", "Aragon", "Castilla y Leon", "Region de Murcia", "nan", "_")

        def revisar_tcc(at, et, cat, mensual):
            figs = figuras(at)
            graf = next((f for f in figs.values() if f.get("data") and len(f["data"][0].get("y", [])) == 19
                         and f["data"][0].get("orientation") == "h" and "€" in " ".join(map(str, f["data"][0].get("text", [])))), None)
            if graf is None:
                fallos.append(f"{et}: no aparece el comparador con las 19 comunidades")
                return
            textos = " ".join(x for f in figs.values() for x in textos_fig(f))
            malos = [c for c in crudos_tcc if re.search(rf"(?<![\wíáéóú]){re.escape(c)}(?![\w])", textos)]
            if malos:
                fallos.append(f"{et}: nombres o valores sin limpiar en el comparador: {malos}")
            vals = " ".join(map(str, graf["data"][0]["text"]))
            if mensual and not re.search(r"\d,\d\d €", vals) or not mensual and re.search(r"\d,\d\d €", vals):
                fallos.append(f"{et}: formato € del comparador ({'mensual' if mensual else 'anual'}): {vals[:60]}")
            metricas = {m.label: m.value for m in at.metric}
            esp = metricas.get(i18n.t("tcc_espana"))
            if cat == "desplazamientos" and (esp != "N/D" or not any("N/D" not in c.value and i18n.t("tcc_espana_nd", cat="")[:12] in c.value
                                                                   for c in at.caption)):
                fallos.append(f"{et}: España sin desplazamientos no muestra N/D ({esp})")
            if cat != "desplazamientos" and (not esp or esp == "N/D"):
                fallos.append(f"{et}: falta la referencia de España ({esp})")
            for df_el in at.dataframe:
                if "nan" in df_el.value.astype(str).to_string().lower():
                    fallos.append(f"{et}: la tabla de comunidades muestra «nan»")

        for lang in ("es", "ca"):
            i18n.set_idioma(lang)
            for n, id_p in enumerate(ids):
                for acc in (False, True):
                    at = AppTest.from_file(str(BASE_DIR / "app.py"), default_timeout=120)
                    at.session_state["lang"], at.session_state["seccion"] = lang, "coste"
                    at.session_state["id_paciente"], at.session_state["accesible"] = id_p, acc
                    at.run()
                    pruebas += 1
                    et = f"[{lang}] tarifas CCAA perfil={id_p} acc={acc}"
                    if at.exception:
                        fallos.append(f"{et}: EXCEPCIÓN {at.exception[0].value[:200]}")
                        continue
                    combinaciones = [(c, g) for c in db.CATEGORIAS_GASTO for g in ("leve", "moderado", "grave")] \
                        if (n == 0 and not acc) else [("desplazamientos", "moderado"), ("cuidados_informales", "grave")]
                    for k, (cat, grav) in enumerate(combinaciones):
                        vista = "anual" if k % 2 else "mensual"
                        at.selectbox(key="cmp_cat").set_value(cat).run()
                        at.button_group(key="cmp_grav").set_value(grav).run()
                        at.button_group(key="coste_vista").set_value(vista).run()
                        pruebas += 3
                        if at.exception:
                            fallos.append(f"{et} {cat}/{grav}/{vista}: EXCEPCIÓN {at.exception[0].value[:200]}")
                            break
                        revisar_tcc(at, f"{et} {cat}/{grav}/{vista}", cat, vista == "mensual")
        # sin el CSV la página sigue funcionando y lo explica
        os.environ["DM_TARIFAS_CCAA"] = str(BASE_DIR / "no_existe_tarifas.csv")
        try:
            at = AppTest.from_file(str(BASE_DIR / "app.py"), default_timeout=120)
            at.session_state["seccion"] = "coste"
            if ids:
                at.session_state["id_paciente"] = ids[0]
            at.run()
            pruebas += 1
            if ids and (at.exception or not any("tarifas_ccaa_limpio.csv" in e.value for e in at.info)):
                fallos.append("Sin tarifas_ccaa_limpio.csv, Coste falla o no avisa")
        finally:
            os.environ.pop("DM_TARIFAS_CCAA", None)
        print("  tarifas CCAA: 19 territorios + España, N/D, nombres limpios, Mensual/Anual y archivo ausente revisados")


    # MySQL (DATABASE_URL) es la conexión por defecto; si no responde, respaldo silencioso a la SQLite de demo
    demo = BASE_DIR / "dema_millor_demo.db"
    if demo.exists():
        previa = os.environ.get("DATABASE_URL")
        os.environ["DATABASE_URL"] = "mysql+pymysql://prueba:prueba@127.0.0.1:1/no_existe"  # puerto cerrado
        cwd = os.getcwd()
        os.chdir(BASE_DIR)
        try:
            at = AppTest.from_file(str(BASE_DIR / "app.py"), default_timeout=120)
            at.session_state["seccion"] = "conector"
            at.run()
            pruebas += 1
            if at.exception or at.session_state["db_url"] != db.URL_DEMO or any(e.value for e in at.sidebar.error):
                fallos.append("Con MySQL caído no se usa la SQLite de demo como respaldo silencioso")
        finally:
            os.chdir(cwd)
            if previa is None:
                os.environ.pop("DATABASE_URL", None)
            else:
                os.environ["DATABASE_URL"] = previa
        print("  respaldo silencioso a SQLite si MySQL no responde: revisado")

    # Autocarga de la demo: solo en SQLite vacía, nunca con pacientes ya guardados ni en otro motor
    import shutil
    import subprocess
    import tempfile

    previa = os.environ.get("DATABASE_URL")
    tmp = Path(tempfile.mkdtemp())

    def abrir(url, lang):
        nonlocal pruebas
        os.environ["DATABASE_URL"] = url
        i18n.set_idioma(lang)
        at = AppTest.from_file(str(BASE_DIR / "app.py"), default_timeout=120)
        at.session_state["lang"] = lang
        at.run()
        pruebas += 1
        return at

    def filas(url):
        db.usar(url)
        return db.contar_filas()

    try:
        for lang in ("es", "ca"):
            nueva, solo_esquema = (f"sqlite:///{(tmp / f'{n}_{lang}.db').as_posix()}" for n in ("nueva", "esquema"))
            db.usar(solo_esquema)
            db.crear_esquema()
            for nombre, url in (("SQLite nueva", nueva), ("SQLite con esquema y sin pacientes", solo_esquema)):
                at = abrir(url, lang)
                if at.exception or any(i18n.t("sin_esquema") in w.value for w in at.warning) \
                        or not at.selectbox(key="id_paciente").options or filas(url)["pacientes"] != 3:
                    fallos.append(f"[{lang}] autocarga: la {nombre} no se abre con los datos de demo")
            # con datos: se borra un registro para comprobar que la app no lo repone ni añade nada
            con_datos = tmp / f"datos_{lang}.db"
            db.engine().dispose()
            shutil.copy(tmp / f"nueva_{lang}.db", con_datos)
            import sqlite3
            con = sqlite3.connect(con_datos)
            con.execute("DELETE FROM registros_diarios WHERE id = (SELECT MIN(id) FROM registros_diarios)")
            con.commit()
            con.close()
            url = f"sqlite:///{con_datos.as_posix()}"
            antes = filas(url)
            at = abrir(url, lang)
            if at.exception or filas(url) != antes:
                fallos.append(f"[{lang}] autocarga: cambia una SQLite que ya tenía datos")
        # MySQL vacío simulado (sin conectar): no se siembra nunca
        llamadas, originales = [], (db.esquema_existe, db.sembrar_demo)
        db.esquema_existe, db.sembrar_demo = (lambda: False), (lambda *a, **k: llamadas.append(1))
        try:
            at = abrir("mysql+pymysql://prueba:prueba@127.0.0.1:1/no_existe", "es")
        finally:
            db.esquema_existe, db.sembrar_demo = originales
        if llamadas or not any(i18n.t("sin_esquema") in w.value for w in at.warning):
            fallos.append("autocarga: se intenta sembrar en MySQL")
        # Como en Streamlit Cloud: copia sin .env, sin DATABASE_URL y sin ningún .db
        nube = tmp / "nube"
        shutil.copytree(BASE_DIR / "componentes", nube / "componentes")
        for f in [*BASE_DIR.glob("*.py"), BASE_DIR / "tarifas_ccaa_limpio.csv"]:
            shutil.copy(f, nube)
        codigo = ("from streamlit.testing.v1 import AppTest\n"
                  "import db, i18n\n"
                  "at = AppTest.from_file('app.py', default_timeout=120).run()\n"
                  "assert not at.exception, at.exception\n"
                  "assert not any(i18n.t('sin_esquema') in w.value for w in at.warning), 'aviso amarillo'\n"
                  "assert at.session_state['db_url'] == db.URL_DEMO and db.contar_filas()['pacientes'] == 3\n")
        entorno = {k: v for k, v in os.environ.items() if not k.startswith("DATABASE_URL")}
        r = subprocess.run([sys.executable, "-c", codigo], cwd=nube, env=entorno, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=180)
        pruebas += 1
        if r.returncode or not (nube / "dema_millor_demo.db").exists():
            fallos.append(f"autocarga sin DATABASE_URL ni .env: {r.stderr.strip()[-300:]}")
    finally:
        if previa is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = previa
        db.usar()
        shutil.rmtree(tmp, ignore_errors=True)
    print("  autocarga de la demo: SQLite vacía, SQLite con datos, MySQL y sin DATABASE_URL revisados")

    print(f"\n{pruebas} pantallas renderizadas en {time.perf_counter() - t0:.0f} s · {len(fallos)} fallos")
    for f in fallos:
        print("  ✗", f)
    print("RESULTADO:", "OK, la app carga limpia" if not fallos else "HAY FALLOS")
    return 0 if not fallos else 1


if __name__ == "__main__":
    sys.exit(main())
