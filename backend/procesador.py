# Trabajo en segundo plano: transcribe la grabación de una sesión y guarda el resultado
import traceback

from basedatos import abrir_conexion
from transcripcion import transcribir_audio_bilingue

# Fase en la que va cada sesión. Se guarda en memoria y no en la base de datos:
# si el servidor se reinicia se pierde, y por eso main.py marca esas sesiones como ERROR al arrancar
progreso_sesiones = {}


def cambiar_fase(sesion_id: int, fase_actual: str, mensaje_error: str | None = None):
    progreso_sesiones[sesion_id] = {"fase_actual": fase_actual, "mensaje_error": mensaje_error}


# Convierte el error técnico en un mensaje que el usuario pueda entender
def explicar_error(error: Exception) -> str:
    if type(error) is ValueError:
        return str(error)
    return f"Error inesperado ({type(error).__name__}). El detalle está en la ventana del servidor."


def guardar_resultados(conexion, sesion_id: int, transcripcion: str):
    conexion.execute(
        "UPDATE sesiones_auditoria SET transcripcion_completa = ?, estado_sesion = 'COMPLETADA' WHERE id = ?",
        (transcripcion, sesion_id),
    )
    conexion.commit()


def procesar_sesion(sesion_id: int):
    # Se ejecuta en segundo plano: necesita su propia conexión porque la de la petición ya se cerró
    conexion = abrir_conexion()
    try:
        sesion = conexion.execute("SELECT * FROM sesiones_auditoria WHERE id = ?", (sesion_id,)).fetchone()

        cambiar_fase(sesion_id, "TRANSCRIBIENDO")
        texto_transcrito = transcribir_audio_bilingue(sesion["ruta_archivo_audio"], sesion["titulo_exposicion"])
        if not texto_transcrito.strip():
            raise ValueError("No se detectó voz en la grabación. Comprueba el micrófono.")

        guardar_resultados(conexion, sesion_id, texto_transcrito)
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
