# Seguridad: contraseñas encriptadas con bcrypt y sesiones con tokens JWT
from datetime import datetime, timedelta, timezone

import bcrypt
from fastapi import Depends, Header, HTTPException
from jose import JWTError, jwt

from basedatos import obtener_conexion_bd
from configuracion import CLAVE_SECRETA_JWT

ALGORITMO_JWT = "HS256"
HORAS_VALIDEZ_TOKEN = 8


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
