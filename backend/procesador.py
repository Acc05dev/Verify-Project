# Trabajo en segundo plano: dirige la auditoría completa (transcribir, extraer afirmaciones, auditar y guardar)
import traceback

import anthropic
from pypdf import PdfReader

from auditoria_ia import auditar_afirmaciones_con_sonnet, extraer_afirmaciones_con_haiku
from basedatos import abrir_conexion
from seguridad import sanitizar_url_segura
from transcripcion import transcribir_audio_bilingue

# Fase en la que va cada sesión. Se guarda en memoria y no en la base de datos:
# si el servidor se reinicia se pierde, y por eso main.py marca esas sesiones como ERROR al arrancar
progreso_sesiones = {}


def cambiar_fase(sesion_id: int, fase_actual: str, mensaje_error: str | None = None):
    progreso_sesiones[sesion_id] = {"fase_actual": fase_actual, "mensaje_error": mensaje_error}


# Texto de las 3 primeras páginas de cada PDF: le sirve a Haiku como pista para escribir bien los términos
def leer_vocabulario_pdf(documentos) -> str:
    texto = ""
    for documento in documentos:
        try:
            for pagina in PdfReader(documento["ruta_archivo_local"]).pages[:3]:
                texto += (pagina.extract_text() or "") + "\n"
        except Exception:
            continue
    return texto[:3000]


# Convierte el error técnico en un mensaje que el usuario pueda entender
def explicar_error(error: Exception) -> str:
    if isinstance(error, anthropic.AuthenticationError):
        return "La clave de la API de Anthropic no es válida. Revisa CLAVE_API_ANTHROPIC en backend\\.env y reinicia el servidor."
    if isinstance(error, anthropic.APIConnectionError):
        return "No hay conexión con la API de Anthropic. Comprueba la conexión a internet."
    if isinstance(error, anthropic.APIStatusError):
        return f"La API de Anthropic rechazó la petición (código {error.status_code}): {error.message}"[:300]
    if type(error) is ValueError:
        return str(error)
    return f"Error inesperado ({type(error).__name__}). El detalle está en la ventana del servidor."


def guardar_resultados(conexion, sesion_id: int, transcripcion: str, lista_afirmaciones: list[dict]):
    # Los valores con nombre (:color_semaforo, :pagina_pdf...) se toman del diccionario de cada afirmación.
    # Igual que con los "?", nunca se mezclan con el texto de la consulta SQL
    for afirmacion in lista_afirmaciones:
        conexion.execute(
            "INSERT INTO afirmaciones_auditadas (sesion_id, minuto_aproximado, frase_ponente, color_semaforo, "
            "titulo_resultado, explicacion_auditoria, origen_fuente, nombre_documento_citado, pagina_pdf, "
            "cita_textual, enlace_web_url) VALUES (:sesion_id, :minuto_aproximado, :frase_ponente, :color_semaforo, "
            ":titulo_resultado, :explicacion_auditoria, :origen_fuente, :nombre_documento_citado, :pagina_pdf, "
            ":cita_textual, :enlace_web_url)",
            {**afirmacion, "sesion_id": sesion_id, "enlace_web_url": sanitizar_url_segura(afirmacion["enlace_web_url"])},
        )

    # porcentaje_respaldo = afirmaciones en verde entre el total (0 si no hubo ninguna afirmación)
    total_verdes = sum(1 for afirmacion in lista_afirmaciones if afirmacion["color_semaforo"] == "VERDE")
    porcentaje_respaldo = round(total_verdes / len(lista_afirmaciones) * 100, 1) if lista_afirmaciones else 0
    conexion.execute(
        "UPDATE sesiones_auditoria SET transcripcion_completa = ?, porcentaje_respaldo = ?, "
        "estado_sesion = 'COMPLETADA' WHERE id = ?",
        (transcripcion, porcentaje_respaldo, sesion_id),
    )
    conexion.commit()


def procesar_sesion(sesion_id: int):
    # Se ejecuta en segundo plano: necesita su propia conexión porque la de la petición ya se cerró
    conexion = abrir_conexion()
    try:
        sesion = conexion.execute("SELECT * FROM sesiones_auditoria WHERE id = ?", (sesion_id,)).fetchone()
        documentos = conexion.execute(
            "SELECT nombre_archivo, ruta_archivo_local, numero_paginas FROM documentos_referencia WHERE sesion_id = ?",
            (sesion_id,),
        ).fetchall()

        cambiar_fase(sesion_id, "TRANSCRIBIENDO")
        texto_transcrito = transcribir_audio_bilingue(sesion["ruta_archivo_audio"], sesion["titulo_exposicion"])
        if not texto_transcrito.strip():
            raise ValueError("No se detectó voz en la grabación. Comprueba el micrófono.")

        cambiar_fase(sesion_id, "EXTRAYENDO")
        extraccion = extraer_afirmaciones_con_haiku(texto_transcrito, leer_vocabulario_pdf(documentos))

        cambiar_fase(sesion_id, "AUDITANDO")
        # Si Haiku no encontró afirmaciones verificables no se llama a Sonnet: no hay nada que auditar
        lista_afirmaciones = []
        if extraccion.lista_afirmaciones:
            lista_afirmaciones = auditar_afirmaciones_con_sonnet(extraccion.lista_afirmaciones, documentos)

        guardar_resultados(conexion, sesion_id, extraccion.transcripcion_corregida, lista_afirmaciones)
        cambiar_fase(sesion_id, "COMPLETADA")
    except Exception as error:
        # Cualquier fallo deja la sesión en ERROR con un mensaje para el usuario.
        # El detalle técnico completo se imprime en la ventana del servidor
        traceback.print_exc()
        conexion.rollback()
        conexion.execute("UPDATE sesiones_auditoria SET estado_sesion = 'ERROR' WHERE id = ?", (sesion_id,))
        conexion.commit()
        cambiar_fase(sesion_id, "ERROR", explicar_error(error))
    finally:
        conexion.close()
