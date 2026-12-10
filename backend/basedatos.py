# Conexión con la base de datos SQLite y creación de las 4 tablas del proyecto
import sqlite3
from pathlib import Path

# La base de datos es un solo archivo que se crea junto a este código
RUTA_BASE_DATOS = Path(__file__).parent / "basedatos_verify_web.sqlite"


def abrir_conexion():
    # check_same_thread=False: FastAPI puede usar la conexión desde un hilo distinto al que la abrió
    conexion = sqlite3.connect(RUTA_BASE_DATOS, check_same_thread=False)
    # Con Row se puede leer cada columna por su nombre, por ejemplo fila["correo_electronico"]
    conexion.row_factory = sqlite3.Row
    # SQLite no comprueba las claves foráneas a menos que se active en cada conexión
    conexion.execute("PRAGMA foreign_keys = ON")
    return conexion


# FastAPI llama a esta función en cada petición: entrega la conexión al endpoint
# y la cierra al terminar, aunque el endpoint haya fallado
def obtener_conexion_bd():
    conexion = abrir_conexion()
    try:
        yield conexion
    finally:
        conexion.close()


# Crea las 4 tablas. Con IF NOT EXISTS solo se crean la primera vez que arranca el servidor.
# Relaciones: un usuario tiene muchas sesiones, y cada sesión tiene muchos documentos y muchas afirmaciones.
# ON DELETE CASCADE: al borrar un usuario o una sesión se borra también todo lo que dependía de ellos.
# El CHECK de color_semaforo impide guardar un color que no sea uno de los tres del semáforo.
def crear_tablas():
    conexion = abrir_conexion()
    conexion.executescript("""
        CREATE TABLE IF NOT EXISTS usuarios (
            id                    INTEGER PRIMARY KEY AUTOINCREMENT,
            nombre_completo       TEXT NOT NULL,
            correo_electronico    TEXT NOT NULL UNIQUE,
            contrasena_encriptada TEXT NOT NULL,
            rol_usuario           TEXT DEFAULT 'Estudiante',
            fecha_registro        TEXT DEFAULT (datetime('now', 'localtime'))
        );

        CREATE TABLE IF NOT EXISTS sesiones_auditoria (
            id                     INTEGER PRIMARY KEY AUTOINCREMENT,
            usuario_id             INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
            titulo_exposicion      TEXT NOT NULL,
            nombre_ponente         TEXT NOT NULL,
            duracion_segundos      INTEGER DEFAULT 0,
            ruta_archivo_audio     TEXT,
            transcripcion_completa TEXT,
            porcentaje_respaldo    REAL DEFAULT 0,
            estado_sesion          TEXT DEFAULT 'CREADA',
            fecha_creacion         TEXT DEFAULT (datetime('now', 'localtime'))
        );

        CREATE TABLE IF NOT EXISTS documentos_referencia (
            id                 INTEGER PRIMARY KEY AUTOINCREMENT,
            sesion_id          INTEGER NOT NULL REFERENCES sesiones_auditoria(id) ON DELETE CASCADE,
            nombre_archivo     TEXT,
            ruta_archivo_local TEXT,
            numero_paginas     INTEGER,
            tamano_kb          REAL
        );

        CREATE TABLE IF NOT EXISTS afirmaciones_auditadas (
            id                      INTEGER PRIMARY KEY AUTOINCREMENT,
            sesion_id               INTEGER NOT NULL REFERENCES sesiones_auditoria(id) ON DELETE CASCADE,
            minuto_aproximado       TEXT,
            frase_ponente           TEXT,
            color_semaforo          TEXT CHECK (color_semaforo IN ('VERDE', 'AMARILLO', 'NARANJA')),
            titulo_resultado        TEXT,
            explicacion_auditoria   TEXT,
            origen_fuente           TEXT,
            nombre_documento_citado TEXT,
            pagina_pdf              INTEGER,
            cita_textual            TEXT,
            enlace_web_url          TEXT
        );
    """)
    conexion.commit()
    conexion.close()
