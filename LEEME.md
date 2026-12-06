# Verify Web

Verify audita exposiciones orales desde el navegador: se graba a la persona que expone, se transcribe el audio y se contrastan sus afirmaciones con los documentos PDF aportados y con internet. El resultado se muestra con un semáforo de 3 colores (verde, amarillo y naranja).

Proyecto de Fin de Ciclo de 2º DAM. **En desarrollo.**

## Tecnologías

| Parte | Con qué se hace |
|---|---|
| Servidor | Python + FastAPI |
| Base de datos | SQLite |
| Página web | HTML, CSS y JavaScript |
| Transcripción | `faster-whisper`, en el propio PC |
| Inteligencia artificial | API de Claude (SDK oficial `anthropic`) |

## Preparar el entorno

Hace falta **Python 3.11 o superior**.

```powershell
cd backend
python -m venv venv
.\venv\Scripts\activate
pip install -r requirements.txt
```

## Configuración

La configuración está en el archivo `backend\.env`, que no se sube a GitHub porque contiene la clave de la API. Para crearlo, copia `backend\.env.example` como `backend\.env` y escribe tus valores.
