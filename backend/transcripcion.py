# Transcripción del audio a texto en el propio PC con faster-whisper (no gasta créditos de la API)
from configuracion import MODELO_WHISPER_LOCAL

# Whisper usa este texto como contexto: al ver los términos en inglés bien escritos, tiende a respetarlos
PROMPT_BILINGUE_INICIAL = (
    "Transcripción exacta de una exposición que mezcla español con palabras y términos en inglés "
    "(code-switching / Spanglish). Respeta la escritura original en inglés de términos como: "
    "software, hardware, backend, frontend, framework, API, cloud, server, database, SQL, React, "
    "Python, FastAPI, Electron, token, login, dashboard, marketing, business, target, feedback, "
    "sprint, deploy, testing, performance, machine learning, AI, startup, revenue, streaming..."
)

# El modelo tarda en cargarse: se guarda en esta variable para cargarlo solo la primera vez
modelo_whisper = None


def transcribir_audio_bilingue(ruta_audio: str, palabras_clave_contexto: str = "") -> str:
    global modelo_whisper
    if modelo_whisper is None:
        # Se importa aquí y no al principio porque la librería es pesada y solo hace falta al transcribir
        from faster_whisper import WhisperModel
        modelo_whisper = WhisperModel(MODELO_WHISPER_LOCAL, device="cpu", compute_type="int8")

    # task="transcribe" escribe lo que se dijo, sin traducirlo.
    # multilingual=True detecta el idioma en cada fragmento, no una sola vez al principio.
    # beam_size=5 compara varias transcripciones posibles y se queda con la mejor.
    # vad_filter=True quita los silencios y los ruidos antes de transcribir.
    segmentos, _ = modelo_whisper.transcribe(
        ruta_audio,
        task="transcribe",
        multilingual=True,
        beam_size=5,
        vad_filter=True,
        initial_prompt=f"{PROMPT_BILINGUE_INICIAL} Tema de la exposición: {palabras_clave_contexto}",
    )

    # Cada segmento trae el segundo en que empieza: se convierte en una marca de tiempo [MM:SS]
    lineas = []
    for segmento in segmentos:
        inicio = int(segmento.start)
        lineas.append(f"[{inicio // 60:02d}:{inicio % 60:02d}] {segmento.text.strip()}")
    return "\n".join(lineas)
