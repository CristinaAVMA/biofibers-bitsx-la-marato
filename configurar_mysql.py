"""configurar_mysql.py · Crea o actualiza .env con tu conexión MySQL (Fase 2), sin escribir la contraseña en pantalla.

    python configurar_mysql.py

  · Pide host, puerto, usuario, contraseña (oculta) y base de datos.
  · Codifica los caracteres especiales del usuario y la contraseña (@ : / # ? % & …) para la URL.
  · Si el paquete 'cryptography' no se puede cargar en este PC, añade ?ssl_check_hostname=false
    (TLS con el certificado de MySQL 8, que no necesita cryptography).
  · Escribe DATABASE_URL y DATABASE_URL_MYSQL en .env (conserva ANON_SALT y el resto de líneas),
    crea la base de datos si no existe y prueba la conexión a través de db.py.
"""
from __future__ import annotations

import getpass
import sys
from pathlib import Path
from urllib.parse import quote_plus

BASE_DIR = Path(__file__).resolve().parent
ENV = BASE_DIR / ".env"


def _preguntar(texto: str, defecto: str) -> str:
    v = input(f"{texto} [{defecto}]: ").strip()
    return v or defecto


def _cryptography_ok() -> bool:
    try:
        from cryptography.hazmat.primitives.asymmetric import rsa  # noqa: F401  (carga la parte compilada)
        return True
    except Exception:  # noqa: BLE001  (ImportError, DLL bloqueada por control de aplicaciones…)
        return False


def main() -> int:
    print("Configuración de MySQL para Demà, millor (la contraseña no se muestra al escribir).")
    host = _preguntar("Host", "localhost")
    puerto = _preguntar("Puerto", "3306")
    usuario = _preguntar("Usuario", "root")
    clave = getpass.getpass("Contraseña: ")
    bd = _preguntar("Base de datos", "dema_millor")
    url = f"mysql+pymysql://{quote_plus(usuario)}:{quote_plus(clave)}@{host}:{puerto}/{bd}"
    if not _cryptography_ok():
        url += "?ssl_check_hostname=false"
        print("· 'cryptography' no se puede cargar en este PC: uso TLS con el certificado de MySQL (no la necesita).")

    lineas = ENV.read_text(encoding="utf-8").splitlines() if ENV.exists() else []
    lineas = [ln for ln in lineas if not ln.startswith(("DATABASE_URL=", "DATABASE_URL_MYSQL="))]
    if not any(ln.startswith("ANON_SALT=") for ln in lineas):
        import secrets
        lineas.append(f"ANON_SALT={secrets.token_hex(16)}")
    lineas = [f"DATABASE_URL={url}", f"DATABASE_URL_MYSQL={url}"] + lineas
    ENV.write_text("\n".join(lineas) + "\n", encoding="utf-8")  # UTF-8 sin BOM (python-dotenv lo lee bien)
    print(f"· .env guardado en {ENV}")

    import db  # después de escribir .env no hace falta: usamos la URL directamente
    try:
        nombre = db.crear_base_datos(url)
        print(f"· Base de datos `{nombre}` lista (utf8mb4).")
    except Exception as ex:  # noqa: BLE001
        print(f"✗ No se pudo conectar con MySQL: {str(ex).splitlines()[0][:300]}")
        print("  Revisa usuario/contraseña y que el servicio MySQL esté arrancado; luego vuelve a ejecutar este script.")
        return 1
    r = db.probar_conexion(url)
    print(f"· Conexión {'OK' if r['ok'] else 'FALLIDA'} ({r['ms']} ms) · {db.url_enmascarada(url)}" if r["ok"]
          else f"✗ {r['error']}")
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
