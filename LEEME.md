# Verify Web: versión para navegador

Verify audita exposiciones orales desde el navegador: grabas a la persona que expone y la aplicación transcribe el audio, extrae las afirmaciones verificables y las contrasta con los PDF aportados y con internet, mostrando el resultado con un semáforo de 3 colores. Es un proyecto **independiente**: todo lo que necesita (código, configuración, entorno y base de datos) está dentro de esta carpeta.

## Cómo funciona

1. Grabas la exposición en el navegador. Mientras grabas no se envía nada.
2. Al pulsar **Finalizar exposición** el audio (y los PDF, si los hay) se suben al servidor.
3. El servidor trabaja en segundo plano y la web le pregunta cada segundo cómo va:
   - **Transcripción** en tu propio PC con `faster-whisper` (gratis, entiende español con palabras en inglés).
   - **Claude Haiku** corrige el inglés mal transcrito y extrae las afirmaciones verificables.
   - **Claude Sonnet** contrasta cada afirmación con los PDF y con una búsqueda en internet.
4. El resultado se guarda en SQLite y se muestra con tarjetas verdes, amarillas y naranjas.

## Tecnologías

| Parte | Con qué está hecha |
|---|---|
| Servidor | Python + FastAPI. Un solo servidor que da la API y también sirve la página web |
| Base de datos | SQLite con el módulo `sqlite3` de Python y SQL escrito a mano |
| Página web | Un `index.html`, un `estilos.css` y un `app.js` (sin frameworks y sin compilar nada) |
| Transcripción | `faster-whisper`, en el propio PC |
| Inteligencia artificial | SDK oficial `anthropic`: primero Claude Haiku y después Claude Sonnet con búsqueda web |

La base de datos tiene **4 tablas** relacionadas: `usuarios`, `sesiones_auditoria`, `documentos_referencia` y `afirmaciones_auditadas`.

## Requisitos

- **Python 3.11 o superior** (comprobar con `python --version`).
- Navegador **Chrome, Edge o Firefox** y un micrófono.
- Conexión a internet y una **clave de la API de Anthropic** con saldo: cada auditoría consume créditos.

## Configuración

Toda la configuración está en un único archivo: **`backend\.env`**. Si no existe, cópialo de `backend\.env.example`. Después de cambiarlo hay que reiniciar el servidor.

| Variable | Para qué sirve |
|---|---|
| `CLAVE_API_ANTHROPIC` | La clave de la API. Sin una clave válida no se puede auditar |
| `CLAVE_SECRETA_JWT` | Clave con la que se firman los tokens de sesión |
| `MODELO_WHISPER_LOCAL` | Modelo de transcripción: `small` (recomendado) o `base` |
| `MODELO_FILTRADO` / `MODELO_AUDITORIA` | Modelos de Claude: `claude-haiku-4-5` y `claude-sonnet-5-5` |

> El archivo `.env` contiene la clave: no se sube a GitHub (está en `.gitignore`).

## Arrancar

**Opción rápida:** doble clic en `iniciar_web.bat`. La primera vez instala las librerías (tarda varios minutos porque incluye las de transcripción) y después abre el navegador solo.

**Opción manual (PowerShell):**

```powershell
cd backend
python -m venv venv
.\venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

Después abre **http://127.0.0.1:8080** en el navegador. La documentación automática de la API está en **http://127.0.0.1:8080/docs**.

> La primera transcripción descarga el modelo de Whisper (unos 500 MB) si no estaba ya en el PC.

> El micrófono solo funciona si entras por `127.0.0.1` o `localhost` (o por HTTPS).

## Guion para la demo

1. **Crear cuenta:** nombre, correo, contraseña (mínimo 8 caracteres) y rol.
2. **Nueva auditoría:** título y ponente. Opcional: elegir uno o varios PDF.
3. **Iniciar grabación:** exponer con datos concretos (fechas, cifras), probar **Pausar** y **Reanudar**, y pulsar **Finalizar exposición**.
4. Pantalla de progreso con las 3 fases y después el **panel de resultados**: métricas, filtros por color, transcripción y tarjetas con su fuente.
5. **Exportar acta de auditoría:** el navegador permite "Guardar como PDF".
6. **Cerrar sesión** y entrar con otra cuenta: cada usuario solo ve su propio historial.

## Estructura

| Archivo | Qué hace |
|---|---|
| `iniciar_web.bat` | Arranque con doble clic |
| `backend\main.py` | Punto de entrada del servidor y endpoints `/api/...` |
| `backend\configuracion.py` | Lee el archivo `.env` |
| `backend\basedatos.py` | Conexión SQLite y creación de las 4 tablas |
| `backend\seguridad.py` | bcrypt, JWT, validación de archivos y de URLs |
| `backend\procesador.py` | Dirige la auditoría en segundo plano y guarda el resultado |
| `backend\transcripcion.py` | Convierte el audio en texto con faster-whisper |
| `backend\auditoria_ia.py` | Llamadas a Claude Haiku y Claude Sonnet |
| `backend\.env.example` | Plantilla de configuración |
| `backend\requirements.txt` | Librerías de Python |
| `frontend\index.html` | Estructura de las pantallas |
| `frontend\estilos.css` | Aspecto visual |
| `frontend\app.js` | Lógica: login, grabadora, seguimiento y resultados |
| `frontend\icono_verify.svg` | Logotipo |

## Endpoints de la API

| Método | Ruta | Para qué |
|---|---|---|
| POST | `/api/registro` | Crear cuenta (devuelve token) |
| POST | `/api/inicio-sesion` | Iniciar sesión (devuelve token) |
| GET | `/api/perfil` | Datos del usuario conectado |
| GET | `/api/sesiones` | Historial del usuario |
| POST | `/api/sesiones` | "Finalizar exposición": guarda audio y PDF y lanza la auditoría (responde al momento) |
| GET | `/api/sesiones/{id}` | Estado, fase actual y, al terminar, las afirmaciones auditadas |

## Seguridad

- Contraseñas con **bcrypt** y sesiones con **JWT**; cada usuario solo puede leer sus sesiones.
- SQL siempre **parametrizado** (`?`), nunca concatenando texto.
- Archivos subidos: se comprueban los **Magic Bytes** y el tamaño, y se guardan con nombre aleatorio.
- **Prompt injection:** la transcripción y los PDF se envían a Claude dentro de `<contenido_exposicion_no_confiable>` y los prompts ordenan tratarlo solo como texto del ponente.
- La respuesta de la IA se trata como datos: `json.loads` + validación con **Pydantic**. Nunca `eval` ni `exec`.
- Los enlaces solo se aceptan si empiezan por `http://` o `https://`, y la web pinta todo con `textContent` (anti-XSS).

## Solución de problemas

| Problema | Solución |
|---|---|
| `python` no se reconoce | Reinstala Python marcando **"Add python.exe to PATH"** |
| "No se puede conectar con el servidor" | El servidor no está arrancado: `python main.py` en `backend` |
| "Falta la clave de la API" o "no es válida" | Escribe la clave en `CLAVE_API_ANTHROPIC` dentro de `backend\.env` y reinicia el servidor |
| "No se detectó voz en la grabación" | El micrófono no captó nada: revisa cuál está seleccionado en el navegador |
| "No se pudo usar el micrófono" | Pulsa el candado de la barra de direcciones y permite el micrófono |
| Una auditoría aparece como "No completada" | Se cerró el servidor mientras trabajaba o hubo un error: repite la grabación |
| `[Errno 10048]` (puerto 8080 en uso) | Ya hay otro Verify Web abierto: ciérralo |
| Empezar con la base de datos vacía | Para el servidor y borra `backend\basedatos_verify_web.sqlite` y `backend\archivos_subidos` |
