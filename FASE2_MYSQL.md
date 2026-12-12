# Fase 2 · Pasar a MySQL con datos reales (PowerShell)

Todo se ejecuta en `C:\Users\Usuario\dema_millor`. Si usas un entorno virtual, actívalo antes del paso 1.

## 1. Dependencias

```powershell
cd C:\Users\Usuario\dema_millor
$env:DISABLE_SQLALCHEMY_CEXT_RUNTIME = "1"
python -m pip install -r requirements.txt
```

Si `cryptography` no se instala o el PC la bloquea, no pasa nada: el paso 2 lo detecta y usa TLS
(`?ssl_check_hostname=false`), que no la necesita.

## 2. Crear `.env` con tus credenciales (la contraseña no se ve al escribirla)

```powershell
python configurar_mysql.py
```

Te pide host (`localhost`), puerto (`3306`), usuario (`root`), contraseña y base de datos (`dema_millor`).
Codifica los caracteres especiales, escribe `DATABASE_URL` y `DATABASE_URL_MYSQL` en `.env`, crea la base de
datos `dema_millor` (utf8mb4) si no existe y prueba la conexión. `.env` y `*.db` ya están en `.gitignore`.

## 3. Cargar los datos (idempotente) y verificar

```powershell
python cargar_datos.py
```

Crea las 8 tablas y las 2 vistas, descarga el clima real de Open-Meteo (archivo 2025-01-01 → hace 7 días +
previsión de los últimos 7 días y mañana, con el solapamiento deduplicado), carga los datos sintéticos y las
tarifas, y termina con la verificación. Debe acabar en **`RESULTADO: OK, listo para Power BI`**.
Puedes repetirlo cuando quieras: no duplica filas (la segunda vez verás `0 registros nuevos`).

Solo la verificación: `python cargar_datos.py --verificar`. Empezar de cero: `python cargar_datos.py --reset`.
Tarifas oficiales: guarda `tarifas_ccaa.xlsx` en la carpeta y vuelve a ejecutar `python cargar_datos.py`.

### Las mismas consultas en MySQL Workbench (opcional)

```sql
USE dema_millor;
SELECT 'pacientes' t, COUNT(*) n FROM pacientes UNION ALL SELECT 'clima_diario', COUNT(*) FROM clima_diario
UNION ALL SELECT 'registros_diarios', COUNT(*) FROM registros_diarios UNION ALL SELECT 'predicciones', COUNT(*) FROM predicciones
UNION ALL SELECT 'escalas_funcionales', COUNT(*) FROM escalas_funcionales UNION ALL SELECT 'solicitudes_ayuda', COUNT(*) FROM solicitudes_ayuda
UNION ALL SELECT 'gastos_ayudas', COUNT(*) FROM gastos_ayudas UNION ALL SELECT 'tarifas_ccaa', COUNT(*) FROM tarifas_ccaa;
SELECT ciudad, MIN(fecha), MAX(fecha), COUNT(*), SUM(temp_media IS NULL OR humedad_media IS NULL OR presion_media IS NULL) nulos
FROM clima_diario GROUP BY ciudad;
SELECT COUNT(*), SUM(temp_media IS NULL) clima_nulo FROM vw_clinica_clima;
SELECT ccaa, ROUND(SUM(coste_neto)) coste_neto, SUM(en_espera_ayuda) gastos_en_espera FROM vw_coste_oculto GROUP BY ccaa;
```

## 4. Reiniciar Streamlit

En la ventana donde corre Streamlit pulsa `Ctrl+C` y luego:

```powershell
$env:DISABLE_SQLALCHEMY_CEXT_RUNTIME = "1"
python -m streamlit run app.py
```

Recarga la pestaña del navegador. En la barra lateral debe poner **`mysql · regla_v0`** y en
**Integración / Conector BBDD**: *Motor conectado = mysql*, *Driver = pymysql*. `app.py` no se ha tocado:
lee `DATABASE_URL` de `.env` a través de `db.py`.

Qué deberías ver con los datos de demo: Iñaki tiene hoy un registro con síntoma de más de 24 h (aviso de
contactar con neurología) y su revisión de grado bloqueada 6 meses; Rocío lleva 275 días esperando la
dependencia; Laia tuvo una espera de 261 días para la discapacidad y ya puede pedir revisión.
