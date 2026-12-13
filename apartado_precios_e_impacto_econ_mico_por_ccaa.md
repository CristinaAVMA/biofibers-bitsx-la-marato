## 7. Precios, Costes e Impacto Económico por Comunidades Autónomas (CCAA)

### El Coste Oculto de vivir con EM y ELA en España

Más allá del impacto clínico diario, la Esclerosis Múltiple (EM) y la Esclerosis Lateral Amiotrófica (ELA) conllevan una carga financiera silenciosa que recae directamente sobre las familias. Según los datos clínicos y socioeconómicos integrados en nuestro modelo (calibrados a partir de *Casado et al., 2006* para Cataluña y *Karampampa et al., 2012* para el conjunto de España), el coste total anual asociado a la EM oscila entre **10.486 € en fases leves** y **27.217 € en fases graves**.

De esta cifra global, entre **7.000 € y 18.000 € anuales salen directamente del bolsillo familiar** (gasto *out-of-pocket*) para cubrir partidas esenciales que el sistema público no cubre de forma continuada o suficiente:
* **Cuidados informales (44 % asumido directamente por familiares):** Representa la partida de mayor peso económico y personal, alcanzando en Cataluña **1.462,5 €/año** en fase leve y escalando hasta **5.456 €/año** en fases moderada y grave (y hasta **11.794 €/año** en el estudio nacional de *Karampampa et al.* para estadios avanzados EDSS 7–9).
* **Fisioterapia y rehabilitación continuada:** Pasa de **184,1 €/año** en fase leve a **1.077,2 €/año** en fases moderada y grave en Cataluña (con una media estatal de **375 €** en fase leve y **1.075 €–1.097 €** en fases moderada y grave).
* **Adaptaciones del hogar, vehículo y ayudas técnicas:** Supone **171,8 €/año** en fase leve y **1.159,2 €/año** en fases moderada y grave en Cataluña, alcanzando una media nacional de **1.804 €/año** en fase moderada y **4.382 €/año** en fase grave.
* **Desplazamientos y transporte adaptado:** Ascendiendo de **47,2 €/año** (leve) a **196,8 €/año** (moderada/grave) en Cataluña.

---

### Comparativa Territorial: Gasto Anual y Brecha Burocrática (CCAA vs. Media España)

Para reflejar la desigualdad territorial en España, hemos construido la tabla paramétrica `tarifas_ccaa`, cruzando los costes directos no médicos por nivel de gravedad (**leve, moderado y grave**) con los tiempos reales de espera para el reconocimiento y resolución de prestaciones de la Ley de Dependencia (*Observatorio Estatal de la Dependencia / IMSERSO, 2026*):

| Comunidad Autónoma | Gasto Directo Anual (Leve) | Gasto Directo Anual (Moderado) | Gasto Directo Anual (Grave) | Espera Dependencia (Jun. 2026) | Espera Dependencia (Oct. 2026) | Diferencia vs. Límite Legal (180 d) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Cataluña** *(datos reales estudio)* | **1.865,6 €** | **7.889,2 €** | **7.889,2 €** | 267 días | **261 días** | **+81 días (+45 %)** |
| **País Vasco (Euskadi)** | 1.909,7 € | 10.138,7 € | 13.617,5 € | 131 días | **130 días** | **-50 días** *(cumple plazo)* |
| **Comunidad de Madrid** | 1.970,4 € | 10.629,0 € | 13.979,3 € | 342 días | **327 días** | **+147 días (+82 %)** |
| **Andalucía** | 1.513,8 € | 7.977,6 € | 10.558,4 € | 435 días | **402 días** | **+222 días (+123 %)** |
| **Media España** *(ref. nacional)* | **1.701,0 €** *(sin transp.)* | **13.071,0 €** *(sin transp.)* | **17.251,0 €** *(sin transp.)* | 314 días | **277–293 días** | **+97 a +113 días** |

*(Nota metodológica: Los importes de Cataluña provienen directamente de la cohorte clínica de referencia en Barcelona —Casado et al., 2006—; los de Media España provienen del estudio nacional TRIBUNE —Karampampa et al., 2012—; y el resto de CCAA incorporan una calibración sintética ajustada por índice regional de precios y servicios sobre las demoras oficiales de 2026).*

---

### Análisis del Impacto Socioeconómico

1. **Doble penalización por código postal:** Mientras que en **País Vasco** una familia recibe la resolución de dependencia en **130 días** (por debajo del límite legal de 180 días), en **Cataluña** la espera alcanza los **261 días** (superando en un **45 %** el plazo legal y cuadruplicando el objetivo de **60 días** del *Pla Cura*, con **80.827 personas** en lista de espera). En **Madrid (327 días)** y **Andalucía (402 días)** —o casos extremos como **Región de Murcia con 529 días**—, las familias deben adelantar más de un año entero de gastos privados antes de percibir ninguna prestación pública.
2. **El efecto bola de nieve con la progresión clínica:** Al pasar de un estadio **leve** a uno **moderado o grave**, el gasto directo anual se multiplica por **más de 4 veces en Cataluña** (de 1.865,6 € a 7.889,2 €) y por **más de 7 veces en la media española** (de 1.701 € a 17.251 €), impulsado por la necesidad intensiva de cuidados informales y adaptaciones en el hogar.
3. **Escalabilidad a ELA y utilidad en Power BI:** Nuestra arquitectura conecta directamente `tarifas_ccaa` con **MySQL** y **Power BI**, permitiendo tanto al paciente visualizar qué ayudas y recursos le corresponden en su comunidad como a los gestores sanitarios y asociaciones cuantificar el retorno económico de prevenir empeoramientos, evitar visitas innecesarias a urgencias y agilizar las valoraciones de dependencia en EM y ELA.