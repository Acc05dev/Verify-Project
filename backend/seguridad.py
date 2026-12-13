# Seguridad: contraseñas con bcrypt, tokens JWT, validación de los archivos subidos y de las URLs
from datetime import datetime, timedelta, timezone
from io import BytesIO

import bcrypt
from fastapi import Depends, Header, HTTPException
from jose import JWTError, jwt
from pypdf import PdfReader

from basedatos import obtener_conexion_bd
from configuracion import CLAVE_SECRETA_JWT

ALGORITMO_JWT = "HS256"
HORAS_VALIDEZ_TOKEN = 8
TAMANO_MAXIMO_PDF = 25 * 1024 * 1024
TAMANO_MAXIMO_AUDIO = 100 * 1024 * 1024

# Magic Bytes: los primeros 4 bytes reales de los formatos de audio que graban los navegadores
FIRMAS_AUDIO = {
    b"\x1a\x45\xdf\xa3": ".webm",
    b"OggS": ".ogg",
}


# La contraseña nunca se guarda tal cual: se guarda su hash, que no se puede convertir de vuelta en la contraseña
def encriptar_contrasena(contrasena_plana: str) -> str:
    # bcrypt solo admite 72 bytes, por eso se recorta (igual al registrar que al comprobar)
    contrasena_bytes = contrasena_plana.encode("utf-8")[:72]
    return bcrypt.hashpw(contrasena_bytes, bcrypt.gensalt()).decode("utf-8")


def verificar_contrasena(contrasena_plana: str, contrasena_encriptada: str) -> bool:
    contrasena_bytes = contrasena_plana.encode("utf-8")[:72]
    return bcrypt.checkpw(contrasena_bytes, contrasena_encriptada.encode("utf-8"))


# El token lleva el id del usuario (sub) y la fecha de caducidad (exp), firmados con la clave secreta
def crear_token(usuario_id: int) -> str:
    fecha_caducidad = datetime.now(timezone.utc) + timedelta(hours=HORAS_VALIDEZ_TOKEN)
    datos_token = {"sub": str(usuario_id), "exp": fecha_caducidad}
    return jwt.encode(datos_token, CLAVE_SECRETA_JWT, algorithm=ALGORITMO_JWT)


# Los endpoints protegidos dependen de esta función: sin un token válido responden con un error 401
def obtener_usuario_actual(cabecera_autorizacion: str = Header(default="", alias="Authorization"),
                           conexion=Depends(obtener_conexion_bd)) -> dict:
    error_no_autorizado = HTTPException(status_code=401, detail="Sesión caducada o no válida. Vuelve a iniciar sesión.")
    # El navegador envía la cabecera "Authorization: Bearer <token>"
    token = cabecera_autorizacion.removeprefix("Bearer ").strip()
    try:
        # jwt.decode comprueba la firma y la caducidad: si el token fue modificado o caducó, lanza JWTError
        datos_token = jwt.decode(token, CLAVE_SECRETA_JWT, algorithms=[ALGORITMO_JWT])
        usuario_id = int(datos_token["sub"])
    except (JWTError, KeyError, ValueError):
        raise error_no_autorizado

    # El usuario del token pudo haberse borrado: se comprueba que sigue en la base de datos
    usuario = conexion.execute(
        "SELECT id, nombre_completo, correo_electronico, rol_usuario FROM usuarios WHERE id = ?",
        (usuario_id,),
    ).fetchone()
    if usuario is None:
        raise error_no_autorizado
    return dict(usuario)


# Comprueba que el archivo es un PDF de verdad y devuelve su número de páginas
def validar_pdf_seguro(nombre_archivo: str, contenido: bytes) -> int:
    if not nombre_archivo.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail=f"«{nombre_archivo}» no es un archivo PDF.")
    if len(contenido) > TAMANO_MAXIMO_PDF:
        raise HTTPException(status_code=400, detail=f"«{nombre_archivo}» supera el tamaño máximo de 25 MB.")
    # Magic Bytes: no basta con la extensión, un PDF real empieza siempre por "%PDF-"
    if not contenido.startswith(b"%PDF-"):
        raise HTTPException(status_code=400, detail=f"«{nombre_archivo}» no es un PDF válido.")
    try:
        # Si pypdf no consigue abrirlo para contar las páginas, el archivo está dañado
        return len(PdfReader(BytesIO(contenido)).pages)
    except Exception:
        raise HTTPException(status_code=400, detail=f"«{nombre_archivo}» está dañado y no se puede leer.")


# Comprueba el audio grabado y devuelve la extensión con la que se va a guardar
def validar_audio_seguro(contenido: bytes) -> str:
    if len(contenido) == 0 or len(contenido) > TAMANO_MAXIMO_AUDIO:
        raise HTTPException(status_code=400, detail="La grabación está vacía o es demasiado grande.")
    # No se mira el nombre del archivo: solo sus primeros 4 bytes reales
    extension = FIRMAS_AUDIO.get(contenido[:4])
    if extension is None:
        raise HTTPException(status_code=400, detail="Formato de audio no reconocido. Usa Chrome, Edge o Firefox.")
    return extension


# Solo se aceptan enlaces http y https: así nunca llega a la página un enlace de tipo javascript: o file:
def sanitizar_url_segura(url: str | None) -> str | None:
    if url and url.strip().lower().startswith(("https://", "http://")):
        return url.strip()
    return None
