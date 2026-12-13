# Demà, millor
**Acompañamiento diario inteligente, accesible y explicable para personas con Esclerosis Múltiple (EM) y ELA.**  
¿Qué hace nuestra web?

**Demà, millor** conecta en menos de 30 segundos al día la realidad cotidiana del paciente con su equipo médico y el impacto socioeconómico de la enfermedad:

* **Check-in accesible y por voz (< 30 s):** Interfaz bilingüe (Español / Catalán) de alto contraste y botones amplios para registrar descanso, energía y síntomas sin esfuerzo visual ni motor, evitando jerga médica.
* **Soberanía del dato:** Tres interruptores independientes para que el paciente decida si guarda sus datos solo en local, si los comparte con Neurología o si los dona de forma anónima a investigación.
* **Predicción explicable para «mañana» (*demà*):** Cruza el historial reciente con la previsión meteorológica real (Open-Meteo) para anticipar riesgo de fatiga o pseudobrote térmico (*fenómeno de Uhthoff*), explicando el porqué y dando **3 micro-consejos prácticos**.
* **Triaje de seguridad clínica:** La app no diagnostica brotes: solo activa una alerta roja para contactar con Neurología cuando un síntoma nuevo o un empeoramiento dura más de 24 h.
* **Modo Consulta (Barthel, EQ-5D-5L y ALSFRS-R):** Reúne los registros diarios y escalas clínicas estándar para optimizar los 15 minutos de visita médica.
* **Visibilización del Coste Oculto:** Cuantifica el gasto de bolsillo familiar y compara los tiempos de espera de dependencia por comunidad autónoma (*Power BI* + `tarifas_ccaa`).

## Stack Tecnológico
* **Frontend:** Streamlit (bilingüe ES/CAT, accesible, entrada por voz)
* **Backend e IA:** Python, regresión logística implementada con numpy (modelo predictivo explicable), Open-Meteo API
* **Base de Datos y Analítica:** MySQL, Power BI

---

# Guía técnica

> **Aviso.** Todos los datos de pacientes son **sintéticos** (3 perfiles de demostración: Laia, Iñaki y Rocío). El clima sí es real (Open-Meteo). La app **no diagnostica** y el modelo **no tiene validación clínica**: es un prototipo.

## De dónde hemos sacado los datos

- **Costes de Catalunya:** Casado et al., 2006.
- **Referencia de España:** Karampampa et al., 2012.
- **Resto de CCAA, Ceuta y Melilla:** datos sintéticos calibrados por índice regional.
- **Días de espera de la Dependencia:** Observatorio Estatal de la Dependencia (2026).
- **Pacientes:** datos sintéticos de demostración.

## Modelo de riesgo (%)

Regresión logística entrenada con el histórico del paciente (fatiga, estrés y sueño) y el clima del día siguiente. Siempre está subordinada a una regla clínica fija: un síntoma nuevo o un empeoramiento de más de 24 h activa directamente la alerta roja para contactar con Neurología.

## Requisitos

- Windows con Python 3.11 o superior (en este PC se llama con `py`).
- MySQL 8 (opcional: sin MySQL funciona con SQLite).
- Edge o Chrome para abrir la app (la voz y el dictado usan el navegador).
- Internet la primera vez, para descargar el clima.

## Instalación (PowerShell)

```powershell
cd C:\Users\Usuario\dema_millor
$env:DISABLE_SQLALCHEMY_CEXT_RUNTIME = "1"
py -m pip install -r requirements.txt
```

`$env:DISABLE_SQLALCHEMY_CEXT_RUNTIME = "1"` hace falta en cada ventana nueva de PowerShell: el control de aplicaciones de Windows bloquea las partes compiladas de algunos paquetes. Si `scikit-learn` o `cryptography` no se instalan o quedan bloqueados, no pasa nada: el modelo (`modelo.py`) está escrito solo con numpy y MySQL funciona sin `cryptography` (ver abajo).

## Arranque

### Opción A: MySQL (la de la DemoFair)

```powershell
py configurar_mysql.py                  # pide host, puerto, usuario y contraseña (oculta) y escribe .env
py cargar_datos.py                     # crea tablas y vistas + clima real + datos sintéticos + tarifas
py -m streamlit run app.py
```

- `configurar_mysql.py` crea la base de datos `dema_millor` si no existe y, si `cryptography` no se puede cargar, añade `?ssl_check_hostname=false` a la URL.
- `cargar_datos.py` crea el esquema él solo y debe acabar en **`RESULTADO: OK, listo para Power BI`**. Se puede repetir: no duplica filas.
- `py db.py --init` **no** hace falta aquí: crea un seed corto de 21 días que luego se mezclaría con los datos de `cargar_datos.py`. Si ya lo ejecutaste sobre esta base, empieza de cero con `py cargar_datos.py --reset`.

### Opción B: SQLite (sin MySQL)

Sin `.env`, la app usa `sqlite:///dema_millor_demo.db`. Para tener los mismos datos que en MySQL, aunque `.env` apunte a MySQL:

```powershell
$env:DATABASE_URL = "sqlite:///dema_millor_demo.db"
py cargar_datos.py
py -m streamlit run app.py
```

(`py db.py --init` también arranca SQLite, pero solo con un seed corto de 21 días: sirve para probar, no para la demo.)

Con la app abierta, también se puede cambiar de motor en **Integración / Conector BBDD → SQLite demo (local)** sin reiniciar.

## Importante el día de la demo

Las fechas de los datos sintéticos son **relativas a hoy**. Ejecuta `py cargar_datos.py` **esa misma mañana** (en MySQL y, si la vas a usar, en SQLite) para que Iñaki tenga el registro de hoy y haya previsión del tiempo para mañana. Necesita internet (Open-Meteo).

## Comprobaciones

```powershell
py cargar_datos.py --verificar   # conteos, clima sin huecos y calidad de las 2 vistas
py modelo.py                     # métricas de validación temporal por perfil
py probar_app.py --sqlite        # recorre todas las pantallas en ES y CA
```

En la barra lateral, dentro de ⚙️, se ve el motor y la versión del modelo (por ejemplo `mysql · logreg_np_v1`; `regla_v0` si un perfil no tiene datos suficientes).

## Power BI

El informe es [`powerbi/dema millor power bi.pbix`](powerbi/dema%20millor%20power%20bi.pbix). Se conecta a la base MySQL `dema_millor` y usa las vistas `vw_clinica_clima` (registros + clima del día + predicción; solo pacientes que consienten compartir con su equipo clínico) y `vw_coste_oculto` (gastos, ayuda, coste neto y si el gasto cayó mientras se esperaba una ayuda).

## Estructura

| Archivo | Para qué |
|---|---|
| `app.py` | La app Streamlit (no toca la base de datos directamente) |
| `db.py` | Único acceso a datos: esquema, vistas, lectura y escritura (SQLAlchemy + `DATABASE_URL`) |
| `cargar_datos.py` | Clima de Open-Meteo, datos sintéticos y tarifas |
| `limpiar_tarifas.py` | Limpia `tarifas_ccaa (1).xlsx` y genera `tarifas_ccaa_limpio.csv` (UTF-8 con BOM, separador `;` y decimal `,`, listo para Power BI) |
| `tarifas_ccaa_limpio.csv` | Tarifas y días de espera por CCAA (240 filas, 19 CCAA + España como referencia) que usa la página Cost ocult |
| `modelo.py` | Riesgo T+1 por persona: regresión logística en numpy con explicación local |
| `riesgo.py` | Regla explicable de respaldo (`regla_v0`) |
| `i18n.py` | Textos en castellano y catalán |
| `voz.py`, `componentes/dictado/` | Lectura en voz alta y dictado del navegador |
| `referencias.py` | Cifras oficiales con su fuente |

`.env` guarda las credenciales y **nunca se sube** al repositorio (está en `.gitignore`); la plantilla es `.env.example`.
