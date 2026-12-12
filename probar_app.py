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
                        modelo_txt = next((c.value for c in at.caption
                                           if i18n.t("modelo_ml") in c.value or i18n.t("modelo_regla") in c.value), "sin registro de hoy")
                        print(f"  [{lang}] perfil {id_p}: barra lateral «{cap}» · tarjeta: {modelo_txt}"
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
        pagina = _voz.html_lector(entrada, lang, "Escuchar", "Detener", accesible=(lang == "ca"))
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
    print("  voz: decimales, unidades y JavaScript del botón revisados"
          + (" (sintaxis comprobada con Node)" if shutil.which("node") else ""))

    # ux-fase2c: reproduce un servidor Streamlit con un voz.py ANTERIOR en memoria (caso real del TypeError).
    # Cada AppTest importa los modulos frescos, por eso las pruebas pasaban aunque el servidor fallara.
    import inspect
    import voz as voz_mod
    if "etiqueta_parar" not in inspect.signature(voz_mod.leer).parameters:
        fallos.append("voz.py del disco no tiene la firma nueva de leer()")
    original = voz_mod.leer

    def leer_antiguo(texto, idioma, etiqueta, key="tts"):  # firma de voz.py antes de ux-fase2b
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

    print(f"\n{pruebas} pantallas renderizadas en {time.perf_counter() - t0:.0f} s · {len(fallos)} fallos")
    for f in fallos:
        print("  ✗", f)
    print("RESULTADO:", "OK, la app carga limpia" if not fallos else "HAY FALLOS")
    return 0 if not fallos else 1


if __name__ == "__main__":
    sys.exit(main())
