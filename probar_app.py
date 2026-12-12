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
    if a.sqlite or a.url:
        # load_dotenv() no pisa variables ya definidas: .env queda intacto y sin usar para DATABASE_URL
        os.environ["DATABASE_URL"] = a.url or "sqlite:///dema_millor_demo.db"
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
        aviso_24h = i18n.t("aviso_24h")
        for id_p in ids:
            for seccion in ("hoy", "consulta", "coste", "privacidad", "conector"):
                modos = ("real", "tropical", "frio") if seccion == "hoy" else ("real",)
                for modo in modos:
                    at = ejecutar(lang, seccion, id_p, modo)
                    if seccion == "hoy" and modo == "real":
                        cap = next((c.value for c in at.sidebar.caption if "·" in c.value), "?")
                        hoy_gt24 = any(aviso_24h in e.value for e in at.error)
                        modelo_txt = next((c.value for c in at.caption
                                           if i18n.t("modelo_ml") in c.value or i18n.t("modelo_regla") in c.value), "sin registro de hoy")
                        print(f"  [{lang}] perfil {id_p}: barra lateral «{cap}» · tarjeta: {modelo_txt}"
                              f"{' · aviso > 24 h visible' if hoy_gt24 else ''}")
    print(f"\n{pruebas} pantallas renderizadas en {time.perf_counter() - t0:.0f} s · {len(fallos)} fallos")
    for f in fallos:
        print("  ✗", f)
    print("RESULTADO:", "OK, la app carga limpia" if not fallos else "HAY FALLOS")
    return 0 if not fallos else 1


if __name__ == "__main__":
    sys.exit(main())
