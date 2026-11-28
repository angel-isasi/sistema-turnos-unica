# auditoria_automatica.py
# Auditoría automática: UN SOLO punto que registra todas las acciones.
#
# En vez de escribir a mano una fila de auditoría dentro de cada endpoint
# (fácil de olvidar y repetitivo), este middleware observa cada petición:
# si coincide con el mapa de acciones, guarda quién la hizo, desde qué IP y
# si terminó bien o mal. También quedan registrados los intentos de login
# fallidos y las peticiones bloqueadas por el rate limit.
#
# Los endpoints solo aportan contexto opcional vía request.state:
#   audit_turno    -> número de turno afectado ("M-031")
#   audit_detalle  -> texto legible ("Llamado a Ventanilla 3")
#   audit_usuario  -> usuario (solo login, que todavía no tiene token)

import logging

from fastapi import Request

import repositorio
from limitador import ip_cliente
from seguridad import decodificar_token

# (método, ruta) -> nombre de la acción
ACCIONES_AUDITADAS = {
    ("POST", "/auth/login"): "SESION_INICIADA",
    ("POST", "/turnos"): "TURNO_CREADO",
    ("POST", "/atencion/llamar-siguiente"): "TURNO_LLAMADO",
    ("POST", "/atencion/atender"): "TURNO_ATENDIDO",
    ("POST", "/atencion/no-presentado"): "TURNO_CANCELADO",
    ("POST", "/usuarios"): "USUARIO_CREADO",
    ("POST", "/servicios"): "SERVICIO_CREADO",
}

log = logging.getLogger(__name__)


async def middleware_auditoria(request: Request, call_next):
    accion = ACCIONES_AUDITADAS.get((request.method, request.url.path))
    if accion is None:
        return await call_next(request)

    respuesta = await call_next(request)

    # ¿Quién fue? El login lo deja en request.state; el resto de endpoints
    # lleva el usuario dentro de su token.
    usuario = getattr(request.state, "audit_usuario", None)
    usuario_id = usuario["id"] if usuario else None
    usuario_nombre = usuario["nombre"] if usuario else None
    if usuario is None:
        autorizacion = request.headers.get("authorization", "")
        if autorizacion.lower().startswith("bearer "):
            datos = decodificar_token(autorizacion[7:])
            if datos is not None:
                usuario_id, usuario_nombre = datos["sub"], datos.get("nombre")

    detalle = getattr(request.state, "audit_detalle", None)
    if detalle is None and respuesta.status_code >= 400:
        detalle = f"Rechazado con código {respuesta.status_code}"

    try:
        repositorio.registrar_auditoria(
            accion=accion,
            resultado="ok" if respuesta.status_code < 400 else "error",
            usuario_id=usuario_id,
            usuario_nombre=usuario_nombre,
            ip_host=ip_cliente(request),
            turno_numero=getattr(request.state, "audit_turno", None),
            detalle=detalle,
        )
    except Exception:  # la auditoría nunca debe tumbar la respuesta
        log.exception("No se pudo registrar la auditoría de %s", accion)

    return respuesta
