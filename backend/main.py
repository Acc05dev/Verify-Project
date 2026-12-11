# Punto de entrada del servidor: crea las tablas al arrancar, define los endpoints /api/... y sirve la página web
from pathlib import Path

import uvicorn
from fastapi import Depends, FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from basedatos import crear_tablas, obtener_conexion_bd
from seguridad import crear_token, encriptar_contrasena, obtener_usuario_actual, verificar_contrasena

CARPETA_FRONTEND = Path(__file__).parent.parent / "frontend"


# Al arrancar se crean las tablas (solo si todavía no existen)
crear_tablas()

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


# Se monta al final para que no tape las rutas /api/...
aplicacion.mount("/", StaticFiles(directory=CARPETA_FRONTEND, html=True), name="frontend")

if __name__ == "__main__":
    uvicorn.run(aplicacion, host="127.0.0.1", port=8080)
