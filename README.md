# Demà, millor
**Acompañamiento diario inteligente, accesible y explicable para personas con Esclerosis Múltiple (EM) y ELA.**  
¿Qué hace nuestra web?

**Demà, millor** conecta en menos de 30 segundos al día la realidad cotidiana del paciente con su equipo médico y el impacto socioeconómico de la enfermedad:

* **Check-in accesible y por voz (< 30 s):** Interfaz bilingüe (Español / Catalán) de alto contraste y botones amplios para registrar descanso, energía y síntomas sin esfuerzo visual ni motor, evitando jerga médica.
* **Soberanía del dato:** Tres interruptores independientes para que el paciente decida si guarda sus datos solo en local, si los comparte con Neurología o si los dona de forma anónima a investigación.
* **Predicción explicable para «mañana» (*demà*):** Cruza el historial reciente con la previsión meteorológica real (Open-Meteo) para anticipar riesgo de fatiga o pseudobrote térmico (*fenómeno de Uhthoff*), explicando el porqué y dando **3 micro-consejos prácticos**.
* **Triaje de seguridad clínica:** Diferencia automáticamente un pseudobrote pasajero (< 24 h) de una alerta de posible brote agudo (> 24 h o síntoma nuevo), derivando a Enfermería o Neurología cuando corresponde.
* **Modo Consulta (EDSS y Barthel):** Traduce los registros diarios a escalas clínicas estándar para optimizar los 15 minutos de visita médica.
* **Visibilización del Coste Oculto:** Cuantifica el gasto de bolsillo familiar y compara los tiempos de espera de dependencia por comunidad autónoma (*Power BI* + `tarifas_ccaa`).

## Stack Tecnológico
* **Frontend:** Streamlit (bilingüe ES/CAT, accesible, entrada por voz)
* **Backend e IA:** Python, Scikit-learn (modelo predictivo explicable), Open-Meteo API
* **Base de Datos y Analítica:** MySQL, Power BI
