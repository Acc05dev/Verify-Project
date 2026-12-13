# Punto de entrada del servidor: crea las tablas al arrancar, define los endpoints /api/... y sirve la página web
import uuid
from pathlib import Path

import uvicorn
from fastapi import BackgroundTasks, Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from basedatos import abrir_conexion, crear_tablas, obtener_conexion_bd
from procesador import procesar_sesion, progreso_sesiones
from seguridad import (crear_token, encriptar_contrasena, obtener_usuario_actual, validar_audio_seguro,
                       validar_pdf_seguro, verificar_contrasena)

CARPETA_FRONTEND = Path(__file__).parent.parent / "frontend"
CARPETA_ARCHIVOS = Path(__file__).parent / "archivos_subidos"
# Límites de los documentos de cada auditoría
MAXIMO_PDFS_POR_SESION = 5
TAMANO_MAXIMO_TOTAL_PDFS = 20 * 1024 * 1024


# Si el servidor se cerró en mitad de una auditoría, esa sesión se quedó en PROCESANDO para siempre.
# Por eso al arrancar se marcan como ERROR, para que el usuario sepa que tiene que repetirlas
def marcar_sesiones_interrumpidas():
    conexion = abrir_conexion()
    conexion.execute("UPDATE sesiones_auditoria SET estado_sesion = 'ERROR' WHERE estado_sesion = 'PROCESANDO'")
    conexion.commit()
    conexion.close()


# Al arrancar se crean las tablas (solo si todavía no existen)
crear_tablas()
CARPETA_ARCHIVOS.mkdir(exist_ok=True)
marcar_sesiones_interrumpidas()

aplicacion = FastAPI(title="Verify Web", description="Versión para navegador")


# Sin esta cabecera el navegador puede seguir usando un app.js antiguo guardado en su caché
@aplicacion.middleware("http")
async def evitar_cache_del_navegador(peticion, siguiente_paso):
    respuesta = await siguiente_paso(peticion)
    respuesta.headers["Cache-Control"] = "no-cache"
    return respuesta


# Pydantic valida los datos antes de que lleguen al endpoint: si algo no cumple, FastAPI responde con un error 422
class DatosRegistro(BaseModel):
    nombre_completo: str = Field(min_length=2, max_length=120)
    correo_electronico: str = Field(max_length=255, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    contrasena: str = Field(min_length=8, max_length=100)
    rol_usuario: str = Field(default="Estudiante", pattern="^(Auditor|Profesor|Estudiante)$")


class DatosInicioSesion(BaseModel):
    correo_electronico: str
    contrasena: str


# Lo que se devuelve al navegador sobre un usuario: la contraseña encriptada nunca sale del servidor
def datos_publicos_usuario(fila) -> dict:
    return {
        "id": fila["id"],
        "nombre_completo": fila["nombre_completo"],
        "correo_electronico": fila["correo_electronico"],
        "rol_usuario": fila["rol_usuario"],
    }


@aplicacion.post("/api/registro", status_code=201)
def registrar_usuario(datos: DatosRegistro, conexion=Depends(obtener_conexion_bd)):
    correo = datos.correo_electronico.strip().lower()

    # Los "?" evitan la inyección SQL: el valor nunca se mezcla con el texto de la consulta
    if conexion.execute("SELECT id FROM usuarios WHERE correo_electronico = ?", (correo,)).fetchone():
        raise HTTPException(status_code=409, detail="Ya existe una cuenta con ese correo electrónico.")

    cursor = conexion.execute(
        "INSERT INTO usuarios (nombre_completo, correo_electronico, contrasena_encriptada, rol_usuario) "
        "VALUES (?, ?, ?, ?)",
        (datos.nombre_completo.strip(), correo, encriptar_contrasena(datos.contrasena), datos.rol_usuario),
    )
    conexion.commit()

    # Al registrarse ya se devuelve un token: el usuario entra directamente, sin tener que iniciar sesión después
    nuevo_usuario = conexion.execute("SELECT * FROM usuarios WHERE id = ?", (cursor.lastrowid,)).fetchone()
    return {"token": crear_token(nuevo_usuario["id"]), "usuario": datos_publicos_usuario(nuevo_usuario)}


@aplicacion.post("/api/inicio-sesion")
def iniciar_sesion(datos: DatosInicioSesion, conexion=Depends(obtener_conexion_bd)):
    correo = datos.correo_electronico.strip().lower()
    usuario = conexion.execute("SELECT * FROM usuarios WHERE correo_electronico = ?", (correo,)).fetchone()

    # El mensaje es el mismo si el correo no existe o si la contraseña es incorrecta:
    # así no se revela qué correos tienen cuenta
    if usuario is None or not verificar_contrasena(datos.contrasena, usuario["contrasena_encriptada"]):
        raise HTTPException(status_code=401, detail="Correo electrónico o contraseña incorrectos.")

    return {"token": crear_token(usuario["id"]), "usuario": datos_publicos_usuario(usuario)}


# obtener_usuario_actual comprueba el token JWT antes de entrar: sin un token válido responde 401
@aplicacion.get("/api/perfil")
def obtener_perfil(usuario_actual=Depends(obtener_usuario_actual)):
    return usuario_actual


# Historial: solo las sesiones del usuario del token, de la más nueva a la más antigua
@aplicacion.get("/api/sesiones")
def listar_sesiones(usuario_actual=Depends(obtener_usuario_actual), conexion=Depends(obtener_conexion_bd)):
    filas = conexion.execute(
        "SELECT id, titulo_exposicion, porcentaje_respaldo, estado_sesion, fecha_creacion "
        "FROM sesiones_auditoria WHERE usuario_id = ? ORDER BY id DESC",
        (usuario_actual["id"],),
    ).fetchall()
    return [dict(fila) for fila in filas]


@aplicacion.get("/api/sesiones/{sesion_id}")
def obtener_detalle_sesion(sesion_id: int, usuario_actual=Depends(obtener_usuario_actual),
                           conexion=Depends(obtener_conexion_bd)):
    return leer_sesion_completa(conexion, sesion_id, usuario_actual["id"])


# Devuelve una sesión con sus documentos y sus afirmaciones, lista para enviarla al navegador
def leer_sesion_completa(conexion, sesion_id: int, usuario_id: int) -> dict:
    # Se filtra también por usuario_id: nadie puede ver las sesiones de otra persona
    sesion = conexion.execute(
        "SELECT * FROM sesiones_auditoria WHERE id = ? AND usuario_id = ?", (sesion_id, usuario_id)
    ).fetchone()
    if sesion is None:
        raise HTTPException(status_code=404, detail="Sesión de auditoría no encontrada.")

    documentos = conexion.execute(
        "SELECT id, nombre_archivo, numero_paginas, tamano_kb FROM documentos_referencia WHERE sesion_id = ?",
        (sesion_id,),
    ).fetchall()
    afirmaciones = conexion.execute(
        "SELECT * FROM afirmaciones_auditadas WHERE sesion_id = ? ORDER BY id", (sesion_id,)
    ).fetchall()
    # La fase actual no está en la base de datos: el procesador la guarda en memoria mientras trabaja
    progreso = progreso_sesiones.get(sesion_id, {})

    resultado = dict(sesion)
    # La ruta del audio en el disco del servidor no se envía al navegador
    resultado.pop("ruta_archivo_audio")
    resultado["documentos_referencia"] = [dict(fila) for fila in documentos]
    resultado["afirmaciones_auditadas"] = [dict(fila) for fila in afirmaciones]
    resultado["fase_actual"] = progreso.get("fase_actual")
    resultado["mensaje_error"] = progreso.get("mensaje_error")
    return resultado


# Recibe la grabación y los PDF cuando el usuario finaliza la exposición.
# Responde 202 (aceptado) al momento y la auditoría sigue trabajando en segundo plano
@aplicacion.post("/api/sesiones", status_code=202)
def finalizar_exposicion(tareas_segundo_plano: BackgroundTasks,
                         titulo_exposicion: str = Form(min_length=1, max_length=200),
                         nombre_ponente: str = Form(min_length=1, max_length=120),
                         duracion_segundos: int = Form(ge=0, le=6 * 60 * 60),
                         archivo_audio: UploadFile = File(),
                         documentos_pdf: list[UploadFile] = File(default=[]),
                         usuario_actual=Depends(obtener_usuario_actual),
                         conexion=Depends(obtener_conexion_bd)):
    # Primero se valida todo y después se guarda: si un archivo no es válido, no queda nada a medias
    if len(documentos_pdf) > MAXIMO_PDFS_POR_SESION:
        raise HTTPException(status_code=400, detail=f"Máximo {MAXIMO_PDFS_POR_SESION} documentos por sesión.")
    contenido_audio = archivo_audio.file.read()
    extension_audio = validar_audio_seguro(contenido_audio)

    pdfs_validados = []
    for documento in documentos_pdf:
        # Path(...).name se queda solo con el nombre, sin carpetas: evita nombres del tipo ..\..\archivo.pdf
        nombre_visible = Path(documento.filename or "documento.pdf").name
        contenido_pdf = documento.file.read()
        numero_paginas = validar_pdf_seguro(nombre_visible, contenido_pdf)
        pdfs_validados.append((nombre_visible, contenido_pdf, numero_paginas))
    if sum(len(contenido_pdf) for _, contenido_pdf, _ in pdfs_validados) > TAMANO_MAXIMO_TOTAL_PDFS:
        raise HTTPException(status_code=400, detail="Los documentos suman más de 20 MB, el máximo por auditoría.")

    # Los archivos se guardan con un nombre aleatorio: evita sobrescrituras y rutas maliciosas
    ruta_audio = CARPETA_ARCHIVOS / f"{uuid.uuid4().hex}{extension_audio}"
    ruta_audio.write_bytes(contenido_audio)

    cursor = conexion.execute(
        "INSERT INTO sesiones_auditoria (usuario_id, titulo_exposicion, nombre_ponente, duracion_segundos, "
        "ruta_archivo_audio, estado_sesion) VALUES (?, ?, ?, ?, ?, 'PROCESANDO')",
        (usuario_actual["id"], titulo_exposicion.strip(), nombre_ponente.strip(), duracion_segundos, str(ruta_audio)),
    )
    sesion_id = cursor.lastrowid

    # Cada PDF se guarda en el disco y se apunta en la tabla documentos_referencia, unido a su sesión
    for nombre_visible, contenido_pdf, numero_paginas in pdfs_validados:
        ruta_pdf = CARPETA_ARCHIVOS / f"{uuid.uuid4().hex}.pdf"
        ruta_pdf.write_bytes(contenido_pdf)
        conexion.execute(
            "INSERT INTO documentos_referencia (sesion_id, nombre_archivo, ruta_archivo_local, numero_paginas, tamano_kb) "
            "VALUES (?, ?, ?, ?, ?)",
            (sesion_id, nombre_visible, str(ruta_pdf), numero_paginas, round(len(contenido_pdf) / 1024, 1)),
        )
    conexion.commit()

    tareas_segundo_plano.add_task(procesar_sesion, sesion_id)
    return leer_sesion_completa(conexion, sesion_id, usuario_actual["id"])


# Se monta al final para que no tape las rutas /api/...
aplicacion.mount("/", StaticFiles(directory=CARPETA_FRONTEND, html=True), name="frontend")

if __name__ == "__main__":
    uvicorn.run(aplicacion, host="127.0.0.1", port=8080)
