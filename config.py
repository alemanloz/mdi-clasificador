"""
Clasificador MDI — Configuración.
Constantes de temáticas, entes, patrones y prompts para clasificación
de noticias de seguridad de Ecuador.
"""

# ═══════════════════════════════════════════════════════════
# TEMAS DE CLASIFICACIÓN — 13 temáticas DEES
# ═══════════════════════════════════════════════════════════
TEMAS = [
    "homicidios_intencionales",
    "toques_de_queda",
    "estados_de_excepcion",
    "robos",
    "narcotrafico",
    "armas_explosivos",
    "femicidio",
    "operativos",
    "demas_detenciones",
    "personas_desaparecidas",
    "trata_de_personas",
    "trafico_ilicito_migrantes",
    "otros_delitos",
]

# ═══════════════════════════════════════════════════════════
# ENTES GUBERNAMENTALES
# ═══════════════════════════════════════════════════════════
# "Presidente" y "Ministro" son las PERSONAS (nombres propios).
# "Presidencia" y "Ministerio del Interior" son las INSTITUCIONES.
# Cualquiera de estos 4 eleva prioridad_1 a ALTA.
ENTES = {
    "Presidente": ["presidente", "noboa", "daniel noboa"],
    "Presidencia": ["presidencia", "decreto ejecutivo", "gobierno nacional"],
    "Ministro": ["john reimberg", "ministro del interior", "reimberg"],
    "Ministerio del Interior": ["ministerio del interior"],
    "Policía Nacional": [
        "policía nacional", "policía", "policía nacional del ecuador",
        "comandante general",
    ],
    "Ministerio de Defensa Nacional": [
        "ministerio de defensa nacional", "fuerzas armadas", "ejército",
        "comando conjunto",
    ],
    "SNAI": ["snai", "cárceles", "penitenciaría", "rehabilitación social"],
    "ECU 911": ["ecu 911", "ecu911"],
}

# ═══════════════════════════════════════════════════════════
# PATRONES REGEX POR TEMA (fallback sin LLM)
# ═══════════════════════════════════════════════════════════
PATRONES_TEMAS = {
    "homicidios_intencionales": [
        r"homicidio", r"asesinato", r"sicariato",
        r"muerte\s+violent", r"crimen", r"ultimado",
    ],
    "toques_de_queda": [
        r"toque\s+de\s+queda", r"restricci[oó]n\s+de\s+movilidad",
    ],
    "estados_de_excepcion": [
        r"estado\s+de\s+excepci[oó]n", r"decreto\s+de\s+emergencia",
        r"conflicto\s+armado\s+interno",
    ],
    "robos": [r"\brobo", r"asalto", r"atraco", r"extorsi[oó]n", r"hurto"],
    "narcotrafico": [
        r"narcotr[aá]fico", r"droga", r"coca[ií]na",
        r"alcaloide", r"narcomenudeo",
    ],
    "armas_explosivos": [
        r"arma", r"municion", r"explosivo", r"granada",
        r"fusil", r"decomis.*arma",
    ],
    "femicidio": [
        r"femicidio", r"feminicidio", r"violencia\s+de\s+g[eé]nero",
    ],
    "operativos": [
        r"operativo", r"intervenci[oó]n\s+policial",
        r"allanamiento", r"megaoperativo",
    ],
    "demas_detenciones": [
        r"detenid[oa]", r"aprehendid[oa]",
        r"capturad[oa]", r"arrestad[oa]",
    ],
    "personas_desaparecidas": [
        r"desaparecid[oa]", r"persona\s+desaparecida",
    ],
    "trata_de_personas": [
        r"trata\s+de\s+personas", r"explotaci[oó]n\s+sexual",
    ],
    "trafico_ilicito_migrantes": [
        r"tr[aá]fico\s+il[ií]cito\s+de\s+migrantes", r"coyoter",
    ],
    "otros_delitos": [
        r"crimen\s+organizado", r"banda\s+delictiva",
        r"lavado\s+de\s+activos",
    ],
}

PATRON_CIFRAS = (
    r"(\d[\d\.,]*)\s*(por\s*ciento|%|personas?|casos?|muertos?|"
    r"detenidos?|toneladas?|kilos?|armas?)"
)

# Patrón para detectar cifras escritas en LETRAS, seguidas de sustantivo
# relacionado al tema de seguridad (red de seguridad para el LLM).
PATRON_CIFRAS_EN_LETRAS = (
    r"\b(uno|una|un|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|"
    r"once|doce|trece|catorce|quince|dieciseis|diecis[eé]is|diecisiete|"
    r"dieciocho|diecinueve|veinte|veintiuno|veintid[oó]s|veintitr[eé]s|"
    r"treinta|cuarenta|cincuenta|sesenta|setenta|ochenta|noventa|cien|"
    r"ciento|cientos|mil|miles|mill[oó]n|millones|par|pareja|docena|"
    r"docenas|decena|decenas|centenar|centenares|millar|millares|"
    r"medio|media)\s+"
    r"(muertos?|v[ií]ctimas?|heridos?|detenidos?|ca[ií]dos?|asesinad[oa]s?|"
    r"homicidios?|femicidios?|robos?|asaltos?|armas?|municiones?|balas?|"
    r"drogas?|coca[ií]nas?|kilos?|toneladas?|operativos?|allanamientos?|"
    r"desaparecid[oa]s?|casos?|personas?|hombres?|mujer(?:es)?|menores?|"
    r"cuerpos?|cad[aá]veres?|cr[ií]men(?:es)?|incautaciones?|capturas?|"
    r"aprehensiones?|procesad[oa]s?|sentenciad[oa]s?|hurtos?|"
    r"extorsiones?|secuestros?|reclusos?|delincuentes?|criminales?)"
)

# Palabras que indican una cifra escrita en letras.  Lista plana usada
# por la red de seguridad para chequeo rápido.
NUMEROS_EN_LETRAS = [
    "uno", "una", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho",
    "nueve", "diez", "once", "doce", "trece", "catorce", "quince",
    "dieciséis", "dieciseis", "diecisiete", "dieciocho", "diecinueve",
    "veinte", "treinta", "cuarenta", "cincuenta", "sesenta", "setenta",
    "ochenta", "noventa", "cien", "ciento", "mil", "millón", "millon",
    "millones", "docena", "decena", "centenar", "millar",
]

# ═══════════════════════════════════════════════════════════
# PRE-FILTRO DE LECTURA — DESACTIVADO
# ═══════════════════════════════════════════════════════════
# La columna "prioridad" que viene de Captura proviene de un proceso
# externo poco fiable. Por decisión de Gaby (03/12/2026) se eliminó el
# pre-filtro: el LLM ahora evalúa TODAS las noticias de Captura. Solo
# las que terminen con prioridad_1 ∈ {ALTA, MEDIA} se escribirán en
# Validacion (filtro post-clasificación en clasificador.py).
COL_PRIORIDAD_ORIGEN = "prioridad"
PRIORIDADES_PERMITIDAS = []   # lista vacía = sin pre-filtro, procesa todo

# ═══════════════════════════════════════════════════════════
# PRIORIZACIÓN (cálculo interno del clasificador)
# ═══════════════════════════════════════════════════════════
# "prioridad" (col F) — campo heredado; se copia desde Captura y no se
# recalcula. Esta lista se mantiene por compatibilidad del fallback
# _calcular_prioridad(), aunque ese valor ya no es el que decide la
# escritura final.
ENTES_PRIORIZACION_ALTA = [
    "Presidente",
    "Presidencia",
    "Ministro",
    "Ministerio del Interior",
    "Policía Nacional",
]

PALABRAS_ENTES_ALTA = []
for _e in ENTES_PRIORIZACION_ALTA:
    PALABRAS_ENTES_ALTA.extend(ENTES[_e])

# "prioridad_1" (col BD) — entes cuya mención eleva a ALTA. SOLO las
# dos personas que encabezan la política pública de seguridad en Ecuador:
# Daniel Noboa (Presidente) y John Reimberg (Ministro del Interior).
# Las instituciones "Presidencia" y "Ministerio del Interior" sin cita
# a la persona van a MEDIA, no a ALTA.
ENTES_ELEVAN_PRIORIDAD_1 = [
    "Presidente",
    "Ministro",
]

PALABRAS_ENTES_ELEVAN_P1 = []
for _e in ENTES_ELEVAN_PRIORIDAD_1:
    PALABRAS_ENTES_ELEVAN_P1.extend(ENTES[_e])

# Entes que elevan solo a MEDIA — todas las instituciones (Presidencia,
# MDI) y otros entes de seguridad (Policía, Defensa, SNAI, ECU 911).
# Útiles para contraste con BD pero de menor nivel jerárquico que
# Noboa/Reimberg.
ENTES_ELEVAN_MEDIA = [
    "Presidencia",
    "Ministerio del Interior",
    "Policía Nacional",
    "Ministerio de Defensa Nacional",
    "SNAI",
    "ECU 911",
]

PALABRAS_ENTES_ELEVAN_MEDIA = []
for _e in ENTES_ELEVAN_MEDIA:
    PALABRAS_ENTES_ELEVAN_MEDIA.extend(ENTES[_e])

# ═══════════════════════════════════════════════════════════
# DETECCIÓN DE TEMPORALIDAD (requisito nuevo para prioridad_1)
# ═══════════════════════════════════════════════════════════
# Una noticia debe tener AL MENOS UNA fecha o expresión temporal para
# ser ALTA/MEDIA. Se detecta tanto fechas absolutas ("15 de diciembre
# de 2026") como expresiones relativas ("ayer", "la semana pasada"),
# que luego pueden codificarse a una fecha exacta usando la fecha
# de publicación como referencia.

# Fechas absolutas: días numerados + mes, mes + año, formatos ISO.
PATRON_FECHA_ABSOLUTA = (
    r"\b("
    r"\d{1,2}\s+de\s+(?:enero|febrero|marzo|abril|mayo|junio|julio|"
    r"agosto|septiembre|octubre|noviembre|diciembre)"
    r"(?:\s+(?:de|del)\s+\d{4})?"
    r"|(?:enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|"
    r"octubre|noviembre|diciembre)\s+(?:de|del)\s+\d{4}"
    r"|\d{4}-\d{2}-\d{2}"
    r"|\d{1,2}/\d{1,2}/\d{2,4}"
    r")\b"
)

# Expresiones temporales relativas y adverbios de tiempo que el LLM
# (o la red de seguridad regex) debe reconocer como "temporalidad".
EXPRESIONES_TEMPORALES = [
    # Días relativos
    r"\bhoy\b", r"\bayer\b", r"\bmañana\b", r"\banteayer\b",
    r"\banoche\b", r"\besta\s+mañana\b", r"\besta\s+tarde\b",
    r"\besta\s+noche\b", r"\besta\s+madrugada\b",
    # Semanas
    r"\besta\s+semana\b", r"\bla\s+semana\s+pasad[ao]\b",
    r"\bsemana\s+anterior\b", r"\bpr[oó]xima\s+semana\b",
    r"\ba\s+inicios?\s+de\s+(?:la\s+)?semana\b",
    r"\ba\s+finales?\s+de\s+(?:la\s+)?semana\b",
    r"\b(?:el\s+)?(?:lunes|martes|mi[eé]rcoles|jueves|viernes|"
    r"s[aá]bado|domingo)(?:\s+pasad[ao])?\b",
    # Meses
    r"\beste\s+mes\b", r"\bmes\s+pasad[ao]\b", r"\bmes\s+anterior\b",
    r"\bpr[oó]ximo\s+mes\b",
    r"\ba\s+inicios?\s+de\s+(?:este\s+|el\s+)?mes\b",
    r"\ba\s+finales?\s+de\s+(?:este\s+|el\s+)?mes\b",
    r"\ba\s+inicios?\s+de\s+(?:enero|febrero|marzo|abril|mayo|junio|"
    r"julio|agosto|septiembre|octubre|noviembre|diciembre)\b",
    r"\ba\s+finales?\s+de\s+(?:enero|febrero|marzo|abril|mayo|junio|"
    r"julio|agosto|septiembre|octubre|noviembre|diciembre)\b",
    # Años
    r"\beste\s+a[ñn]o\b", r"\ba[ñn]o\s+pasad[ao]\b",
    r"\ba[ñn]o\s+anterior\b", r"\bpr[oó]ximo\s+a[ñn]o\b",
    r"\ben\s+(?:20\d{2})\b",
    # "en <mes>" o "en <mes> de YYYY" — la fecha queda implícita por mes
    r"\ben\s+(?:enero|febrero|marzo|abril|mayo|junio|julio|agosto|"
    r"septiembre|octubre|noviembre|diciembre)(?:\s+(?:de|del)\s+20\d{2})?\b",
    # "hace X tiempo"
    r"\bhace\s+\d+\s+(?:d[ií]as?|semanas?|meses?|a[ñn]os?)\b",
    r"\bhace\s+(?:un[ao]?|dos|tres|cuatro|cinco)\s+"
    r"(?:d[ií]as?|semanas?|meses?|a[ñn]os?)\b",
    # Durante/desde
    r"\bdesde\s+(?:ayer|hoy|anoche|el\s+(?:lunes|martes|mi[eé]rcoles|"
    r"jueves|viernes|s[aá]bado|domingo))\b",
    r"\bdurante\s+(?:esta\s+semana|el\s+mes|el\s+a[ñn]o)\b",
    # Trimestres / periodos
    r"\b(?:primer|segundo|tercer|cuarto)\s+trimestre\b",
    r"\b(?:primer|segundo)\s+semestre\b",
    r"\bprimeros?\s+\d+\s+(?:d[ií]as?|semanas?|meses?)\s+(?:de|del)\b",
    # Horas específicas con fecha implícita
    r"\ba\s+las?\s+\d{1,2}(?::\d{2})?\s*(?:am|pm|h|horas?)\b",
]

# PATRONES_VALORES_COMPARATIVOS — solo cifras reales con contexto
# comparativo. Antes mezclaba expresiones puramente temporales ("semana
# pasada") que ahora se detectan por separado en EXPRESIONES_TEMPORALES.
# Dejar aquí solo lo que es realmente "cifra" o "comparación numérica".
PATRONES_VALORES_COMPARATIVOS = [
    r'\d+\s*(%|por\s*ciento)',
    r'\d+\s*(casos?|muertos?|detenidos?|personas?|víctimas?|toneladas?|kilos?'
    r'|armas?|homicidios?|robos?|femicidios?|heridos?|procesados?)',
    r'(aumentó?|disminuyó?|creció?|bajó?|subió?|redujo?|incrementó?)\s*(en\s+)?\d+',
    r'(comparad[oa]|respecto\s+(a|al)|en\s+relación\s+(con|a)|frente\s+a|versus|vs\.?)\s+\d',
    r'20\d{2}\s*[-–]\s*20\d{2}',
    r'(tasa|índice|indicador|estadística)\s+de\s+\d',
    r'\d+\s*de\s+cada\s+\d+',
]

# ═══════════════════════════════════════════════════════════
# COLUMNAS DE SALIDA — Hoja "Validación"
# ═══════════════════════════════════════════════════════════
COLS_DATOS = [
    "id_publicacion", "fecha_publicacion", "fuente", "titulo", "url",
    "prioridad", "texto_publicacion",
]

# Columna de control de lote — cada ejecución (lunes / jueves) = un lote secuencial.
# Formato: "Lote N — DD/MM/YYYY"  (fecha en hora Ecuador UTC-5).
COLS_LOTE = ["lote_procesamiento"]

_COLS_TEMAS = []
for _t in TEMAS:
    _COLS_TEMAS.extend([f"tema_{_t}", f"{_t}_valor", f"{_t}_tipo_valor"])

COLS_CLASIFICACION = (
    ["tematica_principal", "tematicas_detectadas"]
    + _COLS_TEMAS
    + ["entes_mencionados", "tiene_cifras_comparativas",
       "confianza_clasificacion", "modelo_usado", "fecha_clasificacion"]
)

# Columna de verificación humana de categorías (entre clasificación LLM y prioridad_1)
COLS_VERIFICACION_HUMANA = ["verificacion_humana_categorias"]

# Prioridad calculada por el LLM (distinta de "prioridad" copiada de Captura)
COLS_PRIORIDAD_1 = ["prioridad_1"]

COLS_DUPLICADOS = [
    "duplicados_grupo",         # Ej: "GRUPO-1: operativo en Durán"
    "es_noticia_principal",     # "SI" = la más completa del grupo, "NO" = duplicada
    "duplicado_de_id",          # ID de la noticia principal si esta es duplicada
]

COLS_VALIDACION = [
    "nombre_revisor",
    "aprobacion_tematica",
    "otra_aprobacion_tematica",            # NUEVA — segunda aprobación/revisión
    "otra_tematica_corregida_humana",      # NUEVA — segunda corrección temática
    "tematica_corregida_humana",
    "valor_real_bd_mdi", "fuente_dato_bd", "fecha_consulta_bd",
    "resultado_contraste", "observacion_evaluador", "fecha_validacion",
]

COLS_ESTATUS = ["estatus_notificacion"]

# ═══════════════════════════════════════════════════════════
# OPCIONES DE DROPDOWNS (listas de opción única en Sheets)
# ═══════════════════════════════════════════════════════════
OPCIONES_NOMBRE_REVISOR = [
    "ger", "naty", "fer", "xavy", "pau", "edi", "jaim",
]

# Revisores ACTIVOS — subconjunto de OPCIONES_NOMBRE_REVISOR que
# recibirá asignación automática al armar las filas de Validación.
# El clasificador reparte las noticias entre ellos de forma aleatoria
# y equilibrada (diferencia máxima: 1 noticia entre el más y el menos
# cargado). Para añadir o quitar revisores, basta con editar esta lista
# (no hace falta tocar clasificador.py).
REVISORES_ACTIVOS = ["naty", "fer", "edi"]

OPCIONES_ESTATUS_NOTIFICACION = [
    "Pendiente",
    "Notificada",
    "No requiere notificación",
    "En seguimiento",
]

TODAS_COLUMNAS = (
    COLS_DATOS + COLS_LOTE + COLS_CLASIFICACION + COLS_VERIFICACION_HUMANA
    + COLS_PRIORIDAD_1 + COLS_DUPLICADOS + COLS_VALIDACION + COLS_ESTATUS
)

# Opciones de temáticas para dropdown de tematica_corregida_humana
OPCIONES_TEMATICAS_DROPDOWN = TEMAS[:]  # copia de las 13 temáticas

# ═══════════════════════════════════════════════════════════
# GEMINI
# ═══════════════════════════════════════════════════════════
GEMINI_MODEL = "gemini-3.5-flash-lite"
GEMINI_API_URL = (
    "https://generativelanguage.googleapis.com/v1beta/models"
    "/{model}:generateContent?key={api_key}"
)

# ═══════════════════════════════════════════════════════════
# GROQ (fallback cuando Gemini falla)
# ═══════════════════════════════════════════════════════════
# Free tier permanente: 30 RPM, 1 000 RPD (modelos grandes), sin tarjeta.
# Endpoint compatible con OpenAI (chat/completions).
# Modelos gratuitos (nov 2026): openai/gpt-oss-120b, qwen/qwen3.8-27b
GROQ_MODEL = "openai/gpt-oss-120b"
GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"

# ═══════════════════════════════════════════════════════════
# PROMPTS
# ═══════════════════════════════════════════════════════════

PROMPT_CLASIFICACION = """Eres un analista de seguridad de Ecuador del Ministerio del Interior (MDI).
Clasifica esta noticia y devuelve SOLO un JSON válido.

TÍTULO: {titulo}
FUENTE: {fuente}
FECHA: {fecha}
TEXTO:
{texto}

Temáticas de seguridad (datos abiertos MDI/DEES): homicidios_intencionales, toques_de_queda,
estados_de_excepcion, robos, narcotrafico, armas_explosivos, femicidio, operativos,
demas_detenciones, personas_desaparecidas, trata_de_personas, trafico_ilicito_migrantes, otros_delitos.

INSTRUCCIONES CRÍTICAS PARA EXTRAER VALORES NUMÉRICOS (léelas con atención):
- Lee y comprende TODO el contexto de la noticia, no solo busques dígitos.
- Los valores numéricos APARECEN A MENUDO ESCRITOS EN LETRAS. Debes detectarlos y
  convertirlos a número en el campo "valor":
    * "un hombre fue asesinado"      → valor = 1
    * "tres muertos"                 → valor = 3
    * "cuatro detenidos"             → valor = 4
    * "una tonelada de cocaína"      → valor = 1 (unidad: tonelada)
    * "medio centenar de operativos" → valor = 50
    * "una decena de capturas"       → valor = 10
    * "un par de armas"              → valor = 2
    * "docena de víctimas"           → valor = 12
    * "centenar de personas"         → valor = 100
    * "millar de municiones"         → valor = 1000
- NUNCA devuelvas valor=null cuando el texto contiene una cifra en letras. Siempre
  conviértela. Si hay varias cifras del mismo tema, suma o toma la más representativa.
- Si la noticia menciona un evento sin cifra explícita (ej. "un hombre fue asesinado"),
  el valor es 1.
- "tipo_valor" debe ser: "absoluto" (cantidad), "porcentaje" (%), "tasa" (por 100mil hab),
  o "comparativo" (aumento/disminución respecto a otro periodo).

ENTES INSTITUCIONALES (lista exacta — usar estos nombres en "entes_mencionados"):
  - "Presidente"               (menciones: presidente, Noboa, Daniel Noboa)
  - "Presidencia"              (menciones: Presidencia, decreto ejecutivo, gobierno nacional)
  - "Ministro"                 (menciones: ministro del Interior, John Reimberg, Reimberg)
  - "Ministerio del Interior"  (menciones literales de la institución)
  - "Policía Nacional"         (menciones: Policía Nacional, Policía Nacional del Ecuador,
                               Policía, comandante general)
  - "Ministerio de Defensa Nacional" (fuerzas armadas, ejército, comando conjunto)
  - "SNAI"                     (SNAI, cárceles, penitenciaría, rehabilitación social)
  - "ECU 911"                  (ECU 911, ECU911)

CLASIFICACIÓN DE PRIORIDAD_1 (distinta de la columna "prioridad" que viene de Captura).
Devuelve UNO de estos tres valores: "ALTA", "MEDIA", o "BAJA".

Requisitos para categorizar la noticia (LOS CUATRO son obligatorios para ALTA o MEDIA).
Esta combinación permite el CONTRASTE con bases de datos oficiales: tenemos qué (tema),
cuánto (cifra), quién lo dijo o actuó (ente), y cuándo ocurrió (temporalidad):
  (1) TEMA: la noticia aborda al menos una de las 13 temáticas de seguridad.
  (2) CIFRAS DEL TEMA: la noticia contiene al menos una cifra numérica relacionada
      al tema (en dígitos o en letras: "tres muertos", "una tonelada", "40%",
      "6.889 homicidios", "500 detenciones").  Si el único número presente es un
      año suelto sin otra cifra, NO cuenta.
  (3) ENTE: la noticia menciona AL MENOS UN ENTE institucional del listado arriba.
  (4) TEMPORALIDAD: la noticia contiene AL MENOS UNA fecha o expresión temporal:
      · fecha explícita: "15 de diciembre de 2026", "diciembre 2026", "2026-12-15"
      · expresión relativa: "ayer", "hoy", "la semana pasada", "el lunes",
        "a inicios de la semana", "hace 3 días", "en noviembre", "este año"
      · periodo: "el primer trimestre", "los primeros 10 meses"

Si cualquiera de los CUATRO falta → prioridad_1 = "BAJA".

Si se cumplen los tres requisitos, decide ALTA vs MEDIA por quién es el ente:
- "ALTA" — la noticia menciona al PRESIDENTE DANIEL NOBOA o al MINISTRO DEL
  INTERIOR JOHN REIMBERG (uno u otro o ambos, como actor, fuente o cita).
  Pueden detectarse por: "Presidente", "Daniel Noboa", "Noboa", "Ministro del
  Interior", "John Reimberg", "Reimberg". En "entes_mencionados" usa los
  nombres "Presidente" y/o "Ministro".
- "MEDIA" — la noticia menciona a cualquier ente del listado EXCEPTO a Noboa o
  Reimberg: Presidencia (institución sin cita a Noboa), Ministerio del Interior
  (institución sin cita a Reimberg), Policía Nacional, Ministerio de Defensa
  Nacional, SNAI o ECU 911.

CAMPO ESPECIAL "fecha_contextual" — codifica la temporalidad a formato YYYY-MM-DD
cuando sea posible, usando la FECHA de la noticia como referencia. Ejemplos:
- Noticia del 15/12/2026 dice "ayer" → fecha_contextual = "2026-12-14"
- Noticia del 15/12/2026 dice "la semana pasada" → "2026-12-08" (lunes anterior)
- Noticia del 15/12/2026 dice "hace 3 días" → "2026-12-12"
- Si solo menciona "a inicios de noviembre" → "2026-11-01"
- Si no es posible precisar → usa la expresión literal (ej. "este año")
- Si no hay temporalidad → "" (cadena vacía)

Responde EXACTAMENTE con este formato JSON (sin texto adicional):
{{
  "tematica_principal": "<uno de las 13 temáticas>",
  "tematicas_detectadas": ["tema1", "tema2"],
  "entes_mencionados": ["ente1", "ente2"],
  "tiene_cifras_comparativas": true/false,
  "tiene_temporalidad": true/false,
  "fecha_contextual": "YYYY-MM-DD o expresión literal o cadena vacía",
  "prioridad_1": "ALTA o MEDIA o BAJA",
  "homicidios_intencionales": {{"detectado": "SI/NO", "valor": null, "tipo_valor": null}},
  "toques_de_queda": {{"detectado": "SI/NO", "valor": null, "tipo_valor": null}},
  "estados_de_excepcion": {{"detectado": "SI/NO", "valor": null, "tipo_valor": null}},
  "robos": {{"detectado": "SI/NO", "valor": null, "tipo_valor": null}},
  "narcotrafico": {{"detectado": "SI/NO", "valor": null, "tipo_valor": null}},
  "armas_explosivos": {{"detectado": "SI/NO", "valor": null, "tipo_valor": null}},
  "femicidio": {{"detectado": "SI/NO", "valor": null, "tipo_valor": null}},
  "operativos": {{"detectado": "SI/NO", "valor": null, "tipo_valor": null}},
  "demas_detenciones": {{"detectado": "SI/NO", "valor": null, "tipo_valor": null}},
  "personas_desaparecidas": {{"detectado": "SI/NO", "valor": null, "tipo_valor": null}},
  "trata_de_personas": {{"detectado": "SI/NO", "valor": null, "tipo_valor": null}},
  "trafico_ilicito_migrantes": {{"detectado": "SI/NO", "valor": null, "tipo_valor": null}},
  "otros_delitos": {{"detectado": "SI/NO", "valor": null, "tipo_valor": null}}
}}

REGLAS de "valor":
- Si la temática se detecta ("SI"), SIEMPRE intenta extraer un valor numérico del texto.
- Convierte palabras a números: "tres" → 3, "una" → 1, "medio centenar" → 50.
- Si el texto implica un solo evento/persona sin cifra (ej. "fue asesinado"), valor = 1.
- Solo deja valor = null si la temática aparece en contexto general sin evento concreto.
En "entes_mencionados" lista SOLO nombres de instituciones que aparecen explícitamente,
usando los nombres EXACTOS de la lista de ENTES INSTITUCIONALES de arriba."""


PROMPT_DUPLICADOS = """Eres un analista del Ministerio del Interior de Ecuador.
Analiza las siguientes noticias e identifica cuáles se refieren al MISMO evento o hecho
noticioso específico, incluso si son de fuentes distintas o con títulos diferentes.

NOTICIAS:
{lista_noticias}

REGLAS:
- Solo agrupa noticias que claramente se refieren al MISMO evento específico
  (ej. "operativo en barrio X el día Y" de distintas fuentes).
- NO agrupar noticias sobre el mismo TEMA general pero eventos distintos
  (ej. dos robos diferentes en Guayaquil son eventos separados).
- Para cada grupo, identifica cuál noticia es la MÁS COMPLETA
  (la que tiene más detalles, datos concretos y contexto).
- Si una noticia es única (sin duplicados), NO la incluyas en ningún grupo.

Responde SOLO con JSON válido:
{{
  "grupos": [
    {{
      "ids": ["id1", "id2"],
      "id_mas_completa": "id2",
      "evento": "descripción breve del evento común"
    }}
  ]
}}

Si NO hay noticias duplicadas, responde: {{"grupos": []}}"""


# ═══════════════════════════════════════════════════════════
# LÍMITES
# ═══════════════════════════════════════════════════════════
MAX_TEXTO_LLM = 8000
PAUSA_ENTRE_LLM = 0          # legacy (ya no se usa — rate limiter global lo maneja)

# Reintentos: 1 máximo (fail-fast). Si un LLM devuelve 503, insistir
# solo consume cuota y tiempo; mejor pasar al fallback inmediatamente.
MAX_REINTENTOS = 1           # Gemini: 1 reintento ante 429/503 (antes 3)
MAX_REINTENTOS_GROQ = 1      # Groq: 1 reintento (antes 2)

# Espera inicial ante 429/503 (segundos) — corta para no bloquear workers.
PAUSA_REINTENTO_BASE = 3     # antes era 4s con backoff hasta 32s

MAX_REGISTROS_POR_ENVIO = 25  # filas por POST al Web App

# ═══════════════════════════════════════════════════════════
# PARALELIZACIÓN + RATE LIMITING POR API
# ═══════════════════════════════════════════════════════════
# Workers paralelos. 2 es el sweet spot cuando los LLMs están sanos.
# Si observas muchos 503/429, el rate limiter protege sin importar workers.
MAX_WORKERS_PARALELOS = 2

# Rate limiter POR API (cada llamada HTTP consume un slot).  Antes había
# un solo limiter que solo contaba 1 vez por noticia, pero adentro había
# hasta 7 reintentos no-contados que saturaban Gemini. Ahora cada HTTP
# cuenta, respetando los límites reales.
GEMINI_RPM = 13      # Gemini free tier: 15 RPM — dejamos margen
GROQ_RPM = 25        # Groq free tier: 30 RPM — dejamos margen

# ═══════════════════════════════════════════════════════════
# ESTRATEGIA DE LLM (primario → fallback)
# ═══════════════════════════════════════════════════════════
# "groq" recomendado — el 17/12/2026 Gemini estuvo devolviendo 503
# constantemente mientras Groq funcionaba bien.  Groq permite el doble
# de RPM (30 vs 15), tiene 120B parámetros y endpoint compatible OpenAI.
# Cambiar a "gemini" si Groq está caído o su cuota diaria (1000 req) se
# agota antes que la de Gemini (1500 req).
LLM_PRINCIPAL = "groq"        # "groq" o "gemini"

# Circuit breaker: si el LLM principal falla N veces seguidas, saltárselo
# durante cooldown_s segundos (todas las noticias van directo al fallback).
CIRCUIT_BREAKER_FAILS = 5
CIRCUIT_BREAKER_COOLDOWN_S = 120
