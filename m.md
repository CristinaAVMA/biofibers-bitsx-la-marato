# Demà, millor

**Acompañamiento inteligente, accesible y explicable para personas con Esclerosis Múltiple (EM) y ELA.**  
*Proyecto nacido del reto del Hospital del Mar.*

## 1. Inspiración y el problema

En Cataluña conviven actualmente **11.736 personas con Esclerosis Múltiple (EM)** y **800 personas con ELA**, mientras que **80.827 personas** permanecen en lista de espera para el reconocimiento o la gestión de ayudas de dependencia. En su día a día, los pacientes y sus familias se enfrentan a tres barreras invisibles que ninguna herramienta actual resuelve de forma conjunta:

1. **Incertidumbre diaria y pseudobrotes:** Factores ambientales como el aumento de temperatura (*fenómeno de Uhthoff*), una mala noche de descanso o el estrés desencadenan empeoramientos temporales (menores de 24 horas, reversibles y sin daño inflamatorio nuevo). Esta imprevisibilidad impide planificar la jornada y genera una gran angustia al confundirse con un brote inflamatorio real (mayor de 24 horas).
2. **Herramientas digitales poco accesibles:** Las aplicaciones convencionales de seguimiento exigen rellenar formularios largos con letra pequeña, ignorando la fatiga visual (neuritis óptica) o motora (temblores, espasticidad) habitual en EM y ELA.
3. **El coste oculto y la brecha burocrática:** El coste anual de la EM oscila entre **10.486 €** (fase leve) y **27.217 €** (fase grave), de los cuales entre **7.000 € y 18.000 €/año** salen directamente del bolsillo del paciente y su familia (fisioterapia privada, desplazamientos, adaptaciones del hogar y cuidados informales, asumidos en un **44 %** por familiares). Mientras tanto, la resolución de ayudas tarda una media de **261 días** en Cataluña, superando ampliamente el límite legal de 180 días y muy lejos del objetivo de **60 días del Pla Cura**.

## 2. Qué hace nuestra solución («Demà, millor»)

**Demà, millor** es una plataforma integral nacida del reto del Hospital del Mar que acompaña al paciente en menos de 30 segundos al día y conecta su realidad cotidiana con el equipo sanitario y el impacto socioeconómico:

* **Check-in accesible y multimodal por voz (< 30 segundos):** Interfaz bilingüe (Español / Catalán) de alto contraste, botones táctiles amplios y entrada por voz para registrar descanso, nivel de energía y cambios de síntomas sin esfuerzo físico ni cognitivo, evitando cualquier jerga médica incomprensible.
* **Soberanía y consentimiento granular del dato:** Desde el primer uso, el paciente decide con tres interruptores independientes si guarda sus datos solo en su dispositivo, si los comparte con su equipo de Neurología o si los dona de forma anónima para investigación en EM y ELA.
* **Predicción explicable para «mañana» (*demà*):** Cruza el historial reciente del paciente con la previsión meteorológica real para anticipar el riesgo de fatiga o pseudobrote al día siguiente, explicando en lenguaje cercano el porqué y ofreciendo **3 micro-consejos prácticos** para dosificar su energía.
* **Triaje de seguridad clínica:** Diferencia automáticamente un pseudobrote pasajero (< 24 h) de una alerta de posible brote agudo (> 24 h o síntoma nuevo persistente), derivando a Enfermería o Neurología cuando corresponde.
* **Modo Consulta y Visibilización del Coste Oculto:** Traduce los registros cotidianos a escalas clínicas estándar (**EDSS** e **Índice de Barthel**) para optimizar los 15 minutos de visita médica, y cuantifica tanto el gasto de bolsillo como los retrasos administrativos frente a los plazos legales.

## 3. Cómo lo hemos construido (Arquitectura Técnica)

El sistema funciona de extremo a extremo conectando ingesta de datos reales, modelado explicable, interfaz accesible y analítica clínica y económica:

* **Base de datos relacional (MySQL):** Esquema estructurado en entorno local para almacenar perfiles de pacientes, registros diarios, alertas de triaje clínico y la tabla paramétrica de costes y tiempos de espera por comunidad autónoma (`tarifas_ccaa`: fisioterapia en €/sesión, desplazamientos en €/trayecto, adaptaciones en €/adaptación y cuidados informales en €/hora).
* **Ingesta meteorológica y datos híbridos (Python + Open-Meteo API):** Descarga automatizada de variables climáticas reales (temperatura y humedad por localización) combinadas con cohortes sintéticas calibradas según la literatura médica y los parámetros epidemiológicos del Hospital del Mar.
* **Modelo Predictivo Explicable (Scikit-learn):** Algoritmo interpretativo adaptado por perfil de paciente —validado con tres casos de prueba clínicos: perfil termosensible en Barcelona, perfil sensible al estrés y la falta de sueño en otra comunidad autónoma, y caso de derivación médica por síntomas mayores de 24 h— que calcula el riesgo para el día siguiente y desglosa el peso de cada factor.
* **Aplicación Web Accesible (Streamlit):** Interfaz bilingüe (ES/CAT) conectada directamente a MySQL, optimizada para baja visión y movilidad reducida, con soporte de entrada por voz y generación de resumen clínico para consulta.
* **Dashboard Clínico y Socioeconómico (Power BI):** Cuadro de mando interactivo con doble vista: seguimiento longitudinal para el especialista (evolución estimada de EDSS/Barthel y episodios asociados al calor) y panel de Coste Oculto y comparación de tiempos de espera (*Pla Cura*) entre comunidades autónomas (Cataluña, País Vasco, Madrid y Andalucía).

## 4. Desafíos que encontramos

* **Equilibrar simplicidad extrema y rigor médico:** Reducir el registro diario a menos de 30 segundos con lenguaje cotidiano para el paciente, manteniendo por detrás las reglas fisiológicas necesarias para traducir esos datos a escalas clínicas (EDSS y Barthel) y no confundir un pseudobrote térmico con un brote inflamatorio.
* **Calibración de datos híbridos respetando la privacidad:** Construir un entorno de prueba realista sin comprometer datos reales de pacientes, cruzando registros meteorológicos históricos reales de Open-Meteo con perfiles sintéticos calibrados con cifras oficiales de Cataluña.

## 5. De qué estamos orgullosos

* **Enfoque 360° centrado en la persona:** Haber unido en una sola experiencia el alivio diario del paciente (anticipación sin culpa), la utilidad práctica para el neurólogo en consulta y la visibilización objetiva del coste económico y burocrático que soportan las familias con EM y ELA.

## 6. Base Científica y Metodología de Datos Híbridos

La **Esclerosis Múltiple (EM)** es una enfermedad neurológica crónica de carácter inmunomediado y neurodegenerativo que representa la principal causa de discapacidad no traumática en adultos jóvenes. Debido a su evolución altamente heterogénea e impredecible, el seguimiento clínico tradicional basado únicamente en marcadores hospitalarios episódicos (escala EDSS y Resonancia Magnética) resulta insuficiente.

Este proyecto integra variables clínicas, ambientales, climáticas y psicosociales para avanzar hacia modelos predictivos personalizados capaces de anticipar descompensaciones sintomáticas, optimizar el manejo diario y preservar la calidad de vida del paciente.

### Impacto de los factores climáticos y ambientales
* **Sensibilidad térmica (Fenómeno de Uhthoff):** Entre el **60 % y 80 %** de los pacientes experimentan un empeoramiento neurológico transitorio ante el incremento de la temperatura corporal debido al bloqueo de la conducción nerviosa en axones desmielinizados y alteraciones en la termorregulación del sistema nervioso central.
* **Variabilidad térmica y humedad:** Las fluctuaciones bruscas de temperatura y la alta humedad relativa incrementan la demanda asistencial al dificultar la termorregulación.
* **Actividad inflamatoria subclínica:** La exposición al calor nocturno sostenido (noches tropicales > 20 °C) se asocia con un aumento de lesiones activas captantes de gadolinio en RM.
* **Contaminación atmosférica:** La exposición a contaminantes del aire actúa como cofactor proinflamatorio y neurotóxico en la progresión de la enfermedad.

### Factores Psicosociales y Calidad de Vida
* **Estrés percibido:** El estrés agudo y crónico desregula el eje neuroendocrino e inmunitario, correlacionándose directamente con el deterioro del bienestar general.
* **Sueño y fatiga:** Más de la mitad de los pacientes presentan trastornos del sueño (PSQI), generando un ciclo bidireccional donde el calor nocturno y la inflamación deterioran el descanso, agravan la fatiga diurna (FSS) y reducen la tolerancia al estrés.
* **Resiliencia:** Actúa como factor protector que amortigua el impacto de la discapacidad física (EDSS) sobre la calidad de vida percibida.

### Datos, Ontologías y Modelado Predictivo (IA)
* **Integración multimodal:** Combinación de registros clínicos retrospectivos y prospectivos (ej. consorcio *BRAINTEASER*), datos meteorológicos y de calidad del aire georreferenciados, métricas de *wearables* (sueño, frecuencia cardíaca, actividad) y cuestionarios reportados por el paciente (PROs).
* **Interoperabilidad semántica:** Uso de ontologías médicas estandarizadas (NCIT, SNOMED CT) para armonizar eventos clínicos y series temporales ambientales.
* **Retos en IA:** Manejo de datos faltantes, adherencia en el uso continuo de dispositivos portátiles y variabilidad entre exposición ambiental exterior e interior.

El objetivo de la aplicación es proporcionar al paciente una interfaz visual intuitiva que cruce su estado diario (sueño, fatiga, estrés) con el pronóstico meteorológico local para ofrecer previsiones de energía y alertas tempranas ante condiciones climáticas de riesgo.

## 7. Impacto Económico y Escalabilidad a ELA

Más allá del impacto clínico, la **Esclerosis Múltiple (EM)** y la **ELA** generan una carga financiera silenciosa que recae directamente sobre las familias. Según los datos calibrados en nuestro modelo (*Casado et al., 2006* para Cataluña y *Karampampa et al., 2012* para España), el coste total anual de la EM oscila entre **10.486 €** (fase leve) y **27.217 €** (fase grave), de los cuales entre **7.000 € y 18.000 €/año** salen directamente del bolsillo familiar (*out-of-pocket*):

* **Cuidados informales (44 % asumido por familiares):** Principal partida económica, alcanzando en Cataluña **1.462,5 €/año** (leve) y hasta **5.456 €/año** (moderada/grave), escalando a **11.794 €/año** en estadios avanzados (EDSS 7–9) a nivel nacional.
* **Fisioterapia y rehabilitación continuada:** De **184,1 €/año** a **1.077,2 €/año** en Cataluña (media estatal de hasta **1.097 €/año**).
* **Adaptaciones del hogar, vehículo y ayudas técnicas:** De **171,8 €/año** a **1.159,2 €/año** en Cataluña (alcanzando **4.382 €/año** en fase grave a nivel nacional).
* **Desplazamientos y transporte adaptado:** De **47,2 €/año** a **196,8 €/año** en Cataluña.

### Comparativa Territorial y Brecha Burocrática

A través de nuestra tabla paramétrica `tarifas_ccaa`, cruzamos los costes directos no médicos con los tiempos reales de espera de la Ley de Dependencia (*IMSERSO / Observatorio Estatal de la Dependencia, 2026*):

* **Cataluña (datos reales estudio):** Gasto directo anual de **1.865,6 €** (leve) a **7.889,2 €** (moderada/grave). Tiempo de espera de **261 días** en octubre de 2026 (+81 días sobre el límite legal de 180 días y cuadruplicando el objetivo de 60 días del *Pla Cura*, con 80.827 personas en lista de espera).
* **País Vasco (Euskadi):** Gasto directo anual de **1.909,7 €** (leve), **10.138,7 €** (moderada) y **13.617,5 €** (grave). Tiempo de espera de **130 días** (-50 días respecto al límite legal; cumple el plazo).
* **Comunidad de Madrid:** Gasto directo anual de **1.970,4 €** (leve), **10.629,0 €** (moderada) y **13.979,3 €** (grave). Tiempo de espera de **327 días** (+147 días, un 82 % por encima del límite legal).
* **Andalucía:** Gasto directo anual de **1.513,8 €** (leve), **7.977,6 €** (moderada) y **10.558,4 €** (grave). Tiempo de espera de **402 días** (+222 días, un 123 % por encima del límite legal).
* **Media España (referencia nacional):** Gasto directo anual sin transporte de **1.701,0 €** (leve), **13.071,0 €** (moderada) y **17.251,0 €** (grave), con una demora media de **277–293 días** (+97 a +113 días sobre el límite legal).

### Claves del Impacto y Escalabilidad

* **Doble penalización por código postal:** Mientras en País Vasco la resolución tarda 130 días, en comunidades como Cataluña, Madrid o Andalucía las familias deben adelantar casi un año entero de gastos privados antes de percibir ninguna prestación pública.
* **Efecto bola de nieve:** Al progresar de fase leve a grave, el gasto directo anual se multiplica por **más de 4 veces en Cataluña** y por **más de 7 veces en la media española**, impulsado por los cuidados informales y las adaptaciones del hogar.
* **Escalabilidad a ELA e integración en Power BI:** Al conectar `tarifas_ccaa` con **MySQL** y **Power BI**, la plataforma permite orientar al paciente sobre los recursos disponibles en su comunidad y ofrece a gestores sanitarios y asociaciones una herramienta objetiva para medir el retorno económico de prevenir descompensaciones, reducir visitas a urgencias y agilizar las valoraciones en **EM y ELA**.

## 8. Próximos pasos

* **Interoperabilidad hospitalaria:** Integración con la Historia Clínica Electrónica (HCE) del Hospital del Mar mediante estándares **HL7 FHIR** para que el resumen de 30 días llegue directamente al historial del neurólogo.
* **Validación clínica piloto:** Estudio observacional con una cohorte real de pacientes de la Unidad de Esclerosis Múltiple y ELA para reentrenar y validar la precisión del modelo predictivo en entorno real.
* **Expansión modular para ELA:** Incorporación de indicadores específicos de fatiga respiratoria, deglución y comunicación aumentativa dentro del mismo flujo accesible de 30 segundos.
