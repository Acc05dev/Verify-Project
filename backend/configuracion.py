# Configuración del proyecto: todos los valores se leen del archivo .env,
# así no hay claves ni nombres de modelos escritos dentro del código
import os
from pathlib import Path

from dotenv import load_dotenv

# Carga las variables de backend/.env (ese archivo no se sube a GitHub porque contiene la clave de la API)
load_dotenv(Path(__file__).parent / ".env")

# Si una variable no está en el .env se usa el valor por defecto que aparece aquí
CLAVE_API_ANTHROPIC = os.getenv("CLAVE_API_ANTHROPIC", "").strip()
CLAVE_SECRETA_JWT = os.getenv("CLAVE_SECRETA_JWT", "clave_desarrollo_verify_web_dam_2026").strip()
MODELO_WHISPER_LOCAL = os.getenv("MODELO_WHISPER_LOCAL", "small").strip()
MODELO_FILTRADO = os.getenv("MODELO_FILTRADO", "claude-haiku-4-5").strip()
MODELO_AUDITORIA = os.getenv("MODELO_AUDITORIA", "claude-sonnet-5-5").strip()

# El modelo tiny transcribe mal las palabras en inglés: si alguien lo configura, se usa small
if MODELO_WHISPER_LOCAL.startswith("tiny"):
    MODELO_WHISPER_LOCAL = "small"
