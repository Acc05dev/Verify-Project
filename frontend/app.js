// Seguridad: todo texto que llega del servidor se pinta con textContent, nunca con innerHTML (evita XSS)

const CLAVE_TOKEN = 'token_verify'

// Estado de la aplicación: quién ha iniciado sesión y qué se está haciendo en este momento
let usuario_actual = null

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

// Todas las llamadas al servidor pasan por aquí: añade el token y convierte los errores en mensajes
async function peticion_api(metodo, ruta, cuerpo) {
  const opciones = { method: metodo, headers: {} }
  const token = localStorage.getItem(CLAVE_TOKEN)
  if (token) opciones.headers['Authorization'] = 'Bearer ' + token

  if (cuerpo) {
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
}

function cerrar_sesion() {
  localStorage.removeItem(CLAVE_TOKEN)
  usuario_actual = null
  mostrar(buscar('pantalla-principal'), false)
  mostrar(buscar('pantalla-login'), true)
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
buscar('boton-cerrar-sesion').addEventListener('click', cerrar_sesion)

arrancar_aplicacion()
