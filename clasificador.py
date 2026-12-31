#!/usr/bin/env python3
"""
mdi-clasificador — Clasificador de noticias MDI (cloud).
Lee noticias desde Google Sheets (vía Apps Script Web App),
las clasifica con Gemini y detecta duplicados, luego escribe
los resultados de vuelta a Sheets.

Uso (GitHub Actions o local):
  python clasificador.py                        # clasifica todo
  python clasificador.py --solo-regex           # sin LLM
  python clasificador.py --limite 20            # máx 20 noticias
  python clasificador.py --hoja "Captura_Nov"   # hoja origen personalizada
"""

import argparse
import json
import os
import random
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from threading import Lock

import requests

from config import (
    CIRCUIT_BREAKER_COOLDOWN_S,
    CIRCUIT_BREAKER_FAILS,
    COLS_CLASIFICACION,
    COLS_DATOS,
    COLS_DUPLICADOS,
    COLS_LOTE,
    COLS_ESTATUS,
    COLS_PRIORIDAD_1,
    COLS_VALIDACION,
    COLS_VERIFICACION_HUMANA,
    ENTES,
    ENTES_ELEVAN_MEDIA,
    ENTES_ELEVAN_PRIORIDAD_1,
    ENTES_PRIORIZACION_ALTA,
    EXPRESIONES_TEMPORALES,
    PATRONES_DECLARACION_ALTA,
    GEMINI_API_URL,
    GEMINI_MODEL,
    GEMINI_RPM,
    GROQ_API_URL,
    GROQ_MODEL,
    GROQ_RPM,
    LLM_PRINCIPAL,
    MAX_REGISTROS_POR_ENVIO,
    MAX_REINTENTOS,
    MAX_REINTENTOS_GROQ,
    MAX_TEXTO_LLM,
    MAX_WORKERS_PARALELOS,
    PALABRAS_ENTES_ALTA,
    PALABRAS_ENTES_ELEVAN_P1,
    PALABRAS_ENTES_ELEVAN_MEDIA,
    PATRON_CIFRAS,
    PATRON_CIFRAS_EN_LETRAS,
    PATRON_FECHA_ABSOLUTA,
    PATRONES_TEMAS,
    PATRONES_VALORES_COMPARATIVOS,
    PAUSA_REINTENTO_BASE,
    PROMPT_CLASIFICACION,
    PROMPT_DUPLICADOS,
    REVISORES_ACTIVOS,
    TEMAS,
    TODAS_COLUMNAS,
)


# ═══════════════════════════════════════════════════════════
# RATE LIMITER POR API (una instancia global por servicio)
# ═══════════════════════════════════════════════════════════

class RateLimiter:
    """Ventana deslizante de 60s, thread-safe.

    Cada llamada HTTP a la API consume un slot (incluidos reintentos).
    Si ya se alcanzó el límite, bloquea hasta que el slot más viejo
    "salga" de la ventana.  Debe ser una instancia global compartida
    entre todos los workers que hablen con la misma API.
    """

    def __init__(self, rpm: int, nombre: str = ""):
        self.rpm = max(1, rpm)
        self.nombre = nombre
        self._timestamps: list[float] = []
        self._lock = Lock()

    def wait_for_slot(self) -> None:
        while True:
            with self._lock:
                now = time.time()
                self._timestamps = [t for t in self._timestamps
                                    if now - t < 60.0]
                if len(self._timestamps) < self.rpm:
                    self._timestamps.append(now)
                    return
                oldest = self._timestamps[0]
                espera = 60.0 - (now - oldest) + 0.05
            time.sleep(max(0.05, espera))


# ═══════════════════════════════════════════════════════════
# CIRCUIT BREAKER (saltarse un LLM caído por N segundos)
# ═══════════════════════════════════════════════════════════

class CircuitBreaker:
    """Tras N fallos seguidos, 'abre' el circuito y rechaza llamadas
    por `cooldown_s` segundos, para no hundirse insistiendo en un
    servicio caído.  Se 'cierra' automáticamente al pasar el cooldown.
    """

    def __init__(self, fail_threshold: int, cooldown_s: int, nombre: str):
        self.fail_threshold = fail_threshold
        self.cooldown_s = cooldown_s
        self.nombre = nombre
        self._fails = 0
        self._last_fail = 0.0
        self._open_logged = False
        self._lock = Lock()

    def record_success(self) -> None:
        with self._lock:
            if self._fails > 0 or self._open_logged:
                print(f"   🔌 {self.nombre} recuperado "
                      f"(se cierra el circuit breaker)")
            self._fails = 0
            self._open_logged = False

    def record_failure(self) -> None:
        with self._lock:
            self._fails += 1
            self._last_fail = time.time()

    def is_open(self) -> bool:
        with self._lock:
            if self._fails < self.fail_threshold:
                return False
            elapsed = time.time() - self._last_fail
            if elapsed >= self.cooldown_s:
                # Cooldown expiró — dar otra oportunidad
                self._fails = 0
                self._open_logged = False
                return False
            if not self._open_logged:
                print(f"   🔌 {self.nombre} saltado por {self.cooldown_s}s "
                      f"(circuit breaker abierto tras {self._fails} fallos)")
                self._open_logged = True
            return True


# Instancias globales (thread-safe, compartidas entre workers)
gemini_limiter = RateLimiter(GEMINI_RPM, "Gemini")
groq_limiter = RateLimiter(GROQ_RPM, "Groq")
gemini_breaker = CircuitBreaker(
    CIRCUIT_BREAKER_FAILS, CIRCUIT_BREAKER_COOLDOWN_S, "Gemini",
)
groq_breaker = CircuitBreaker(
    CIRCUIT_BREAKER_FAILS, CIRCUIT_BREAKER_COOLDOWN_S, "Groq",
)


# ═══════════════════════════════════════════════════════════
# LECTURA DESDE GOOGLE SHEETS (vía Apps Script Web App GET)
# ═══════════════════════════════════════════════════════════

def leer_desde_sheets(webapp_url: str, hoja: str | None = None) -> list[dict]:
    """Lee noticias desde el Web App de Apps Script (GET → JSON)."""
    params = {}
    if hoja:
        params["hoja"] = hoja

    print(f"📡 Leyendo noticias desde Sheets …")

    # Paso 1 — petición HTTP (conexión, timeout, DNS, etc.)
    try:
        resp = requests.get(webapp_url, params=params, timeout=60,
                            allow_redirects=True)
    except requests.RequestException as e:
        print(f"❌ Error de conexión al Web App: {e}")
        print(f"   URL: {webapp_url[:80]}…")
        sys.exit(1)

    # Paso 2 — status HTTP
    if resp.status_code >= 400:
        print(f"❌ El Web App respondió HTTP {resp.status_code}")
        print(f"   URL final tras redirecciones: {resp.url[:120]}")
        print(f"   Primeros 400 caracteres de la respuesta:")
        print(f"   {resp.text[:400]!r}")
        sys.exit(1)

    # Paso 3 — parseo JSON (capturado por su propia excepción)
    try:
        datos = resp.json()
    except (ValueError, json.JSONDecodeError):
        # Diagnóstico detallado: respuesta vacía, HTML de login,
        # redirección perdida o Web App no publicado.
        print("❌ La respuesta del Web App NO es JSON válido.")
        print(f"   Status HTTP: {resp.status_code}")
        print(f"   URL final tras redirecciones: {resp.url[:120]}")
        print(f"   Content-Type: {resp.headers.get('Content-Type', '?')}")
        print(f"   Longitud: {len(resp.text)} chars")
        print(f"   Primeros 500 caracteres de la respuesta:")
        print(f"   {resp.text[:500]!r}")
        print()
        print("   Causas comunes:")
        print("   1) La URL del Web App apunta a una versión antigua")
        print("      → En Apps Script: Implementar → Administrar")
        print("        implementaciones → Editar → Nueva versión → Implementar.")
        print("   2) El Web App no está publicado para 'Cualquier persona'")
        print("      → En Implementar debe decir Acceso: 'Cualquier persona'.")
        print("   3) La respuesta es una página HTML de inicio de sesión")
        print("      → Reimplementar como 'Ejecutar como: Yo'.")
        sys.exit(1)

    if isinstance(datos, dict) and "error" in datos:
        print(f"❌ Error del Web App: {datos['error']}")
        sys.exit(1)

    if isinstance(datos, dict) and "data" in datos:
        registros = datos["data"]
    elif isinstance(datos, list):
        registros = datos
    else:
        print(f"❌ Formato inesperado: {str(datos)[:300]}")
        sys.exit(1)

    print(f"   ✅ {len(registros)} noticias leídas")
    return registros


# ═══════════════════════════════════════════════════════════
# PREPARACIÓN DE NOTICIAS
# ═══════════════════════════════════════════════════════════

# Mapeo flexible de columnas de entrada
_MAPEO_COLUMNAS = {
    "id_publicacion": ["id_publicacion", "id", "ID"],
    "titulo": ["titulo", "título", "Titulo", "Título", "title"],
    "fuente": ["fuente", "Fuente", "source", "medio"],
    "fecha_publicacion": ["fecha_publicacion", "fecha", "Fecha",
                          "fecha_publicación", "date"],
    "url": ["url", "URL", "enlace", "link"],
    "noticia_completa": ["noticia_completa", "texto", "contenido",
                         "content", "body", "extracto"],
    "prioridad_origen": ["prioridad", "Prioridad", "priority", "nivel",
                         "prioridad_origen"],
    "texto_publicacion": ["texto_publicacion", "texto_publicación",
                          "Texto_publicacion", "texto publicacion"],
}


def _buscar_campo(registro: dict, campo: str) -> str:
    """Busca un campo en el registro usando mapeo flexible."""
    for variante in _MAPEO_COLUMNAS.get(campo, [campo]):
        if variante in registro:
            return str(registro[variante] or "").strip()
    return ""


def preparar_noticias(registros: list[dict]) -> list[dict]:
    """Normaliza registros crudos de Sheets a formato interno."""
    noticias = []
    for i, reg in enumerate(registros, 1):
        noticia = {
            "id_publicacion": _buscar_campo(reg, "id_publicacion") or str(i),
            "titulo": _buscar_campo(reg, "titulo"),
            "fuente": _buscar_campo(reg, "fuente"),
            "fecha_publicacion": _buscar_campo(reg, "fecha_publicacion"),
            "url": _buscar_campo(reg, "url"),
            "noticia_completa": _buscar_campo(reg, "noticia_completa"),
            # Campos copiados directamente de la hoja Captura
            "prioridad_origen": _buscar_campo(reg, "prioridad_origen"),
            "texto_publicacion": _buscar_campo(reg, "texto_publicacion"),
        }
        # Necesitamos al menos título o texto
        if noticia["titulo"] or noticia["noticia_completa"]:
            noticias.append(noticia)
        else:
            print(f"   ⚠️  Registro {i} sin título ni texto, omitido")
    return noticias


# ═══════════════════════════════════════════════════════════
# CLASIFICACIÓN REGEX (fallback)
# ═══════════════════════════════════════════════════════════

def clasificar_regex(noticia: dict) -> dict:
    """Clasifica una noticia usando patrones regex (sin LLM)."""
    texto = (
        f"{noticia.get('titulo', '')} "
        f"{noticia.get('noticia_completa', '')} "
        f"{noticia.get('texto_publicacion', '')}"
    )
    texto_lower = texto.lower()

    # Detectar temas
    temas_detectados = []
    detalles_temas = {}
    for tema, patrones in PATRONES_TEMAS.items():
        detectado = any(re.search(p, texto_lower) for p in patrones)
        valor = None
        tipo_valor = None
        if detectado:
            temas_detectados.append(tema)
            # Buscar cifras asociadas
            match_cifra = re.search(PATRON_CIFRAS, texto_lower)
            if match_cifra:
                try:
                    valor = float(match_cifra.group(1).replace(",", "").replace(".", ""))
                except ValueError:
                    pass
                unidad = match_cifra.group(2)
                if "por ciento" in unidad or "%" in unidad:
                    tipo_valor = "porcentaje"
                else:
                    tipo_valor = "absoluto"
        detalles_temas[tema] = {
            "detectado": "SI" if detectado else "NO",
            "valor": valor,
            "tipo_valor": tipo_valor,
        }

    tematica_principal = temas_detectados[0] if temas_detectados else "otros_delitos"

    # Detectar entes
    entes_detectados = []
    for ente, palabras in ENTES.items():
        if any(p in texto_lower for p in palabras):
            entes_detectados.append(ente)

    # Cifras del tema (nueva definición estricta: número cerca de palabra
    # clave del tema). Usa la misma función que el modo LLM para coherencia.
    # En modo regex NO hay señal LLM, así que cifras_comparativas=False y
    # confiamos en la proximidad número↔tema.
    valor_tema_regex = detalles_temas.get(tematica_principal, {}).get("valor")
    tiene_cifras = _tiene_cifras_del_tema(
        valor_tema_regex, False, texto_lower,
        tema_principal=tematica_principal,
    )

    # Prioridad (campo heredado, columna F)
    prioridad = _calcular_prioridad(
        tematica_principal, entes_detectados, tiene_cifras, texto_lower
    )

    # prioridad_1 con nueva regla (tema + cifras + ente + temporalidad).
    prioridad_1 = _calcular_prioridad_1(
        tematica_principal, entes_detectados, texto_lower,
        temporalidad_llm=False, fecha_contextual="",
        valor_tema=valor_tema_regex, cifras_comparativas=tiene_cifras,
    )
    # Red de seguridad local: intenta codificar una fecha relativa
    fecha_ctx_regex = _codificar_fecha_relativa(
        texto_lower, noticia.get("fecha_publicacion", ""),
    )

    return {
        "tematica_principal": tematica_principal,
        "tematicas_detectadas": temas_detectados,
        "entes_mencionados": entes_detectados,
        "tiene_cifras_comparativas": tiene_cifras,
        "tiene_temporalidad": _tiene_temporalidad(texto_lower),
        "fecha_contextual": fecha_ctx_regex,
        "detalles_temas": detalles_temas,
        "prioridad": prioridad,
        "prioridad_1": prioridad_1,
        "confianza_clasificacion": "regex",
        "modelo_usado": "regex",
    }


# ═══════════════════════════════════════════════════════════
# CLASIFICACIÓN CON GEMINI
# ═══════════════════════════════════════════════════════════

def llamar_gemini(prompt: str, api_key: str) -> str | None:
    """Llama a la API de Gemini. Rate-limited y con circuit breaker.

    Retorna None si el circuito está abierto o si todos los reintentos
    fallan, para que el llamador pruebe el fallback.
    """
    if gemini_breaker.is_open():
        return None

    url = GEMINI_API_URL.format(model=GEMINI_MODEL, api_key=api_key)
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.1, "maxOutputTokens": 2048},
    }

    for intento in range(MAX_REINTENTOS + 1):
        # Cada HTTP real consume un slot (reintentos incluidos)
        gemini_limiter.wait_for_slot()
        try:
            resp = requests.post(url, json=payload, timeout=45)
            if resp.status_code in (429, 503):
                motivo = ("rate limit" if resp.status_code == 429
                          else "no disponible")
                if intento < MAX_REINTENTOS:
                    espera = PAUSA_REINTENTO_BASE
                    print(f"   ⏳ Gemini {motivo} ({resp.status_code}), "
                          f"reintento en {espera}s …")
                    time.sleep(espera)
                    continue
                # Último intento falló
                gemini_breaker.record_failure()
                return None
            resp.raise_for_status()
            data = resp.json()
            candidates = data.get("candidates", [])
            if candidates:
                parts = candidates[0].get("content", {}).get("parts", [])
                if parts:
                    gemini_breaker.record_success()
                    return parts[0].get("text", "")
            gemini_breaker.record_failure()
            return None
        except requests.RequestException as e:
            if intento < MAX_REINTENTOS:
                print(f"   ⚠️  Error Gemini (reintento): {e}")
                time.sleep(PAUSA_REINTENTO_BASE)
            else:
                print(f"   ❌ Gemini agotado: {e}")
                gemini_breaker.record_failure()
                return None
    return None


def parsear_json_gemini(texto: str) -> dict | None:
    """Extrae JSON de la respuesta de Gemini (a veces viene con markdown)."""
    if not texto:
        return None
    # Intentar directo
    try:
        return json.loads(texto)
    except json.JSONDecodeError:
        pass
    # Buscar bloque ```json ... ```
    match = re.search(r"```(?:json)?\s*\n?(.*?)\n?```", texto, re.DOTALL)
    if match:
        try:
            return json.loads(match.group(1))
        except json.JSONDecodeError:
            pass
    # Buscar primer { ... }
    match = re.search(r"\{.*\}", texto, re.DOTALL)
    if match:
        try:
            return json.loads(match.group(0))
        except json.JSONDecodeError:
            pass
    return None


# ═══════════════════════════════════════════════════════════
# CLASIFICACIÓN CON GROQ (fallback de Gemini)
# ═══════════════════════════════════════════════════════════

def llamar_groq(prompt: str, api_key: str) -> str | None:
    """Llama a la API de Groq. Rate-limited y con circuit breaker.

    Retorna None si el circuito está abierto o si todos los reintentos
    fallan, para que el llamador pruebe el fallback.
    """
    if groq_breaker.is_open():
        return None

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": GROQ_MODEL,
        "messages": [
            {"role": "system", "content": (
                "Eres un analista de seguridad de Ecuador del Ministerio "
                "del Interior (MDI). Responde SOLO con JSON válido, sin "
                "texto adicional."
            )},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.1,
        "max_tokens": 2048,
    }

    for intento in range(MAX_REINTENTOS_GROQ + 1):
        groq_limiter.wait_for_slot()
        try:
            resp = requests.post(
                GROQ_API_URL, json=payload, headers=headers, timeout=45,
            )
            if resp.status_code in (429, 503):
                motivo = ("rate limit" if resp.status_code == 429
                          else "no disponible")
                if intento < MAX_REINTENTOS_GROQ:
                    espera = PAUSA_REINTENTO_BASE
                    print(f"   ⏳ Groq {motivo} ({resp.status_code}), "
                          f"reintento en {espera}s …")
                    time.sleep(espera)
                    continue
                groq_breaker.record_failure()
                return None
            resp.raise_for_status()
            data = resp.json()
            choices = data.get("choices", [])
            if choices:
                groq_breaker.record_success()
                return choices[0].get("message", {}).get("content", "")
            groq_breaker.record_failure()
            return None
        except requests.RequestException as e:
            if intento < MAX_REINTENTOS_GROQ:
                print(f"   ⚠️  Error Groq (reintento): {e}")
                time.sleep(PAUSA_REINTENTO_BASE)
            else:
                print(f"   ❌ Groq agotado: {e}")
                groq_breaker.record_failure()
                return None
    return None


def clasificar_noticia(noticia: dict, api_key: str,
                       groq_api_key: str = "") -> dict:
    """Clasifica una noticia con el LLM principal, con fallback al otro
    LLM y luego a regex.  El orden lo fija config.LLM_PRINCIPAL.

    Si LLM_PRINCIPAL = "groq" (default):  Groq → Gemini → regex
    Si LLM_PRINCIPAL = "gemini":          Gemini → Groq → regex
    """
    texto = noticia.get("noticia_completa", "")
    if len(texto) > MAX_TEXTO_LLM:
        texto = texto[:MAX_TEXTO_LLM] + " [TRUNCADO]"

    prompt = PROMPT_CLASIFICACION.format(
        titulo=noticia.get("titulo", "Sin título"),
        fuente=noticia.get("fuente", "Desconocida"),
        fecha=noticia.get("fecha_publicacion", "Sin fecha"),
        texto=texto or noticia.get("titulo", ""),
    )

    # Decidir orden según LLM_PRINCIPAL
    if LLM_PRINCIPAL == "groq":
        primary_name, primary_fn, primary_key = "Groq", llamar_groq, groq_api_key
        primary_model = GROQ_MODEL
        backup_name, backup_fn, backup_key = "Gemini", llamar_gemini, api_key
        backup_model = GEMINI_MODEL
    else:
        primary_name, primary_fn, primary_key = "Gemini", llamar_gemini, api_key
        primary_model = GEMINI_MODEL
        backup_name, backup_fn, backup_key = "Groq", llamar_groq, groq_api_key
        backup_model = GROQ_MODEL

    # ── Intento 1: LLM principal ──
    modelo_usado = primary_model
    datos = None
    if primary_key:
        respuesta = primary_fn(prompt, primary_key)
        datos = parsear_json_gemini(respuesta)

    # ── Intento 2: LLM de respaldo ──
    if not datos or "tematica_principal" not in datos:
        if backup_key:
            modelo_usado = backup_model
            respuesta = backup_fn(prompt, backup_key)
            datos = parsear_json_gemini(respuesta)

    # ── Intento 3: regex ──
    if not datos or "tematica_principal" not in datos:
        return clasificar_regex(noticia)

    # Normalizar tema principal
    tema_p = datos.get("tematica_principal", "otros_delitos")
    if tema_p not in TEMAS:
        tema_p = "otros_delitos"

    # Extraer detalles por tema
    detalles = {}
    for t in TEMAS:
        info = datos.get(t, {})
        if isinstance(info, dict):
            detalles[t] = {
                "detectado": str(info.get("detectado", "NO")).upper(),
                "valor": info.get("valor"),
                "tipo_valor": info.get("tipo_valor"),
            }
        else:
            detalles[t] = {"detectado": "NO", "valor": None, "tipo_valor": None}

    temas_det = datos.get("tematicas_detectadas", [tema_p])
    if not isinstance(temas_det, list):
        temas_det = [tema_p]
    temas_det = [t for t in temas_det if t in TEMAS] or [tema_p]

    entes = datos.get("entes_mencionados", [])
    if not isinstance(entes, list):
        entes = []

    # Lo que dijo el LLM (puede ser incorrecto si es permisivo)
    cifras_llm = bool(datos.get("tiene_cifras_comparativas", False))

    texto_completo = (
        f"{noticia.get('titulo', '')} "
        f"{noticia.get('noticia_completa', '')} "
        f"{noticia.get('texto_publicacion', '')}"
    ).lower()

    # Red de seguridad para entes_mencionados: escanea el texto buscando
    # cualquier ente del diccionario ENTES y lo agrega si el LLM lo omitió.
    # Esto compensa cuando el LLM no detecta menciones como fuente o cita.
    for ente_nombre, palabras in ENTES.items():
        if ente_nombre in entes:
            continue
        if any(p in texto_completo for p in palabras):
            entes.append(ente_nombre)

    # Validación estricta de cifras del tema (proximidad número↔tema).
    # Este es el valor COHERENTE que se usa TANTO para prioridad_1 COMO
    # para la columna AY. Evita el bug de que el filtro de cifras rechace
    # una noticia ALTA/MEDIA por desacuerdo entre LLM y validación local.
    valor_tema = detalles.get(tema_p, {}).get("valor")
    tiene_cifras_final = _tiene_cifras_del_tema(
        valor_tema, cifras_llm, texto_completo,
        tema_principal=tema_p,
    )

    prioridad = _calcular_prioridad(
        tema_p, entes, tiene_cifras_final, texto_completo,
    )

    # Extraer señales de temporalidad que vinieron del LLM
    temporalidad_llm = bool(datos.get("tiene_temporalidad", False))
    fecha_contextual = str(datos.get("fecha_contextual", "") or "").strip()
    declaradas_por_alta_llm = bool(
        datos.get("cifras_declaradas_por_alta", False)
    )

    # Si el LLM no codificó fecha_contextual, intentar local
    if not fecha_contextual:
        fecha_contextual = _codificar_fecha_relativa(
            texto_completo, noticia.get("fecha_publicacion", ""),
        )

    # prioridad_1: SIEMPRE se calcula localmente con reglas estrictas.
    # Usa tiene_cifras_final (coherente con la columna AY que se escribirá).
    # - Requisitos obligatorios: tema + cifras + ente + temporalidad
    # - ALTA solo si las cifras son DECLARADAS por Noboa o Reimberg
    # - MEDIA si cumple los 4 requisitos pero cifras no son declaradas por ellos
    # - BAJA si falta alguno de los 4 requisitos
    prioridad_1 = _calcular_prioridad_1(
        tema_p, entes, texto_completo,
        temporalidad_llm=temporalidad_llm,
        fecha_contextual=fecha_contextual,
        valor_tema=valor_tema,
        cifras_comparativas=tiene_cifras_final,  # ← coherente con AY
        declaradas_por_alta_llm=declaradas_por_alta_llm,
    )

    return {
        "tematica_principal": tema_p,
        "tematicas_detectadas": temas_det,
        "entes_mencionados": entes,
        "tiene_cifras_comparativas": tiene_cifras_final,  # ← coherente
        "tiene_temporalidad": temporalidad_llm or bool(fecha_contextual),
        "fecha_contextual": fecha_contextual,
        "detalles_temas": detalles,
        "prioridad": prioridad,
        "prioridad_1": prioridad_1,
        "confianza_clasificacion": "llm",
        "modelo_usado": modelo_usado,
    }


# ═══════════════════════════════════════════════════════════
# PRIORIZACIÓN
# ═══════════════════════════════════════════════════════════

def _calcular_prioridad(
    tema: str,
    entes: list[str],
    cifras: bool,
    texto_lower: str,
) -> str:
    """Calcula prioridad: ALTA / MEDIA / BAJA."""
    # ALTA: tema reconocido + ente clave
    es_tema_real = tema in TEMAS and tema != "otros_delitos"
    tiene_ente_alta = (
        any(e in ENTES_PRIORIZACION_ALTA for e in entes)
        or any(p in texto_lower for p in PALABRAS_ENTES_ALTA)
    )
    if es_tema_real and tiene_ente_alta:
        return "ALTA"

    # MEDIA: tema reconocido + cifras comparativas
    if es_tema_real and cifras:
        return "MEDIA"

    # MEDIA: tema reconocido (sin ente clave ni cifras)
    if es_tema_real:
        return "MEDIA"

    return "BAJA"


# Patrones permisivos para detección genérica de cifras.
# Como el tema de seguridad ya está confirmado (homicidios, narcotráfico,
# etc.), cualquier número razonable en el texto cuenta como cifra del tema.
# El año (2020-2030) se excluye para evitar falsos positivos.
_PATRON_DIGITO = re.compile(
    r'\b(?!(?:19|20)\d{2}\b)\d{1,7}(?:[\.,]\d+)?\b'
)
# NOTA: "uno/una/un" quedan FUERA del patrón genérico porque son artículos
# indefinidos muy comunes ("un discurso", "una entrevista") que darían
# falsos positivos. Esos casos como "un hombre fue asesinado" los detecta
# el LLM directamente (devuelve valor=1 en el detalle del tema) o el
# patrón contextual PATRON_CIFRAS_EN_LETRAS (que exige sustantivo del tema).
_PATRON_NUMERO_LETRAS = re.compile(
    r'\b(?:dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|'
    r'once|doce|trece|catorce|quince|dieciseis|diecis[eé]is|diecisiete|'
    r'dieciocho|diecinueve|veinte|veintiuno|veintid[oó]s|veintitr[eé]s|'
    r'treinta|cuarenta|cincuenta|sesenta|setenta|ochenta|noventa|cien|'
    r'ciento|cientos|mil|miles|mill[oó]n|mill[oó]nes|par(?:eja)?|docena|'
    r'docenas|decena|decenas|centenar|centenares|millar|millares|'
    r'medio|media)\b',
    re.IGNORECASE
)


# Patrones compilados para detección de temporalidad
_PATRON_FECHA_ABS_COMP = re.compile(PATRON_FECHA_ABSOLUTA, re.IGNORECASE)
_PATRONES_TEMPORALES_COMP = [
    re.compile(p, re.IGNORECASE) for p in EXPRESIONES_TEMPORALES
]


# Ventana (en caracteres) para considerar que un número está asociado
# a la temática. "500 homicidios" caben en 3 chars; "incautaron 2
# toneladas de cocaína" caben en ~15 chars.  Con 40 chars cubrimos
# casos típicos sin generar muchos falsos positivos. Casos ambiguos
# los resuelve el LLM con el prompt explícito.
_VENTANA_NUMERO_TEMA_CHARS = 40


def _tiene_cifras_del_tema(
    valor_tema,
    cifras_comparativas: bool,
    texto_lower: str,
    tema_principal: str = "",
) -> bool:
    """Decide si la noticia contiene cifras numéricas DIRECTAMENTE
    relacionadas con la temática detectada. Esta es la señal crítica
    que decide si una noticia es contrastable con la BD del MDI.

    Reglas:
      (1) Si el LLM extrajo un valor_tema numérico válido → true
          (el LLM ya validó la asociación cifra↔tema)
      (2) Si el LLM marcó tiene_cifras_comparativas=true → true
          (el LLM afirma que hay cifras del tema)
      (3) Red de seguridad por proximidad: busca en el texto al menos
          una palabra clave de la temática (PATRONES_TEMAS) QUE ESTÉ
          A MENOS DE 60 CARACTERES de un número (dígito o letra).
          Esto filtra casos como "visitó 3 colegios sobre narcotráfico"
          donde el 3 no cuantifica la temática.

    NO cuenta como cifra del tema:
      - años sueltos (2026, 1995)
      - horas (10am, las 15h)
      - artículos "un/una" sin sustantivo del tema cercano
      - números alejados >60 chars de cualquier palabra del tema
    """
    # (1) valor del LLM específico para el tema principal
    if valor_tema is not None and str(valor_tema).strip() not in ("", "null"):
        try:
            float(str(valor_tema).replace(",", ""))
            return True
        except (ValueError, TypeError):
            pass

    # (2) el LLM lo afirmó explícitamente
    if cifras_comparativas:
        return True

    if not texto_lower or not tema_principal:
        return False

    # (3) Red de seguridad: PROXIMIDAD entre número y palabra del tema
    patrones_tema = PATRONES_TEMAS.get(tema_principal, [])
    if not patrones_tema:
        return False

    # Posiciones de las palabras clave del tema en el texto
    posiciones_tema = []
    for pat in patrones_tema:
        try:
            for m in re.finditer(pat, texto_lower):
                posiciones_tema.append((m.start(), m.end()))
        except re.error:
            continue

    if not posiciones_tema:
        return False

    # Posiciones de números (dígitos o letras con contexto)
    posiciones_num = []
    for m in _PATRON_DIGITO.finditer(texto_lower):
        posiciones_num.append((m.start(), m.end()))
    for m in _PATRON_NUMERO_LETRAS.finditer(texto_lower):
        posiciones_num.append((m.start(), m.end()))
    try:
        for m in re.finditer(PATRON_CIFRAS_EN_LETRAS, texto_lower):
            posiciones_num.append((m.start(), m.end()))
    except re.error:
        pass

    if not posiciones_num:
        return False

    # ¿Algún número está dentro de la ventana de alguna palabra del tema?
    for ns, ne in posiciones_num:
        for ts, te in posiciones_tema:
            if ns < ts:
                distancia = ts - ne  # número antes del tema
            else:
                distancia = ns - te  # tema antes del número
            if 0 <= distancia <= _VENTANA_NUMERO_TEMA_CHARS:
                return True

    return False


def _tiene_temporalidad(
    texto_lower: str,
    temporalidad_llm: bool = False,
    fecha_contextual: str = "",
) -> bool:
    """Decide si la noticia contiene al menos una fecha o expresión temporal.

    Chequea cuatro fuentes:
      1) el LLM marcó tiene_temporalidad = true
      2) el LLM devolvió una fecha_contextual no vacía
      3) el texto contiene una fecha absoluta ("15 de diciembre", "diciembre
         de 2026", "2026-12-15")
      4) el texto contiene una expresión temporal relativa ("ayer", "la
         semana pasada", "hace 3 días", "a inicios de noviembre", etc.)
    """
    # (1) marca del LLM
    if temporalidad_llm:
        return True

    # (2) fecha codificada por el LLM
    if fecha_contextual and str(fecha_contextual).strip():
        return True

    if not texto_lower:
        return False

    # (3) fecha absoluta en texto
    if _PATRON_FECHA_ABS_COMP.search(texto_lower):
        return True

    # (4) expresiones temporales relativas
    for pat in _PATRONES_TEMPORALES_COMP:
        if pat.search(texto_lower):
            return True

    return False


def _codificar_fecha_relativa(
    texto_lower: str,
    fecha_publicacion: str,
) -> str:
    """Red de seguridad local: codifica una expresión temporal relativa a
    fecha YYYY-MM-DD usando fecha_publicacion como referencia.

    Es un best-effort: solo cubre los casos más comunes (ayer, hoy, la
    semana pasada, hace N días, etc.).  El LLM hace el trabajo fino en
    `fecha_contextual`; esto es solo respaldo cuando el LLM falla.
    """
    from datetime import timedelta
    # Parsear fecha_publicacion
    base = None
    if fecha_publicacion:
        for fmt in ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M",
                    "%d/%m/%Y", "%d-%m-%Y"):
            try:
                base = datetime.strptime(fecha_publicacion[:19], fmt)
                break
            except (ValueError, TypeError):
                pass
    if base is None:
        return ""

    def fmt(d: datetime) -> str:
        return d.strftime("%Y-%m-%d")

    if re.search(r"\bhoy\b", texto_lower):
        return fmt(base)
    if re.search(r"\b(?:ayer|anoche)\b", texto_lower):
        return fmt(base - timedelta(days=1))
    if re.search(r"\banteayer\b", texto_lower):
        return fmt(base - timedelta(days=2))
    if re.search(r"\bmañana\b", texto_lower):
        return fmt(base + timedelta(days=1))

    # "hace N días/semanas/meses"
    m = re.search(
        r"\bhace\s+(\d+)\s+(d[ií]as?|semanas?|meses?|a[ñn]os?)\b",
        texto_lower,
    )
    if m:
        n = int(m.group(1))
        unidad = m.group(2)
        if "día" in unidad or "dia" in unidad:
            return fmt(base - timedelta(days=n))
        if "semana" in unidad:
            return fmt(base - timedelta(weeks=n))
        if "mes" in unidad:
            return fmt(base - timedelta(days=30 * n))  # aprox
        if "año" in unidad or "ano" in unidad:
            return fmt(base - timedelta(days=365 * n))  # aprox

    # "la semana pasada" → lunes de la semana anterior
    if re.search(r"\b(?:la\s+)?semana\s+pasad[ao]\b", texto_lower):
        dias_al_lunes = base.weekday()
        lunes_esta = base - timedelta(days=dias_al_lunes)
        lunes_anterior = lunes_esta - timedelta(days=7)
        return fmt(lunes_anterior)

    # "mes pasado" → primer día del mes anterior
    if re.search(r"\bmes\s+pasad[ao]\b", texto_lower):
        primer_dia_este = base.replace(day=1)
        ultimo_dia_anterior = primer_dia_este - timedelta(days=1)
        return fmt(ultimo_dia_anterior.replace(day=1))

    # "este año" → año base
    if re.search(r"\beste\s+a[ñn]o\b", texto_lower):
        return str(base.year)
    if re.search(r"\ba[ñn]o\s+(?:pasad[ao]|anterior)\b", texto_lower):
        return str(base.year - 1)

    return ""


# Patrones compilados para detectar si Noboa/Reimberg declararon cifras
_PATRONES_DECLARACION_ALTA_COMP = [
    re.compile(p, re.IGNORECASE) for p in PATRONES_DECLARACION_ALTA
]


def _cifras_declaradas_por_alta(
    texto_lower: str,
    tiene_cifras: bool,
    declaradas_llm: bool = False,
) -> bool:
    """Determina si las cifras del tema son DECLARADAS por Noboa o Reimberg.

    Es la señal que distingue ALTA (ellos declaran) de MEDIA (solo mencionados
    o cifras provienen de otro ente).

    Combina dos fuentes:
      1) el LLM lo indica (cifras_declaradas_por_alta = true en el JSON)
      2) red de seguridad regex: encuentra patrones como
         "Noboa afirmó", "según el Presidente", "Reimberg anunció", etc.
         en el texto, Y la noticia contiene cifras.
    """
    # Sin cifras no puede haber "cifras declaradas por X"
    if not tiene_cifras:
        return False

    # Confianza en el LLM
    if declaradas_llm:
        return True

    # Red de seguridad por escaneo de texto
    if not texto_lower:
        return False

    for pat in _PATRONES_DECLARACION_ALTA_COMP:
        if pat.search(texto_lower):
            return True

    return False


def _calcular_prioridad_1(
    tema: str,
    entes: list[str],
    texto_lower: str = "",
    temporalidad_llm: bool = False,
    fecha_contextual: str = "",
    valor_tema=None,
    cifras_comparativas: bool = False,
    declaradas_por_alta_llm: bool = False,
) -> str:
    """Calcula prioridad_1 según la regla acordada con Gaby (29/12/2026 pm).

    Lógica refinada: ALTA requiere que Noboa o Reimberg DECLAREN las cifras,
    no basta con que estén mencionados en la noticia.

    Reglas:
    - Requisitos OBLIGATORIOS (LOS CUATRO) para ALTA/MEDIA:
        (1) TEMA real de seguridad (no 'otros_delitos')
        (2) CIFRAS del tema (dígitos o escritas en letras)
        (3) ENTE institucional mencionado (cualquiera del listado)
        (4) TEMPORALIDAD (fecha o expresión temporal)
      Si falta cualquiera → "BAJA".

    - "ALTA" — se cumplen los 4 requisitos Y las cifras son DECLARADAS por
      Noboa o Reimberg (p. ej. "Noboa afirmó que hubo 500 homicidios").
      Si hay cita mixta (Noboa + Policía) y Noboa declara, gana ALTA.
    - "MEDIA" — se cumplen los 4 requisitos pero las cifras NO son declaradas
      por Noboa/Reimberg (pueden estar mencionados pero sin ser la fuente,
      o las cifras vienen de otro ente del listado).
    - "BAJA" — no cumple alguno de los 4 requisitos.

    Returns:
        "ALTA", "MEDIA" o "BAJA".
    """
    # Requisito 1 — Tema real (no 'otros_delitos')
    es_tema_real = tema in TEMAS and tema != "otros_delitos"
    if not es_tema_real:
        return "BAJA"

    # Requisito 2 — Cifras numéricas DIRECTAMENTE del tema (proximidad)
    tiene_cifras = _tiene_cifras_del_tema(
        valor_tema, cifras_comparativas, texto_lower,
        tema_principal=tema,
    )
    if not tiene_cifras:
        return "BAJA"

    # Requisito 3 — Temporalidad (fecha o expresión temporal)
    if not _tiene_temporalidad(texto_lower, temporalidad_llm, fecha_contextual):
        return "BAJA"

    # Requisito 4 — Al menos un ente mencionado (cualquiera del listado).
    # Chequea tanto la lista del LLM como palabras en el texto (red de seguridad).
    entes_alta = [e for e in entes if e in ENTES_ELEVAN_PRIORIDAD_1]
    entes_media = [e for e in entes if e in ENTES_ELEVAN_MEDIA]

    if not entes_alta and texto_lower:
        for ente_nombre in ENTES_ELEVAN_PRIORIDAD_1:
            palabras = ENTES[ente_nombre]
            if any(p in texto_lower for p in palabras):
                entes_alta.append(ente_nombre)
                break

    if not entes_media and texto_lower:
        for ente_nombre in ENTES_ELEVAN_MEDIA:
            palabras = ENTES[ente_nombre]
            if any(p in texto_lower for p in palabras):
                entes_media.append(ente_nombre)
                break

    # Si ningún ente mencionado → BAJA
    if not entes_alta and not entes_media:
        return "BAJA"

    # Decidir ALTA vs MEDIA por QUIÉN DECLARA las cifras
    # ALTA solo si Noboa/Reimberg declaran (no solo mencionados)
    if entes_alta and _cifras_declaradas_por_alta(
        texto_lower, tiene_cifras, declaradas_por_alta_llm,
    ):
        return "ALTA"

    # Resto de casos con los 4 requisitos → MEDIA
    return "MEDIA"


# ═══════════════════════════════════════════════════════════
# DETECCIÓN DE DUPLICADOS
# ═══════════════════════════════════════════════════════════

def detectar_duplicados(
    noticias: list[dict], api_key: str,
    groq_api_key: str = "",
) -> dict[str, dict]:
    """Detecta noticias duplicadas usando Gemini → Groq (batch).

    Returns:
        dict[id_publicacion -> {
            "grupo": "GRUPO-1: evento...",
            "es_principal": True/False,
            "id_principal": "id de la noticia más completa",
        }]
    """
    if len(noticias) < 2:
        return {}

    # Preparar lista compacta para el prompt
    items = []
    for n in noticias:
        items.append(
            f"- ID: {n['id_publicacion']} | "
            f"Título: {n.get('titulo', 'Sin título')[:120]} | "
            f"Fuente: {n.get('fuente', '?')} | "
            f"Extracto: {n.get('noticia_completa', '')[:200]}"
        )

    lista_txt = "\n".join(items)
    prompt = PROMPT_DUPLICADOS.format(lista_noticias=lista_txt)

    print(f"🔍 Detectando duplicados entre {len(noticias)} noticias …")
    respuesta = llamar_gemini(prompt, api_key)
    datos = parsear_json_gemini(respuesta)

    # Fallback a Groq si Gemini no devolvió datos válidos
    if (not datos or "grupos" not in datos) and groq_api_key:
        print(f"   ⚠️  Gemini no respondió para duplicados, intentando Groq …")
        respuesta = llamar_groq(prompt, groq_api_key)
        datos = parsear_json_gemini(respuesta)

    resultado = {}

    if datos and "grupos" in datos:
        grupos = datos["grupos"]
        for gi, grupo in enumerate(grupos, 1):
            ids = grupo.get("ids", [])
            mejor = str(grupo.get("id_mas_completa", ""))
            evento = grupo.get("evento", "")
            etiqueta = f"GRUPO-{gi}"
            if evento:
                etiqueta += f": {evento[:60]}"
            for uid in ids:
                uid_str = str(uid)
                es_principal = uid_str == mejor
                resultado[uid_str] = {
                    "grupo": etiqueta,
                    "es_principal": es_principal,
                    "id_principal": mejor,
                }
        print(f"   ✅ {len(grupos)} grupo(s) de duplicados encontrados")
    else:
        print("   ✅ Sin duplicados detectados")

    return resultado


# ═══════════════════════════════════════════════════════════
# CONTROL DE LOTES
# ═══════════════════════════════════════════════════════════

def obtener_siguiente_lote(webapp_url: str,
                           hoja: str = "Validacion") -> tuple[int, str]:
    """Lee la hoja de validación y calcula el siguiente número de lote.

    Si la hoja aún no existe (primera ejecución), devuelve Lote 1 en silencio.
    No usa leer_desde_sheets() porque esa función hace sys.exit() ante
    cualquier error, y aquí varios errores son recuperables (hoja vacía
    o inexistente → simplemente es el primer lote).

    Returns:
        (numero_lote, etiqueta)  — ej. (3, "Lote 3 — 01/12/2026")
    """
    from datetime import timedelta

    # Fecha en hora Ecuador (UTC-5)
    ec_ahora = datetime.now(timezone(timedelta(hours=-5)))
    fecha_ec = ec_ahora.strftime("%d/%m/%Y")

    # Petición HTTP directa (no leer_desde_sheets) para poder tragarnos
    # "Hoja no encontrada" como un caso normal, no un error fatal.
    try:
        resp = requests.get(webapp_url, params={"hoja": hoja},
                            timeout=60, allow_redirects=True)
        if resp.status_code >= 400:
            print(f"   ℹ️  No se pudo leer '{hoja}' (HTTP "
                  f"{resp.status_code}); se inicia en Lote 1.")
            return 1, f"Lote 1 — {fecha_ec}"

        try:
            datos = resp.json()
        except (ValueError, json.JSONDecodeError):
            print(f"   ℹ️  '{hoja}' no respondió JSON; se inicia en Lote 1.")
            return 1, f"Lote 1 — {fecha_ec}"

        # El Web App devuelve {"error": "Hoja 'X' no encontrada"} si la
        # hoja de validación aún no se ha creado — ese es un caso normal
        # en la primera ejecución, no un error.
        if isinstance(datos, dict) and "error" in datos:
            print(f"   ℹ️  Hoja '{hoja}' aún no existe "
                  f"(primera ejecución); se inicia en Lote 1.")
            return 1, f"Lote 1 — {fecha_ec}"

        registros = datos.get("data", []) if isinstance(datos, dict) else []
        if not registros:
            return 1, f"Lote 1 — {fecha_ec}"

        max_lote = 0
        for reg in registros:
            lote_str = str(reg.get("lote_procesamiento", ""))
            match = re.search(r"Lote\s+(\d+)", lote_str)
            if match:
                num = int(match.group(1))
                if num > max_lote:
                    max_lote = num

        nuevo = max_lote + 1
        return nuevo, f"Lote {nuevo} — {fecha_ec}"
    except Exception as e:
        print(f"   ⚠️  No se pudo leer lote anterior: {e}")
        return 1, f"Lote 1 — {fecha_ec}"


# ═══════════════════════════════════════════════════════════
# ASIGNACIÓN AUTOMÁTICA DE REVISORES (round-robin aleatorizado)
# ═══════════════════════════════════════════════════════════

def asignar_revisores(n: int, revisores: list[str]) -> list[str]:
    """Reparte N noticias entre los revisores de forma aleatoria y
    equilibrada (diferencia máxima: 1 noticia entre el más y el menos
    cargado).

    Estrategia:
      1. Calcula cuántas noticias le tocan a cada revisor:
         base = N // K  (parte entera)
         resto = N % K  (reciben 1 más)
      2. Arma una lista plana con cada revisor repetido ese # de veces.
      3. Baraja la lista para que el orden dentro del lote sea aleatorio.

    Ejemplo con N=10 y revisores=["naty","fer","edi"]:
      naty=4, fer=3, edi=3  →  luego barajado.

    Returns:
        Lista de longitud N con el nombre de revisor asignado a cada
        noticia (en el mismo orden que la lista de noticias).
    """
    if not revisores or n <= 0:
        return [""] * n

    k = len(revisores)
    base = n // k
    resto = n % k

    asignaciones: list[str] = []
    for i, rev in enumerate(revisores):
        cantidad = base + (1 if i < resto else 0)
        asignaciones.extend([rev] * cantidad)

    random.shuffle(asignaciones)
    return asignaciones


# ═══════════════════════════════════════════════════════════
# ARMADO DE FILAS DE SALIDA
# ═══════════════════════════════════════════════════════════

def armar_fila(noticia: dict, clasif: dict, dup_info: dict | None,
               lote_str: str = "", nombre_revisor: str = "") -> dict:
    """Arma una fila con todas las columnas para escribir en Sheets.

    Args:
        nombre_revisor: Revisor asignado (naty/fer/edi). Si viene vacío,
            la celda nombre_revisor queda en blanco para que el validador
            la llene manualmente.
    """
    ahora = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")

    fila = {}

    # === Sección DATOS ===
    fila["id_publicacion"] = noticia.get("id_publicacion", "")
    fila["fecha_publicacion"] = noticia.get("fecha_publicacion", "")
    fila["fuente"] = noticia.get("fuente", "")
    fila["titulo"] = noticia.get("titulo", "")
    fila["url"] = noticia.get("url", "")
    # Prioridad: se copia directamente de la hoja Captura (no se recalcula)
    fila["prioridad"] = noticia.get("prioridad_origen", "") or clasif.get("prioridad", "MEDIA")
    # texto_publicacion: copiado de Captura para revisión inmediata del evaluador
    fila["texto_publicacion"] = noticia.get("texto_publicacion", "")[:5000]

    # === Sección LOTE ===
    fila["lote_procesamiento"] = lote_str

    # === Sección CLASIFICACIÓN LLM ===
    fila["tematica_principal"] = clasif.get("tematica_principal", "")
    fila["tematicas_detectadas"] = ", ".join(
        clasif.get("tematicas_detectadas", [])
    )
    # Columnas por tema
    detalles = clasif.get("detalles_temas", {})
    for tema in TEMAS:
        info = detalles.get(tema, {})
        fila[f"tema_{tema}"] = info.get("detectado", "NO")
        fila[f"{tema}_valor"] = info.get("valor") if info.get("valor") else ""
        fila[f"{tema}_tipo_valor"] = info.get("tipo_valor") or ""

    fila["entes_mencionados"] = ", ".join(clasif.get("entes_mencionados", []))
    fila["tiene_cifras_comparativas"] = (
        "SI" if clasif.get("tiene_cifras_comparativas") else "NO"
    )
    fila["confianza_clasificacion"] = clasif.get("confianza_clasificacion", "")
    fila["modelo_usado"] = clasif.get("modelo_usado", "")
    fila["fecha_clasificacion"] = ahora

    # === Sección VERIFICACIÓN HUMANA DE CATEGORÍAS (vacía, la llena el evaluador) ===
    fila["verificacion_humana_categorias"] = ""

    # === Sección PRIORIDAD_1 ===
    # prioridad_1: determinada por el LLM (tema+ente=ALTA, tema+cifras=MEDIA, resto=BAJA)
    # Distinta de "prioridad" (col F) que se copia de Captura.
    fila["prioridad_1"] = clasif.get("prioridad_1", "BAJA")

    # === Sección DUPLICADOS ===
    if dup_info:
        fila["duplicados_grupo"] = dup_info.get("grupo", "")
        fila["es_noticia_principal"] = "SI" if dup_info.get("es_principal") else "NO"
        fila["duplicado_de_id"] = (
            "" if dup_info.get("es_principal")
            else dup_info.get("id_principal", "")
        )
    else:
        fila["duplicados_grupo"] = ""
        fila["es_noticia_principal"] = ""
        fila["duplicado_de_id"] = ""

    # === Sección VALIDACIÓN HUMANA (vacía, salvo nombre_revisor) ===
    for col in COLS_VALIDACION:
        fila[col] = ""
    # El revisor se asigna automáticamente (round-robin aleatorizado).
    # Si nombre_revisor viene vacío, el validador lo llenará a mano.
    if nombre_revisor:
        fila["nombre_revisor"] = nombre_revisor

    # === Sección ESTATUS (vacía) ===
    for col in COLS_ESTATUS:
        fila[col] = ""

    return fila


# ═══════════════════════════════════════════════════════════
# ESCRITURA A GOOGLE SHEETS (vía Apps Script Web App POST)
# ═══════════════════════════════════════════════════════════

def escribir_a_sheets(
    webapp_url: str,
    filas: list[dict],
    hoja_destino: str = "Validacion",
) -> bool:
    """Escribe filas clasificadas a Sheets vía POST al Web App."""
    total = len(filas)
    if total == 0:
        print("   ⚠️  Sin filas para escribir")
        return True

    # Enviar en lotes
    enviadas = 0
    for i in range(0, total, MAX_REGISTROS_POR_ENVIO):
        lote = filas[i : i + MAX_REGISTROS_POR_ENVIO]
        payload = {
            "accion": "escribir_clasificacion",
            "hoja": hoja_destino,
            "columnas": TODAS_COLUMNAS,
            "datos": lote,
        }

        try:
            resp = requests.post(
                webapp_url,
                json=payload,
                timeout=90,
                allow_redirects=True,
            )
            # Apps Script Web App siempre redirige (302),
            # requests sigue la redirección automáticamente
            if resp.status_code < 400:
                enviadas += len(lote)
                print(
                    f"   📤 Lote {i // MAX_REGISTROS_POR_ENVIO + 1}: "
                    f"{len(lote)} filas enviadas ({enviadas}/{total})"
                )
            else:
                print(f"   ❌ Error HTTP {resp.status_code}: {resp.text[:300]}")
                return False
        except requests.RequestException as e:
            print(f"   ❌ Error al escribir lote: {e}")
            return False

        # Pausa entre lotes para no sobrecargar Apps Script
        if i + MAX_REGISTROS_POR_ENVIO < total:
            time.sleep(2)

    print(f"   ✅ {enviadas} filas escritas en hoja '{hoja_destino}'")
    return True


# ═══════════════════════════════════════════════════════════
# FLUJO PRINCIPAL
# ═══════════════════════════════════════════════════════════

def main():
    parser = argparse.ArgumentParser(
        description="Clasificador de noticias MDI (cloud)"
    )
    parser.add_argument(
        "--solo-regex",
        action="store_true",
        help="Clasificar solo con regex, sin usar Gemini",
    )
    parser.add_argument(
        "--limite",
        type=int,
        default=0,
        help="Número máximo de noticias a procesar (0 = todas)",
    )
    parser.add_argument(
        "--hoja",
        type=str,
        default=None,
        help="Nombre de la hoja origen en Google Sheets",
    )
    parser.add_argument(
        "--hoja-destino",
        type=str,
        default="Validacion",
        help="Nombre de la hoja destino (default: Validacion)",
    )
    parser.add_argument(
        "--sin-duplicados",
        action="store_true",
        help="Omitir detección de duplicados",
    )
    args = parser.parse_args()

    # ── Variables de entorno ──
    webapp_url = os.environ.get("WEBAPP_URL")
    if not webapp_url:
        print("❌ Falta variable WEBAPP_URL (URL del Web App de Apps Script)")
        sys.exit(1)

    api_key = os.environ.get("GEMINI_API_KEY", "")
    groq_api_key = os.environ.get("GROQ_API_KEY", "")
    if not args.solo_regex and not api_key:
        print("❌ Falta variable GEMINI_API_KEY (o usa --solo-regex)")
        sys.exit(1)
    if groq_api_key:
        print("   ✅ Groq configurado como fallback de Gemini")
    else:
        print("   ℹ️  GROQ_API_KEY no configurada — fallback será solo regex")

    # ── Lectura ──
    print("=" * 60)
    print("MDI CLASIFICADOR DE NOTICIAS (cloud)")
    print(f"Fecha: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}")
    modo_txt = "regex" if args.solo_regex else (
        "Gemini → Groq → regex" if groq_api_key else "Gemini → regex"
    )
    print(f"Modo: {modo_txt}")
    print("=" * 60)

    # ── Calcular número de lote (lee Validación para saber el último) ──
    num_lote, lote_str = obtener_siguiente_lote(webapp_url, args.hoja_destino)
    print(f"📦 {lote_str}")

    registros = leer_desde_sheets(webapp_url, args.hoja)
    if not registros:
        print("⚠️  No se encontraron noticias para clasificar")
        sys.exit(0)

    # ── SIN pre-filtro por prioridad de origen ──
    # Decisión: la columna "prioridad" de Captura proviene de un proceso
    # externo poco fiable. El LLM evalúa TODAS las noticias; el único
    # filtro vigente es el post-clasificación por prioridad_1 ALTA/MEDIA.
    print(f"📊 {len(registros)} registros leídos de Captura "
          f"(sin pre-filtro — se procesan todos)")

    noticias = preparar_noticias(registros)
    print(f"📋 {len(noticias)} noticias válidas")

    if args.limite > 0:
        noticias = noticias[: args.limite]
        print(f"   (limitado a {args.limite})")

    # ── Clasificación (paralela con rate limiters por API) ──
    clasificaciones: list[dict | None] = [None] * len(noticias)

    if args.solo_regex:
        # Regex puro: secuencial y rápido
        print(f"\n🏷️  Clasificando {len(noticias)} noticias (modo regex) …")
        for i, noticia in enumerate(noticias, 1):
            titulo_corto = (noticia.get("titulo") or "?")[:70]
            print(f"   [{i}/{len(noticias)}] {titulo_corto}")
            clasif = clasificar_regex(noticia)
            clasificaciones[i - 1] = clasif
            prior_origen = noticia.get("prioridad_origen", "?")
            print(
                f"           → {clasif['tematica_principal']} "
                f"| p_origen: {prior_origen} | p1: {clasif.get('prioridad_1', '?')} "
                f"| {clasif['confianza_clasificacion']}"
            )
    else:
        workers = max(1, min(MAX_WORKERS_PARALELOS, len(noticias)))
        # Estimar tiempo según LLM principal (el que cargará más)
        rpm_efectivo = GROQ_RPM if LLM_PRINCIPAL == "groq" else GEMINI_RPM
        tiempo_est = len(noticias) / rpm_efectivo
        print(f"\n🏷️  Clasificando {len(noticias)} noticias en PARALELO …")
        print(f"   ⚙️  LLM principal: {LLM_PRINCIPAL.upper()} "
              f"(fallback: {'gemini' if LLM_PRINCIPAL=='groq' else 'groq'})")
        print(f"   ⚙️  Workers: {workers}")
        print(f"   ⚙️  Rate limits: Gemini {GEMINI_RPM} RPM, "
              f"Groq {GROQ_RPM} RPM (por API)")
        print(f"   ⏱️  Tiempo estimado: ~{tiempo_est:.1f} min")

        tiempo_inicio = time.time()
        contador_lock = Lock()
        procesadas = {"n": 0}

        def _procesar_una(idx: int, noticia: dict) -> tuple[int, dict]:
            clasif = clasificar_noticia(noticia, api_key, groq_api_key)
            with contador_lock:
                procesadas["n"] += 1
                n = procesadas["n"]
                titulo_corto = (noticia.get("titulo") or "?")[:70]
                prior_origen = noticia.get("prioridad_origen", "?")
                print(f"   [{n}/{len(noticias)}] {titulo_corto}")
                print(
                    f"           → {clasif['tematica_principal']} "
                    f"| p_origen: {prior_origen} "
                    f"| p1: {clasif.get('prioridad_1', '?')} "
                    f"| {clasif['confianza_clasificacion']}"
                )
            return idx, clasif

        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = {
                executor.submit(_procesar_una, i, n): i
                for i, n in enumerate(noticias)
            }
            for future in as_completed(futures):
                try:
                    idx, clasif = future.result()
                    clasificaciones[idx] = clasif
                except Exception as e:
                    idx = futures[future]
                    print(f"   ❌ Error noticia {idx + 1}: {e}")
                    clasificaciones[idx] = clasificar_regex(noticias[idx])

        tiempo_real = (time.time() - tiempo_inicio) / 60.0
        print(f"\n   ✅ Clasificación terminada en {tiempo_real:.1f} min "
              f"(estimado {tiempo_est:.1f} min)")

    # Defensive: ninguna debe quedar en None
    for i, c in enumerate(clasificaciones):
        if c is None:
            clasificaciones[i] = clasificar_regex(noticias[i])

    # Nota: el filtro de prioridad BAJA se realiza ANTES de la
    # clasificación (pre-filtro por prioridad de origen de Captura).
    # La prioridad en la salida se copia directamente de Captura,
    # no se recalcula.

    if not noticias:
        print("\n⚠️  No quedan noticias tras filtrar por prioridad")
        sys.exit(0)

    # ── Filtro por prioridad_1 ──
    # Solo las noticias calificadas como ALTA o MEDIA se escriben en
    # Validacion. Las de prioridad_1 vacía NO cumplen los requisitos
    # para contraste (falta algún ente o cifras del tema) y se descartan.
    noticias_filtradas = []
    clasificaciones_filtradas = []
    descartadas = []
    for noticia, clasif in zip(noticias, clasificaciones):
        p1 = (clasif.get("prioridad_1") or "").upper()
        if p1 in ("ALTA", "MEDIA"):
            noticias_filtradas.append(noticia)
            clasificaciones_filtradas.append(clasif)
        else:
            descartadas.append((noticia, clasif))

    total_inicial = len(noticias)
    total_descartadas = len(descartadas)

    print(f"\n🔍 Filtro por prioridad_1 (solo ALTA/MEDIA se escriben):")
    print(f"   ✅ Pasan filtro:  {len(noticias_filtradas)}")
    print(f"   🚫 Descartadas (BAJA): {total_descartadas}  "
          f"(falta tema, ente o temporalidad)")
    if descartadas:
        print(f"   Detalle de descartadas (hasta 15):")
        for n, c in descartadas[:15]:
            titulo = n.get("titulo", "")[:75]
            tema = c.get("tematica_principal", "?")
            entes_lst = c.get("entes_mencionados", [])
            print(f"     - [{tema}] {titulo}")
            print(f"       entes: {entes_lst if entes_lst else '(ninguno)'}")
        if total_descartadas > 15:
            print(f"     ... y {total_descartadas - 15} más")

    noticias = noticias_filtradas
    clasificaciones = clasificaciones_filtradas

    if not noticias:
        print("\n⚠️  Ninguna noticia cumple los requisitos para contraste "
              "(todas quedaron con prioridad_1 vacía).")
        print("   No se escribirá nada en Validacion.")
        sys.exit(0)

    # ── 2º filtro: tiene_cifras_comparativas = SI ──
    # Requisito adicional de Gaby (31/12/2026): solo escribir noticias cuya
    # cifra numérica está DIRECTAMENTE asociada a la temática detectada.
    # Esto garantiza que la noticia es realmente contrastable con la BD MDI.
    noticias_con_cifras = []
    clasificaciones_con_cifras = []
    descartadas_sin_cifras = []
    for noticia, clasif in zip(noticias, clasificaciones):
        if clasif.get("tiene_cifras_comparativas"):
            noticias_con_cifras.append(noticia)
            clasificaciones_con_cifras.append(clasif)
        else:
            descartadas_sin_cifras.append((noticia, clasif))

    total_sin_cifras = len(descartadas_sin_cifras)

    print(f"\n🔢 Filtro por cifras del tema (solo con cifra directa):")
    print(f"   ✅ Pasan filtro:  {len(noticias_con_cifras)}")
    print(f"   🚫 Descartadas (sin cifra del tema): {total_sin_cifras}")
    if descartadas_sin_cifras:
        print(f"   Detalle de descartadas (hasta 10):")
        for n, c in descartadas_sin_cifras[:10]:
            titulo = n.get("titulo", "")[:75]
            tema = c.get("tematica_principal", "?")
            p1 = c.get("prioridad_1", "?")
            print(f"     - [{tema}, p1={p1}] {titulo}")
        if total_sin_cifras > 10:
            print(f"     ... y {total_sin_cifras - 10} más")

    noticias = noticias_con_cifras
    clasificaciones = clasificaciones_con_cifras

    if not noticias:
        print("\n⚠️  Ninguna noticia pasó el filtro de cifras del tema.")
        print("   No se escribirá nada en Validacion.")
        sys.exit(0)

    # ── Duplicados ──
    duplicados_map = {}
    if not args.sin_duplicados and not args.solo_regex and len(noticias) >= 2:
        duplicados_map = detectar_duplicados(noticias, api_key, groq_api_key)

    # ── Asignar revisores (round-robin aleatorizado) ──
    revisores_asignados = asignar_revisores(len(noticias), REVISORES_ACTIVOS)
    # Conteo para el log
    conteo_rev = {}
    for r in revisores_asignados:
        conteo_rev[r] = conteo_rev.get(r, 0) + 1
    print(f"\n👥 Revisores asignados automáticamente:")
    for r in REVISORES_ACTIVOS:
        print(f"   {r}: {conteo_rev.get(r, 0)} noticia(s)")

    # ── Armar filas ──
    print(f"\n📝 Armando {len(noticias)} filas para Sheets …")
    filas = []
    for i, (noticia, clasif) in enumerate(zip(noticias, clasificaciones)):
        dup_info = duplicados_map.get(noticia["id_publicacion"])
        revisor = revisores_asignados[i]
        fila = armar_fila(noticia, clasif, dup_info, lote_str, revisor)
        filas.append(fila)

    # ── Escribir a Sheets ──
    print(f"\n📤 Escribiendo a hoja '{args.hoja_destino}' …")
    ok = escribir_a_sheets(webapp_url, filas, args.hoja_destino)

    # ── Resumen ──
    conteo_origen = {}
    conteo_p1 = {}
    for fila_r, c in zip(filas, clasificaciones):
        po = fila_r.get("prioridad", "?")
        conteo_origen[po] = conteo_origen.get(po, 0) + 1
        p1 = (c.get("prioridad_1") or "BAJA").upper() or "BAJA"
        conteo_p1[p1] = conteo_p1.get(p1, 0) + 1

    print("\n" + "=" * 60)
    print("RESUMEN")
    print(f"  {lote_str}")
    print(f"  Noticias leídas:         {total_inicial}")
    print(f"  Descartadas (p1=BAJA):   {total_descartadas}")
    print(f"  Descartadas (sin cifra): {total_sin_cifras}")
    print(f"  Escritas a Validacion:   {len(filas)}")
    print("  Prioridad (origen Captura):")
    for p in ["ALTA", "MEDIA", "BAJA"]:
        if p in conteo_origen:
            print(f"    {p}: {conteo_origen[p]}")
    print("  Prioridad_1 (calculada):")
    for p in ["ALTA", "MEDIA", "BAJA"]:
        if p in conteo_p1:
            print(f"    {p}: {conteo_p1[p]}")
    if duplicados_map:
        grupos = set()
        for v in duplicados_map.values():
            grupos.add(v["grupo"].split(":")[0].strip())
        print(f"  Grupos duplicados: {len(grupos)}")
    print(f"  Escritura a Sheets: {'✅ OK' if ok else '❌ FALLÓ'}")
    print("=" * 60)

    if not ok:
        sys.exit(1)


if __name__ == "__main__":
    main()
