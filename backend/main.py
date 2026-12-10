# Punto de entrada del servidor. Por ahora solo crea las tablas de la base de datos al arrancar
import uvicorn
from fastapi import FastAPI

from basedatos import crear_tablas


# Al arrancar se crean las tablas (solo si todavía no existen)
crear_tablas()

aplicacion = FastAPI(title="Verify Web", description="Versión para navegador")


if __name__ == "__main__":
    uvicorn.run(aplicacion, host="127.0.0.1", port=8080)
