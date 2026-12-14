// Seguridad: todo texto que llega del servidor se pinta con textContent, nunca con innerHTML (evita XSS)

const CLAVE_TOKEN = 'token_verify'
const DURACION_MINIMA_SEGUNDOS = 3
const SEGUNDOS_ENTRE_CONSULTAS = 1
const FASES = ['TRANSCRIBIENDO', 'EXTRAYENDO', 'AUDITANDO']
const TEXTOS_GRABADORA = { inactive: 'Lista para grabar', recording: 'Grabando', paused: 'En pausa' }
const TEXTOS_ESTADO_SESION = { CREADA: 'Creada', PROCESANDO: 'Procesando...', ERROR: 'No completada' }
const ETIQUETAS_SEMAFORO = {
  VERDE: 'Respaldado por la fuente',
  AMARILLO: 'Sin referencias localizadas',
  NARANJA: 'Discrepancia detectada',
}
const NOMBRES_FILTROS = { TODAS: 'Todas', VERDE: 'Verdes', AMARILLO: 'Amarillas', NARANJA: 'Naranjas' }

// Estado de la aplicación: quién ha iniciado sesión y qué se está haciendo en este momento
let usuario_actual = null
let sesion_abierta_id = null
let temporizador_seguimiento = null
let datos_nueva_sesion = null

// Estado de la grabadora
let grabador = null
let flujo_microfono = null
let fragmentos_audio = []
let segundos_grabados = 0
let temporizador_cronometro = null

// Funciones cortas que se usan en todo el archivo
function buscar(id) {
  return document.getElementById(id)
}

function mostrar(elemento, visible) {
  elemento.classList.toggle('oculto', !visible)
}

// Escribe un mensaje en una caja de error. Con un mensaje vacío, la caja se oculta
function mostrar_error(id_caja, mensaje) {
  buscar(id_caja).textContent = mensaje
  mostrar(buscar(id_caja), Boolean(mensaje))
}

function crear_elemento(etiqueta, clase, texto) {
  const elemento = document.createElement(etiqueta)
  elemento.className = clase
  elemento.textContent = texto
  return elemento
}

// Convierte segundos al formato MM:SS del cronómetro
function formatear_duracion(segundos) {
  const minutos = Math.floor(segundos / 60)
  return String(minutos).padStart(2, '0') + ':' + String(segundos % 60).padStart(2, '0')
}

// La fecha llega de SQLite como "2026-12-11 18:30:00" y se muestra como "11/12/2026 18:30"
function formatear_fecha(texto_fecha) {
  const [fecha, hora] = texto_fecha.split(' ')
  const [anio, mes, dia] = fecha.split('-')
  return `${dia}/${mes}/${anio} ${hora.slice(0, 5)}`
}

function es_url_segura(url) {
  return typeof url === 'string' && (url.startsWith('https://') || url.startsWith('http://'))
}

// Todas las llamadas al servidor pasan por aquí: añade el token y convierte los errores en mensajes
async function peticion_api(metodo, ruta, cuerpo) {
  const opciones = { method: metodo, headers: {} }
  const token = localStorage.getItem(CLAVE_TOKEN)
  if (token) opciones.headers['Authorization'] = 'Bearer ' + token

  // Los archivos se envían como FormData (el navegador pone la cabecera) y el resto de datos como JSON
  if (cuerpo instanceof FormData) {
    opciones.body = cuerpo
  } else if (cuerpo) {
    opciones.headers['Content-Type'] = 'application/json'
    opciones.body = JSON.stringify(cuerpo)
  }

  let respuesta
  try {
    respuesta = await fetch(ruta, opciones)
  } catch {
    throw new Error('No se puede conectar con el servidor. ¿Está arrancado?')
  }
  const datos = await respuesta.json().catch(() => ({}))

  // Un 401 con token guardado significa que el token caducó: se vuelve a la pantalla de login
  const mensaje = typeof datos.detail === 'string' ? datos.detail : 'Revisa los datos introducidos.'
  if (respuesta.status === 401 && token) {
    cerrar_sesion()
    mostrar_error('mensaje-error-login', mensaje)
  }
  if (!respuesta.ok) throw new Error(mensaje)
  return datos
}

// Solo se ve una vista a la vez: la que se pide se muestra y las demás se ocultan
function mostrar_vista(id_vista) {
  for (const vista of document.querySelectorAll('.vista')) mostrar(vista, vista.id === id_vista)
  window.scrollTo(0, 0)
}

function cambiar_pestana(es_registro) {
  buscar('pestana-inicio').classList.toggle('activa', !es_registro)
  buscar('pestana-registro').classList.toggle('activa', es_registro)
  mostrar(buscar('formulario-inicio'), !es_registro)
  mostrar(buscar('formulario-registro'), es_registro)
  mostrar_error('mensaje-error-login', '')
}

// El registro y el inicio de sesión hacen lo mismo: enviar los datos y guardar el token que devuelve el servidor
async function enviar_credenciales(evento, ruta, datos) {
  evento.preventDefault()
  try {
    const respuesta = await peticion_api('POST', ruta, datos)
    localStorage.setItem(CLAVE_TOKEN, respuesta.token)
    usuario_actual = respuesta.usuario
    buscar('formulario-inicio').reset()
    buscar('formulario-registro').reset()
    mostrar_pantalla_principal()
  } catch (error) {
    mostrar_error('mensaje-error-login', error.message)
  }
}

function manejar_inicio_sesion(evento) {
  enviar_credenciales(evento, '/api/inicio-sesion', {
    correo_electronico: buscar('inicio-correo').value,
    contrasena: buscar('inicio-contrasena').value,
  })
}

function manejar_registro(evento) {
  enviar_credenciales(evento, '/api/registro', {
    nombre_completo: buscar('registro-nombre').value,
    correo_electronico: buscar('registro-correo').value,
    contrasena: buscar('registro-contrasena').value,
    rol_usuario: buscar('registro-rol').value,
  })
}

function mostrar_pantalla_principal() {
  mostrar_error('mensaje-error-login', '')
  mostrar(buscar('pantalla-login'), false)
  mostrar(buscar('pantalla-principal'), true)
  buscar('nombre-usuario').textContent = usuario_actual.nombre_completo
  buscar('rol-usuario').textContent = usuario_actual.rol_usuario + ' · ' + usuario_actual.correo_electronico
  abrir_nueva_auditoria()
}

function cerrar_sesion() {
  detener_microfono()
  dejar_de_seguir()
  localStorage.removeItem(CLAVE_TOKEN)
  usuario_actual = null
  mostrar(buscar('pantalla-principal'), false)
  mostrar(buscar('pantalla-login'), true)
}

// Antes de salir de la grabadora se pregunta, para no perder una grabación sin querer
function confirmar_abandono_grabacion() {
  const esta_grabando = grabador && grabador.state !== 'inactive'
  if (esta_grabando && !confirm('Hay una grabación en curso y se perderá. ¿Quieres salir igualmente?')) return false
  detener_microfono()
  return true
}

// Pide al servidor las sesiones del usuario y las pinta en la barra lateral
async function cargar_historial() {
  const lista = buscar('lista-historial')
  try {
    const sesiones = await peticion_api('GET', '/api/sesiones')
    lista.replaceChildren()
    if (sesiones.length === 0) lista.append(crear_elemento('li', 'ayuda', 'Todavía no hay auditorías.'))

    for (const sesion of sesiones) {
      const resumen = sesion.estado_sesion === 'COMPLETADA'
        ? sesion.porcentaje_respaldo + ' % respaldado'
        : TEXTOS_ESTADO_SESION[sesion.estado_sesion]
      const elemento = crear_elemento('li', sesion.id === sesion_abierta_id ? 'activa' : '')
      elemento.append(
        crear_elemento('span', 'historial-titulo', sesion.titulo_exposicion),
        crear_elemento('span', 'detalle', formatear_fecha(sesion.fecha_creacion) + ' · ' + resumen)
      )
      elemento.addEventListener('click', () => {
        if (confirmar_abandono_grabacion()) seguir_sesion(sesion.id)
      })
      lista.append(elemento)
    }
  } catch (error) {
    lista.replaceChildren(crear_elemento('li', 'ayuda', error.message))
  }
}

function abrir_nueva_auditoria() {
  if (!confirmar_abandono_grabacion()) return
  dejar_de_seguir()
  buscar('formulario-sesion').reset()
  mostrar_error('mensaje-error-datos', '')
  mostrar_vista('vista-datos')
  cargar_historial()
}

// Comprueba los datos del formulario y pasa a la pantalla de grabación. Aquí todavía no se envía nada
function manejar_formulario_sesion(evento) {
  evento.preventDefault()
  const titulo = buscar('sesion-titulo').value.trim()
  const ponente = buscar('sesion-ponente').value.trim()
  const archivos_pdf = Array.from(buscar('sesion-pdfs').files)

  if (!titulo || !ponente) return mostrar_error('mensaje-error-datos', 'El título y el ponente son obligatorios.')
  if (archivos_pdf.length > 5) return mostrar_error('mensaje-error-datos', 'Puedes subir como máximo 5 documentos.')
  for (const archivo of archivos_pdf) {
    if (!archivo.name.toLowerCase().endsWith('.pdf')) return mostrar_error('mensaje-error-datos', archivo.name + ' no es un PDF.')
    if (archivo.size > 25 * 1024 * 1024) return mostrar_error('mensaje-error-datos', archivo.name + ' supera los 25 MB.')
  }

  datos_nueva_sesion = { titulo, ponente, archivos_pdf }
  const texto_documentos = archivos_pdf.map((archivo) => archivo.name).join(', ') || 'Sin documentos (verificación en internet)'
  buscar('grabacion-titulo').textContent = titulo
  buscar('grabacion-detalles').textContent = 'Ponente: ' + ponente + ' · ' + texto_documentos
  segundos_grabados = 0
  buscar('cronometro').textContent = '00:00'
  mostrar_error('mensaje-error-grabacion', '')
  actualizar_grabadora()
  mostrar_vista('vista-grabacion')
}

// Muestra los botones que corresponden al estado de la grabadora: parada, grabando o en pausa
function actualizar_grabadora() {
  const estado = grabador ? grabador.state : 'inactive'
  buscar('estado-grabacion').textContent = TEXTOS_GRABADORA[estado]
  buscar('estado-grabacion').classList.toggle('grabando', estado === 'recording')
  buscar('onda-voz').classList.toggle('activa', estado === 'recording')
  mostrar(buscar('boton-iniciar'), estado === 'inactive')
  mostrar(buscar('boton-pausar'), estado === 'recording')
  mostrar(buscar('boton-reanudar'), estado === 'paused')
  mostrar(buscar('boton-finalizar'), estado !== 'inactive')
}

async function iniciar_grabacion() {
  mostrar(buscar('boton-iniciar'), false)
  mostrar_error('mensaje-error-grabacion', '')
  // El navegador pide permiso al usuario para usar el micrófono
  try {
    flujo_microfono = await navigator.mediaDevices.getUserMedia({ audio: true })
  } catch {
    actualizar_grabadora()
    return mostrar_error('mensaje-error-grabacion', 'No se pudo usar el micrófono. Revisa los permisos del navegador.')
  }

  // MediaRecorder entrega el audio en fragmentos de 1 segundo, que se guardan en memoria
  fragmentos_audio = []
  grabador = new MediaRecorder(flujo_microfono)
  grabador.ondataavailable = (evento) => fragmentos_audio.push(evento.data)
  grabador.start(1000)

  // El cronómetro solo suma mientras se está grabando: en pausa no cuenta
  segundos_grabados = 0
  temporizador_cronometro = setInterval(() => {
    if (grabador.state !== 'recording') return
    segundos_grabados++
    buscar('cronometro').textContent = formatear_duracion(segundos_grabados)
  }, 1000)
  actualizar_grabadora()
}

function pausar_grabacion() {
  grabador.pause()
  actualizar_grabadora()
}

function reanudar_grabacion() {
  grabador.resume()
  actualizar_grabadora()
}

// Para la grabación y devuelve el audio completo: todos los fragmentos unidos en un solo archivo (Blob)
function detener_grabador() {
  const tipo_audio = grabador.mimeType
  return new Promise((resolver) => {
    grabador.onstop = () => resolver(new Blob(fragmentos_audio, { type: tipo_audio }))
    grabador.stop()
  })
}

// Apaga el micrófono y el cronómetro
function detener_microfono() {
  clearInterval(temporizador_cronometro)
  if (grabador && grabador.state !== 'inactive') grabador.stop()
  if (flujo_microfono) flujo_microfono.getTracks().forEach((pista) => pista.stop())
  grabador = null
  flujo_microfono = null
}

// Es el único momento en que el audio sale del navegador: se envía al servidor junto con los PDF
async function finalizar_exposicion() {
  if (!grabador || grabador.state === 'inactive') return
  if (segundos_grabados < DURACION_MINIMA_SEGUNDOS) {
    return mostrar_error('mensaje-error-grabacion', 'La grabación es demasiado corta. Graba al menos 3 segundos.')
  }
  const archivo_audio = await detener_grabador()
  detener_microfono()
  pintar_fases(FASES[0])
  mostrar_vista('vista-procesando')

  const formulario = new FormData()
  formulario.append('titulo_exposicion', datos_nueva_sesion.titulo)
  formulario.append('nombre_ponente', datos_nueva_sesion.ponente)
  formulario.append('duracion_segundos', segundos_grabados)
  formulario.append('archivo_audio', archivo_audio, 'grabacion')
  for (const archivo of datos_nueva_sesion.archivos_pdf) formulario.append('documentos_pdf', archivo)

  try {
    const sesion = await peticion_api('POST', '/api/sesiones', formulario)
    cargar_historial()
    seguir_sesion(sesion.id)
  } catch (error) {
    mostrar_fallo(error.message)
  }
}

// Pregunta al servidor cada segundo cómo va la sesión, hasta que termina bien o con error
async function seguir_sesion(sesion_id) {
  clearTimeout(temporizador_seguimiento)
  sesion_abierta_id = sesion_id
  let sesion
  try {
    sesion = await peticion_api('GET', '/api/sesiones/' + sesion_id)
  } catch (error) {
    return mostrar_fallo(error.message)
  }
  // Si mientras llegaba la respuesta el usuario abrió otra sesión, esta respuesta ya no interesa
  if (sesion_abierta_id !== sesion_id) return

  if (sesion.estado_sesion === 'COMPLETADA') return mostrar_resultados(sesion)
  if (sesion.estado_sesion === 'ERROR') {
    const motivo = sesion.mensaje_error || 'El proceso se interrumpió antes de terminar.'
    return mostrar_fallo('La auditoría «' + sesion.titulo_exposicion + '» no se completó. ' + motivo)
  }
  pintar_fases(sesion.fase_actual)
  mostrar_vista('vista-procesando')
  temporizador_seguimiento = setTimeout(() => seguir_sesion(sesion_id), SEGUNDOS_ENTRE_CONSULTAS * 1000)
}

function dejar_de_seguir() {
  clearTimeout(temporizador_seguimiento)
  sesion_abierta_id = null
}

// Vuelve al formulario de nueva auditoría y muestra allí el mensaje
function mostrar_fallo(mensaje) {
  abrir_nueva_auditoria()
  mostrar_error('mensaje-error-datos', mensaje)
}

// Marca cada fase de la lista como hecha, actual o pendiente
function pintar_fases(fase_actual) {
  const posicion_actual = Math.max(0, FASES.indexOf(fase_actual))
  const elementos = buscar('lista-fases').children
  for (let posicion = 0; posicion < elementos.length; posicion++) {
    elementos[posicion].className = posicion < posicion_actual ? 'hecha' : posicion === posicion_actual ? 'actual' : ''
  }
}

function mostrar_resultados(sesion) {
  const afirmaciones = sesion.afirmaciones_auditadas
  const contar_color = (color) => afirmaciones.filter((afirmacion) => afirmacion.color_semaforo === color).length

  buscar('resultado-titulo').textContent = sesion.titulo_exposicion
  buscar('resultado-detalles').textContent =
    'Ponente: ' + sesion.nombre_ponente + ' · ' + formatear_fecha(sesion.fecha_creacion) +
    ' · Duración: ' + formatear_duracion(sesion.duracion_segundos)

  // Tarjetas de métricas y número de afirmaciones en cada filtro
  buscar('metrica-total').textContent = afirmaciones.length
  buscar('metrica-porcentaje').textContent = sesion.porcentaje_respaldo + ' %'
  buscar('metrica-amarillas').textContent = contar_color('AMARILLO')
  buscar('metrica-naranjas').textContent = contar_color('NARANJA')
  for (const boton of document.querySelectorAll('.filtro')) {
    const color = boton.dataset.color
    const cantidad = color === 'TODAS' ? afirmaciones.length : contar_color(color)
    boton.textContent = NOMBRES_FILTROS[color] + ' (' + cantidad + ')'
  }

  // Transcripción: cada línea llega como "[MM:SS] texto" y la marca de tiempo se pinta aparte
  const caja_transcripcion = buscar('transcripcion')
  caja_transcripcion.replaceChildren()
  for (const linea of (sesion.transcripcion_completa || '').split('\n')) {
    const fin_minuto = linea.indexOf(']')
    const parrafo = crear_elemento('p', '', linea)
    if (linea.startsWith('[') && fin_minuto > 0) {
      parrafo.replaceChildren(crear_elemento('span', 'minuto', linea.slice(1, fin_minuto)), linea.slice(fin_minuto + 1))
    }
    caja_transcripcion.append(parrafo)
  }

  const lista_documentos = buscar('lista-documentos')
  lista_documentos.replaceChildren()
  if (sesion.documentos_referencia.length === 0) {
    lista_documentos.append(crear_elemento('li', 'ayuda', 'No se aportaron documentos: se verificó solo con fuentes de internet.'))
  }
  for (const documento of sesion.documentos_referencia) {
    const detalle = documento.numero_paginas + ' pág. · ' + Math.round(documento.tamano_kb) + ' KB'
    lista_documentos.append(crear_elemento('li', '', documento.nombre_archivo + ' — ' + detalle))
  }

  const lista_tarjetas = buscar('lista-tarjetas')
  lista_tarjetas.replaceChildren(...afirmaciones.map(crear_tarjeta_afirmacion))
  if (afirmaciones.length === 0) {
    lista_tarjetas.append(crear_elemento('p', 'tarjeta ayuda', 'No se detectaron afirmaciones verificables en esta exposición.'))
  }

  aplicar_filtro('TODAS')
  mostrar_vista('vista-resultados')
  cargar_historial()
}

// Crea la tarjeta de una afirmación copiando la plantilla <template> del HTML y rellenando sus textos
function crear_tarjeta_afirmacion(afirmacion) {
  const tarjeta = buscar('plantilla-tarjeta').content.firstElementChild.cloneNode(true)
  // Escribe un texto en una parte de la tarjeta. Si no hay texto, esa parte se oculta
  const escribir = (selector, texto) => {
    tarjeta.querySelector(selector).textContent = texto
    mostrar(tarjeta.querySelector(selector), Boolean(texto))
  }

  let texto_documento = ''
  if (afirmacion.origen_fuente === 'DOCUMENTO_PDF') {
    texto_documento = 'Encontrado en ' + (afirmacion.nombre_documento_citado || 'el documento aportado')
    if (afirmacion.pagina_pdf) texto_documento += ' - Página ' + afirmacion.pagina_pdf
  }
  // El enlace se comprueba otra vez aquí, aunque el servidor ya lo haya validado
  const enlace_web = es_url_segura(afirmacion.enlace_web_url) ? afirmacion.enlace_web_url : ''

  tarjeta.dataset.color = afirmacion.color_semaforo
  escribir('.etiqueta-semaforo', ETIQUETAS_SEMAFORO[afirmacion.color_semaforo])
  escribir('.minuto', afirmacion.minuto_aproximado)
  escribir('.frase-ponente', '“' + afirmacion.frase_ponente + '”')
  escribir('.titulo-resultado', afirmacion.titulo_resultado)
  escribir('.explicacion', afirmacion.explicacion_auditoria)
  escribir('.cita', afirmacion.cita_textual)
  escribir('.fuente-documento', texto_documento)
  escribir('.fuente-web', enlace_web && 'Fuente web: ' + enlace_web)
  if (enlace_web) tarjeta.querySelector('.fuente-web').href = enlace_web
  return tarjeta
}

// Deja visibles solo las tarjetas del color elegido
function aplicar_filtro(color) {
  for (const boton of document.querySelectorAll('.filtro')) {
    boton.classList.toggle('activo', boton.dataset.color === color)
  }
  for (const tarjeta of document.querySelectorAll('.tarjeta-afirmacion')) {
    mostrar(tarjeta, color === 'TODAS' || tarjeta.dataset.color === color)
  }
}

// El acta se exporta con la impresión del navegador, que permite "Guardar como PDF"
function exportar_acta() {
  aplicar_filtro('TODAS')
  window.print()
}

// Al abrir la página: si hay un token guardado, se entra directamente sin pasar por el login
async function arrancar_aplicacion() {
  if (!localStorage.getItem(CLAVE_TOKEN)) return
  try {
    usuario_actual = await peticion_api('GET', '/api/perfil')
    mostrar_pantalla_principal()
  } catch (error) {
    mostrar_error('mensaje-error-login', error.message)
  }
}

// Se conecta cada botón y cada formulario con su función
buscar('pestana-inicio').addEventListener('click', () => cambiar_pestana(false))
buscar('pestana-registro').addEventListener('click', () => cambiar_pestana(true))
buscar('formulario-inicio').addEventListener('submit', manejar_inicio_sesion)
buscar('formulario-registro').addEventListener('submit', manejar_registro)
buscar('boton-nueva-auditoria').addEventListener('click', abrir_nueva_auditoria)
buscar('boton-cerrar-sesion').addEventListener('click', () => {
  if (confirmar_abandono_grabacion()) cerrar_sesion()
})
buscar('formulario-sesion').addEventListener('submit', manejar_formulario_sesion)
buscar('boton-iniciar').addEventListener('click', iniciar_grabacion)
buscar('boton-pausar').addEventListener('click', pausar_grabacion)
buscar('boton-reanudar').addEventListener('click', reanudar_grabacion)
buscar('boton-finalizar').addEventListener('click', finalizar_exposicion)
buscar('boton-exportar').addEventListener('click', exportar_acta)
for (const boton of document.querySelectorAll('.filtro')) {
  boton.addEventListener('click', () => aplicar_filtro(boton.dataset.color))
}
// Si se intenta cerrar la pestaña con una grabación en curso, el navegador avisa antes
window.addEventListener('beforeunload', (evento) => {
  if (grabador && grabador.state !== 'inactive') evento.preventDefault()
})

arrancar_aplicacion()
