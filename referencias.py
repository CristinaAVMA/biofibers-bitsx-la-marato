"""Cifras oficiales del reto, cada una con su fuente (docs/PropostaBitsEM.pdf y transcripción de la mentora).

Única fuente de verdad: la app importa de aquí y nunca escribe cifras a mano.
"""

CIFRAS = {
    "em_catalunya": {"valor": 11736, "fuente": "Departament de Salut, dades 2024 (3Cat; FEM, DetectEM 2026)"},
    "em_mujeres": {"valor": 7890, "fuente": "Departament de Salut, 2024"},
    "em_hombres": {"valor": 3846, "fuente": "Departament de Salut, 2024"},
    "em_nuevos_2024": {"valor": 417, "fuente": "Departament de Salut, 2024"},
    "em_espana": {"valor": 58510, "fuente": "Ministerio de Sanidad, 2025"},
    "ela_catalunya": {"valor": 800, "fuente": "Generalitat / ACN, marzo 2026"},
    "ela_nuevos_ano": {"valor": 140, "fuente": "Generalitat / ACN, marzo 2026"},
    "ela_grado3": {"valor": 200, "fuente": "Generalitat / ACN, marzo 2026"},
    "uhthoff_pct": {"valor": "60–80 %", "fuente": "StatPearls; Davis et al. (PubMed 30459034)"},
    "coste_em_leve": {"valor": 10486, "fuente": "Ministerio de Sanidad 2025 (Documento de Consenso EM 2024), EDSS < 3"},
    "coste_em_grave": {"valor": 27217, "fuente": "Ministerio de Sanidad 2025 (Documento de Consenso EM 2024), EDSS > 6"},
    "coste_em_espana_meur": {"valor": 1400, "fuente": "Ministerio de Sanidad 2025"},
    "cuidadores_familiares_pct": {"valor": 44, "fuente": "Ministerio de Sanidad 2025"},
    "familia_min": {"valor": 7000, "fuente": "Sociedad Española de Neurología, dic. 2025"},
    "familia_max": {"valor": 18000, "fuente": "Sociedad Española de Neurología, dic. 2025"},
    "ela_cuidados_mes": {"valor": "14.000–15.000 €", "fuente": "Govern de Catalunya, Decret llei 1/2026"},
    "ela_ley_estatal_mes": {"valor": 9859, "fuente": "Govern de Catalunya, Decret llei 1/2026"},
    "ela_extra_cat_mes": {"valor": 4929.5, "fuente": "Govern de Catalunya, Decret llei 1/2026 (desde marzo 2026)"},
    "muertes_espera": {"valor": 6976, "fuente": "Observatorio Estatal de la Dependencia, oct. 2026 (ene–sep 2026)"},
    "lista_espera": {"valor": 80827, "fuente": "Asociación de Directoras y Gerentes de Servicios Sociales, jun. 2026"},
    "dias_espera_media": {"valor": 261, "fuente": "Observatorio Estatal de la Dependencia, oct. 2026"},
    "dias_ley": {"valor": 180, "fuente": "Plazo legal de resolución de la dependencia"},
    "dias_pla_cura": {"valor": 60, "fuente": "Govern de Catalunya, Pla Cura 2026"},
    "meses_revision": {"valor": 6, "fuente": "Mentora del reto (Hospital del Mar): espera mínima para pedir revisión de grado"},
}


def v(clave):
    return CIFRAS[clave]["valor"]


def fuente(clave):
    return CIFRAS[clave]["fuente"]


# Umbrales PROVISIONALES de cambio relevante en escalas (validar con la mentora)
UMBRAL_ESCALA = {"barthel": 10, "eq5d5l": 10, "alsfrs_r": 3}
# Sentido: en las tres escalas una puntuación más alta = mejor funcionamiento
