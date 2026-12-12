-- schema.sql · Demà, millor  (GENERADO por `python db.py --schema`; no editar a mano)
-- SQL genérico con tipos portables: INTEGER, VARCHAR, FLOAT(53) (doble precisión; DOUBLE en MySQL), DATE, TIMESTAMP.
-- Las claves 'id' son autoincrementales: db.py emite la sintaxis de cada motor
-- (SQLite: INTEGER PRIMARY KEY · MySQL: AUTO_INCREMENT · PostgreSQL: SERIAL/IDENTITY · SQL Server: IDENTITY).
-- Booleanos = INTEGER 0/1. Dominios cerrados validados en Python (db.py).

CREATE TABLE clima_diario (
	id INTEGER NOT NULL, 
	ciudad VARCHAR(50) NOT NULL, 
	fecha DATE NOT NULL, 
	temp_max FLOAT(53), 
	temp_min FLOAT(53), 
	temp_media FLOAT(53), 
	amplitud_termica_dia FLOAT(53), 
	sensacion_termica_max FLOAT(53), 
	humedad_media FLOAT(53), 
	presion_media FLOAT(53), 
	horas_luz FLOAT(53), 
	cambio_temp_24h FLOAT(53), 
	variabilidad_temp_7d FLOAT(53), 
	noche_tropical INTEGER, 
	fuente VARCHAR(20), 
	PRIMARY KEY (id), 
	CONSTRAINT uq_clima_ciudad_fecha UNIQUE (ciudad, fecha)
);

CREATE TABLE escalas_funcionales (
	id INTEGER NOT NULL, 
	id_paciente INTEGER NOT NULL, 
	fecha DATE NOT NULL, 
	escala VARCHAR(12) NOT NULL, 
	puntuacion FLOAT(53) NOT NULL, 
	detalle VARCHAR(255), 
	administrada_por VARCHAR(12), 
	PRIMARY KEY (id)
);

CREATE TABLE gastos_ayudas (
	id INTEGER NOT NULL, 
	id_paciente INTEGER NOT NULL, 
	fecha DATE NOT NULL, 
	categoria VARCHAR(20) NOT NULL, 
	concepto VARCHAR(120), 
	importe FLOAT(53) NOT NULL, 
	ayuda_recibida FLOAT(53) NOT NULL, 
	horas_cuidado_familiar FLOAT(53), 
	dias_baja_laboral INTEGER, 
	PRIMARY KEY (id)
);

CREATE TABLE pacientes (
	id_paciente INTEGER NOT NULL, 
	alias VARCHAR(50) NOT NULL, 
	patologia VARCHAR(10) NOT NULL, 
	sexo VARCHAR(1), 
	ano_nacimiento INTEGER, 
	ciudad VARCHAR(50) NOT NULL, 
	ccaa VARCHAR(40) NOT NULL, 
	anos_desde_diagnostico INTEGER, 
	edss_aprox FLOAT(53), 
	situacion_laboral VARCHAR(20), 
	idioma VARCHAR(2), 
	consiente_medico INTEGER NOT NULL, 
	consiente_investigacion INTEGER NOT NULL, 
	fecha_consentimiento DATE, 
	fecha_alta DATE, 
	PRIMARY KEY (id_paciente)
);

CREATE TABLE predicciones (
	id INTEGER NOT NULL, 
	id_paciente INTEGER NOT NULL, 
	fecha_objetivo DATE NOT NULL, 
	fecha_calculo TIMESTAMP, 
	riesgo_pct FLOAT(53), 
	nivel_riesgo VARCHAR(10), 
	factor_1 VARCHAR(40), 
	factor_1_peso FLOAT(53), 
	factor_2 VARCHAR(40), 
	factor_2_peso FLOAT(53), 
	flag_no_explicado INTEGER, 
	modelo_version VARCHAR(20), 
	PRIMARY KEY (id)
);

CREATE TABLE registros_diarios (
	id INTEGER NOT NULL, 
	id_paciente INTEGER NOT NULL, 
	fecha DATE NOT NULL, 
	sintomas INTEGER, 
	fatiga INTEGER, 
	horas_sueno FLOAT(53), 
	estres INTEGER, 
	actividad_fisica INTEGER, 
	sintoma_duracion VARCHAR(4), 
	duracion_sintoma_h FLOAT(53), 
	canal VARCHAR(10), 
	segundos_registro FLOAT(53), 
	creado_en TIMESTAMP, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_registro_paciente_fecha UNIQUE (id_paciente, fecha)
);

CREATE TABLE solicitudes_ayuda (
	id INTEGER NOT NULL, 
	id_paciente INTEGER NOT NULL, 
	tipo VARCHAR(20) NOT NULL, 
	motivo VARCHAR(15), 
	fecha_solicitud DATE NOT NULL, 
	fecha_resolucion DATE, 
	resultado VARCHAR(60), 
	grado VARCHAR(20), 
	importe_mensual FLOAT(53), 
	dias_espera INTEGER, 
	PRIMARY KEY (id)
);

CREATE TABLE tarifas_ccaa (
	id INTEGER NOT NULL, 
	ccaa VARCHAR(40) NOT NULL, 
	categoria VARCHAR(20) NOT NULL, 
	concepto VARCHAR(120), 
	precio_referencia FLOAT(53) NOT NULL, 
	unidad VARCHAR(10), 
	ano INTEGER, 
	fuente VARCHAR(200), 
	ilustrativo INTEGER, 
	PRIMARY KEY (id)
);

CREATE INDEX ix_pred_paciente_objetivo ON predicciones (id_paciente, fecha_objetivo);
CREATE INDEX ix_escalas_paciente_fecha ON escalas_funcionales (id_paciente, fecha);
CREATE INDEX ix_solicitudes_paciente ON solicitudes_ayuda (id_paciente, fecha_solicitud);
CREATE INDEX ix_gastos_paciente_fecha ON gastos_ayudas (id_paciente, fecha);

DROP VIEW IF EXISTS vw_clinica_clima;
CREATE VIEW vw_clinica_clima AS
SELECT r.id_paciente, p.patologia, p.ccaa, p.ciudad, r.fecha,
       r.sintomas, r.fatiga, r.horas_sueno, r.estres, r.actividad_fisica, r.sintoma_duracion,
       c.temp_max, c.temp_min, c.temp_media, c.amplitud_termica_dia, c.sensacion_termica_max,
       c.humedad_media, c.presion_media, c.horas_luz, c.cambio_temp_24h, c.variabilidad_temp_7d,
       c.noche_tropical,
       pr.riesgo_pct, pr.nivel_riesgo, pr.factor_1, pr.factor_2, pr.flag_no_explicado
FROM registros_diarios r
JOIN pacientes p ON p.id_paciente = r.id_paciente
LEFT JOIN clima_diario c ON c.ciudad = p.ciudad AND c.fecha = r.fecha
LEFT JOIN predicciones pr ON pr.id = (
    SELECT MAX(p2.id) FROM predicciones p2
    WHERE p2.id_paciente = r.id_paciente AND p2.fecha_objetivo = r.fecha)
WHERE p.consiente_medico = 1;

DROP VIEW IF EXISTS vw_coste_oculto;
CREATE VIEW vw_coste_oculto AS
SELECT g.id, g.id_paciente, p.patologia, p.ccaa, g.fecha, g.categoria, g.concepto,
       g.importe, g.ayuda_recibida, g.importe - g.ayuda_recibida AS coste_neto,
       g.horas_cuidado_familiar, g.dias_baja_laboral,
       CASE WHEN EXISTS (
           SELECT 1 FROM solicitudes_ayuda s
           WHERE s.id_paciente = g.id_paciente
             AND g.fecha >= s.fecha_solicitud
             AND (s.fecha_resolucion IS NULL OR g.fecha < s.fecha_resolucion)
       ) THEN 1 ELSE 0 END AS en_espera_ayuda
FROM gastos_ayudas g
JOIN pacientes p ON p.id_paciente = g.id_paciente;
