// Cliente HTTP del frontend. Todas las llamadas al backend pasan por aquí:
// agrega el token de sesión, convierte errores HTTP en mensajes legibles y
// avisa al contexto de sesión cuando el token expiró (401).
//
// El backend corre en AWS Lambda: si nadie lo usó en un rato, la primera
// petición tarda unos segundos más mientras la función arranca. Cuando una
// petición se demora, el cliente avisa (ver AvisoServidor.jsx) para que la
// pantalla diga "despertando el servidor…" en vez de parecer colgada, y
// reintenta solo si la conexión falla.
//
// La URL del backend viene de VITE_API_URL (variable del proyecto en Vercel).

const API_URL = import.meta.env.VITE_API_URL ?? "http://localhost:8000"

const AVISO_LENTO_MS = 2500
const REINTENTOS = 2

export class ApiError extends Error {
  constructor(mensaje, codigo) {
    super(mensaje)
    this.codigo = codigo
  }
}

// El AuthContext registra aquí qué hacer cuando una llamada devuelve 401
// (cerrar la sesión). Se hace por callback para no importar React aquí.
let manejarSesionExpirada = null
export function alExpirarSesion(fn) {
  manejarSesionExpirada = fn
}

// Peticiones lentas en curso. Los suscriptores reciben true mientras haya
// al menos una que ya pasó AVISO_LENTO_MS.
let lentas = 0
const suscriptores = new Set()
function cambiarLentas(delta) {
  lentas += delta
  suscriptores.forEach((fn) => fn(lentas > 0))
}
export function alCambiarServidorLento(fn) {
  suscriptores.add(fn)
  return () => suscriptores.delete(fn)
}

const esperar = (ms) => new Promise((r) => setTimeout(r, ms))

// Solo se reintentan lecturas (GET): repetir un POST podría duplicar acciones.
async function pedir(url, opciones) {
  const reintentos = opciones.method === "GET" ? REINTENTOS : 0
  for (let intento = 0; ; intento++) {
    try {
      return await fetch(url, opciones)
    } catch (err) {
      if (intento >= reintentos) throw err
      await esperar(1500 * (intento + 1))
    }
  }
}

export async function api(ruta, { metodo = "GET", cuerpo } = {}) {
  const token = localStorage.getItem("token")

  let marcada = false
  const temporizador = setTimeout(() => {
    marcada = true
    cambiarLentas(+1)
  }, AVISO_LENTO_MS)

  let respuesta
  try {
    respuesta = await pedir(API_URL + ruta, {
      method: metodo,
      headers: {
        "Content-Type": "application/json",
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: cuerpo !== undefined ? JSON.stringify(cuerpo) : undefined,
    })
  } catch {
    throw new ApiError("No se pudo conectar con el servidor. Revisa tu conexión.", 0)
  } finally {
    clearTimeout(temporizador)
    if (marcada) cambiarLentas(-1)
  }

  let datos = null
  try {
    datos = await respuesta.json()
  } catch {
    // respuesta sin cuerpo JSON: se queda en null
  }

  if (!respuesta.ok) {
    // Token vencido o inválido en una ruta protegida: se cierra la sesión.
    if (respuesta.status === 401 && token && manejarSesionExpirada) {
      manejarSesionExpirada()
    }
    let mensaje
    if (typeof datos?.detail === "string") {
      mensaje = datos.detail
    } else if (respuesta.status === 429) {
      // Sin "detail": lo frenó AWS (protección de costos), no la API.
      mensaje = "El servidor está recibiendo demasiadas peticiones. Prueba en unos minutos."
    } else if (Array.isArray(datos?.detail) && datos.detail[0]?.msg) {
      mensaje = datos.detail[0].msg // error de validación de FastAPI
    } else {
      mensaje = "Ocurrió un error inesperado. Intenta de nuevo."
    }
    throw new ApiError(mensaje, respuesta.status)
  }

  return datos
}
