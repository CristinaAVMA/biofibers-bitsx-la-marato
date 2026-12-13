"""limpiar_tarifas.py · Limpia el Excel de tarifas por comunidad autónoma y genera tarifas_ccaa_limpio.csv
(UTF-8 con BOM, separador «;» y coma decimal, listo para Power BI sin pasar por MySQL).

    py limpiar_tarifas.py                                  lee «tarifas_ccaa (1).xlsx» de esta carpeta
    py limpiar_tarifas.py "otra ruta.xlsx" --salida x.csv

No modifica el Excel original ni toca la base de datos: solo escribe el CSV que lee «Cost ocult i ajuts».
Todos los importes del Excel son ANUALES; precio_mensual_eur = anual / 12 (2 decimales).
Las celdas vacías se quedan vacías (NaN), nunca 0: p. ej. España no recoge desplazamientos.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

BASE_DIR = Path(__file__).resolve().parent
ORIGEN = BASE_DIR / "tarifas_ccaa (1).xlsx"
DESTINO = BASE_DIR / "tarifas_ccaa_limpio.csv"
SEPARADOR, DECIMAL = ";", ","  # formato regional español (Power BI / Excel en es-ES)

COLUMNAS = {  # encabezado original (ya sin espacios) -> snake_case
    "comunidad_autónoma": "comunidad_autonoma", "gravedad": "gravedad", "Categoria": "categoria",
    "precio_medio_eur": "precio_anual_eur", "dias_espera_junio2026": "dias_espera_junio2026",
    "dias_espera_octubre2026": "dias_espera_octubre2026", "fuente": "fuente_precio",
    "fuente dias espera": "fuente_dias_espera", "TODA LA INFO ES ANUAL*": "notas",
}
DESCARTAR = ["ajuse inflacional precio"]

# nombre del Excel -> (clave que usa la app y la BBDD, nombre limpio para mostrar)
# Las 4 claves que ya existen en la app (Catalunya, Pais Vasco, Madrid, Andalucia) no cambian.
TERRITORIOS = {
    "Andalucia": ("Andalucia", "Andalucía"),
    "Aragon": ("Aragon", "Aragón"),
    "Asturias": ("Asturias", "Asturias"),
    "Baleares": ("Baleares", "Islas Baleares"),
    "Canarias": ("Canarias", "Canarias"),
    "Cantabria": ("Cantabria", "Cantabria"),
    "Castilla y Leon": ("Castilla y Leon", "Castilla y León"),
    "Castilla-La Mancha": ("Castilla-La Mancha", "Castilla-La Mancha"),
    "Catalunya": ("Catalunya", "Catalunya"),
    "Ceuta": ("Ceuta", "Ceuta"),
    "Comunidad de Madrid": ("Madrid", "Comunidad de Madrid"),
    "Comunitat Valenciana": ("Comunitat Valenciana", "Comunitat Valenciana"),
    "Euskadi": ("Pais Vasco", "País Vasco"),
    "Extremadura": ("Extremadura", "Extremadura"),
    "Galicia": ("Galicia", "Galicia"),
    "La Rioja": ("La Rioja", "La Rioja"),
    "Melilla": ("Melilla", "Melilla"),
    "Navarra": ("Navarra", "Navarra"),
    "Región de Murcia": ("Region de Murcia", "Región de Murcia"),
    "España": ("Espana", "España"),
}
# categoría del Excel -> (clave de la app, nombre para mostrar)
CATEGORIAS = {
    "fisioterapia": ("fisioterapia", "Fisioterapia"), "desplazamientos": ("desplazamientos", "Desplazamientos"),
    "adaptaciones": ("adaptaciones", "Adaptaciones"), "cuidados informales": ("cuidados_informales", "Cuidados informales"),
}
GRAVEDADES = ("leve", "moderado", "grave")

FUENTE_CATALUNYA = "Casado et al., 2006"  # sustituye el enlace privado de Drive
FUENTE_MELILLA = "Dato sintético calibrado (ref. Casado et al., 2006; Karampampa et al., 2012)"
FUENTE_DIAS = "Observatorio Estatal de la Dependencia (2026)"


def limpiar(origen: Path) -> pd.DataFrame:
    df = pd.read_excel(origen, sheet_name=0, dtype=object)
    df.columns = [str(c).strip() for c in df.columns]
    faltan = [c for c in COLUMNAS if c not in df.columns]
    if faltan:
        raise ValueError(f"Faltan columnas en el Excel: {faltan}")
    df = df.drop(columns=[c for c in DESCARTAR if c in df.columns])
    df = df.rename(columns=COLUMNAS)[list(COLUMNAS.values())]
    for c in df.columns:  # strip de todo el texto; "" pasa a vacío
        df[c] = df[c].map(lambda v: (v.strip() or None) if isinstance(v, str) else v)
    df = df.dropna(how="all").reset_index(drop=True)  # filas vacías intermedias

    desconocidos = sorted(set(df["comunidad_autonoma"]) - set(TERRITORIOS))
    if desconocidos:
        raise ValueError(f"Comunidades no reconocidas: {desconocidos}")
    df["ccaa_clave"] = df["comunidad_autonoma"].map(lambda x: TERRITORIOS[x][0])
    df["comunidad_autonoma"] = df["comunidad_autonoma"].map(lambda x: TERRITORIOS[x][1])
    df["es_referencia_nacional"] = df["ccaa_clave"].eq("Espana")

    df["gravedad"] = df["gravedad"].str.lower()
    if not set(df["gravedad"]) <= set(GRAVEDADES):
        raise ValueError(f"Gravedades no reconocidas: {sorted(set(df['gravedad']) - set(GRAVEDADES))}")
    cat = df["categoria"].str.lower()
    if not set(cat) <= set(CATEGORIAS):
        raise ValueError(f"Categorías no reconocidas: {sorted(set(cat) - set(CATEGORIAS))}")
    df["categoria_clave"] = cat.map(lambda x: CATEGORIAS[x][0])
    df["categoria"] = cat.map(lambda x: CATEGORIAS[x][1])  # «Fisioterapia» con mayúscula inicial

    df["precio_anual_eur"] = pd.to_numeric(df["precio_anual_eur"], errors="raise").astype(float)  # vacío -> NaN
    df["precio_mensual_eur"] = (df["precio_anual_eur"] / 12).round(2)
    for c in ("dias_espera_junio2026", "dias_espera_octubre2026"):
        df[c] = pd.to_numeric(df[c], errors="raise").astype("Int64")

    # Fuentes: enlace privado de Catalunya, texto truncado de Melilla y días de espera sin fuente
    cat_ = df["ccaa_clave"].eq("Catalunya")
    df.loc[cat_ & df["fuente_precio"].fillna("").str.contains("drive.google", case=False), "fuente_precio"] = FUENTE_CATALUNYA
    truncada = df["fuente_precio"].fillna("").str.startswith("Dato sintetico calibrado (ref. Casado et al.,") & \
        ~df["fuente_precio"].fillna("").str.endswith(")")
    df.loc[truncada, "fuente_precio"] = FUENTE_MELILLA
    for c in ("fuente_precio", "notas"):  # tildes: «sintetico/a» -> «sintético/a»
        df[c] = df[c].map(lambda v: v.replace("sintetico", "sintético").replace("sintetica", "sintética")
                          if isinstance(v, str) else v)
    sin_fuente = df["ccaa_clave"].isin(["Catalunya", "Navarra", "Region de Murcia"]) & df["fuente_dias_espera"].isna()
    df.loc[sin_fuente, "fuente_dias_espera"] = FUENTE_DIAS

    orden = ["ccaa_clave", "comunidad_autonoma", "es_referencia_nacional", "gravedad", "categoria_clave", "categoria",
             "precio_anual_eur", "precio_mensual_eur", "dias_espera_junio2026", "dias_espera_octubre2026",
             "fuente_precio", "fuente_dias_espera", "notas"]
    return df[orden]


def comprobar(df: pd.DataFrame) -> list[str]:
    """Comprobaciones de coherencia: 19 territorios + España, 3 gravedades × 4 categorías, sin ceros inventados."""
    avisos = []
    if df["ccaa_clave"].nunique() != 20 or df["es_referencia_nacional"].sum() != 12:
        avisos.append(f"Se esperaban 19 territorios + España: hay {df['ccaa_clave'].nunique()}")
    if len(df) != 240 or df.groupby(["ccaa_clave", "gravedad", "categoria_clave"]).size().max() != 1:
        avisos.append(f"Se esperaban 240 filas únicas (20 × 3 × 4): hay {len(df)}")
    if (df["precio_anual_eur"] == 0).any():
        avisos.append("Hay precios a 0: revisa si deberían estar vacíos")
    vacios = df[df["precio_anual_eur"].isna()]
    if not vacios.empty and not (vacios["es_referencia_nacional"] & vacios["categoria_clave"].eq("desplazamientos")).all():
        avisos.append("Hay precios vacíos fuera de «Desplazamientos» de España")
    return avisos


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("origen", nargs="?", default=str(ORIGEN))
    ap.add_argument("--salida", default=str(DESTINO))
    a = ap.parse_args()
    df = limpiar(Path(a.origen))
    # UTF-8 con BOM, «;» y coma decimal: Power BI y Excel en español lo importan con tipos numéricos correctos
    df.to_csv(a.salida, index=False, encoding="utf-8-sig", sep=SEPARADOR, decimal=DECIMAL, lineterminator="\n")
    print(f"{len(df)} filas · {df['ccaa_clave'].nunique() - 1} territorios + España → {a.salida}")
    avisos = comprobar(df)
    for x in avisos:
        print("  ⚠", x)
    return 1 if avisos else 0


if __name__ == "__main__":
    sys.exit(main())
