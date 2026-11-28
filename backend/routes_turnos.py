# routes_turnos.py
# Servicios y turnos (autoservicio del alumno).
#
# Todos exigen sesión iniciada. El dueño del turno sale SIEMPRE del token,
# nunca del cuerpo de la petición: nadie puede sacar turnos a nombre de otra
# persona aunque manipule el JSON.

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

import config
import repositorio
from limitador import limite
from seguridad import solo_administrativo, usuario_actual
from tiempo import a_texto, fecha_peru, ahora, inicio_dia_peru

router = APIRouter(tags=["Turnos"])

DEMO_BLOQUEADO = "Deshabilitado en la demo pública (los datos se reinician cada día)."


class ServicioCrear(BaseModel):
    nombre: str = Field(min_length=3, max_length=100)
    prefijo: str = Field(min_length=1, max_length=5)
    descripcion: str = Field(default="", max_length=255)
    ventanilla: str = Field(default="", max_length=50)
    activo: bool = True


class TurnoCrear(BaseModel):
    servicio_id: str = Field(min_length=1, max_length=40)


# ---------------------------------------------------------------------------
# Serialización
# ---------------------------------------------------------------------------

def _servicio_publico(s: dict, en_espera: int) -> dict:
    return {
        "id": s["id"],
        "prefijo": s["prefijo"],
        "nombre": s["nombre"],
        "descripcion": s.get("descripcion", ""),
        "ventanilla": s.get("ventanilla") or "Por asignar",
        "enEspera": en_espera,
        "minPorAtencion": round(repositorio.minutos_promedio(s)),
    }


def _turno_en_lista(t: dict) -> dict:
    return {
        "id": t["id"],
        "numero": t["numero"],
        "estado": t["estado"],
        "servicio": t["servicio"],
        "solicitante": t["solicitante"],
        "emitido": t["creado_en"],
    }


def datos_turno(turno: dict, activos: list[dict]) -> dict:
    """Un turno con todo lo que la pantalla del alumno necesita mostrar.
    posicion: 1 = el siguiente en ser llamado; 0 = ya fue llamado."""
    if turno["estado"] == "llamado":
        posicion = 0
    else:
        delante = sum(
            1 for t in activos if t["estado"] == "encola" and t["creado_en"] < turno["creado_en"]
        )
        posicion = delante + 1
    servicio = repositorio.obtener_servicio(turno["servicio_id"]) or {}
    return {
        "id": turno["id"],
        "numero": turno["numero"],
        "estado": turno["estado"],
        "servicio": turno["servicio"],
        "ventanilla": turno.get("ventanilla_atencion") or servicio.get("ventanilla") or "Por asignar",
        "posicion": posicion,
        "esperaMin": max(1, round(posicion * repositorio.minutos_promedio(servicio))),
        "emitido": turno["creado_en"],
    }


def _servicios_con_espera(activos: list[dict]) -> list[dict]:
    en_espera: dict[str, int] = {}
    for t in activos:
        if t["estado"] == "encola":
            en_espera[t["servicio_id"]] = en_espera.get(t["servicio_id"], 0) + 1
    return [_servicio_publico(s, en_espera.get(s["id"], 0)) for s in repositorio.listar_servicios()]


# ===========================================================================
# SERVICIOS
# ===========================================================================

@router.get("/servicios")
def listar_servicios(_usuario: dict = Depends(usuario_actual)):
    """Servicios activos con su cola actual y espera estimada."""
    return _servicios_con_espera(repositorio.turnos_activos())


@router.post("/servicios", status_code=201)
def crear_servicio(
    request: Request,
    datos: ServicioCrear,
    _admin: dict = Depends(solo_administrativo),
):
    """Crea un servicio nuevo (solo administrativos)."""
    if config.MODO_DEMO:
        raise HTTPException(status_code=403, detail=DEMO_BLOQUEADO)
    nuevo = repositorio.crear_servicio(
        nombre=datos.nombre.strip(),
        prefijo=datos.prefijo.strip().upper(),
        descripcion=datos.descripcion.strip(),
        ventanilla=datos.ventanilla.strip(),
        activo=datos.activo,
    )
    request.state.audit_detalle = f"Servicio '{nuevo['nombre']}' (prefijo {nuevo['prefijo']})"
    return {"id": nuevo["id"], "nombre": nuevo["nombre"], "prefijo": nuevo["prefijo"]}


# ===========================================================================
# TURNOS
# ===========================================================================

@router.post("/turnos", status_code=201, dependencies=[Depends(limite("turnos", 10))])
def crear_turno(
    request: Request,
    datos: TurnoCrear,
    usuario: dict = Depends(usuario_actual),
):
    """Saca un turno para el usuario de la sesión.

    Regla anti-abuso: una persona solo puede tener UN turno activo a la vez
    (en cola o llamado).
    """
    servicio = repositorio.obtener_servicio(datos.servicio_id)
    if servicio is None or not servicio.get("activo", True):
        raise HTTPException(status_code=404, detail="Ese servicio no existe o no está activo")

    try:
        turno = repositorio.crear_turno(usuario, servicio, fecha_peru(ahora()))
    except repositorio.TurnoActivoExistente as e:
        raise HTTPException(
            status_code=409,
            detail=f"Ya tienes el turno {e.turno['numero']} activo. Espera a que sea atendido.",
        ) from e

    request.state.audit_turno = turno["numero"]
    request.state.audit_detalle = f"{servicio['nombre']} · {usuario['nombre']}"
    return datos_turno(turno, repositorio.turnos_activos())


@router.get("/turnos")
def listar_turnos(estado: str | None = None, _usuario: dict = Depends(usuario_actual)):
    """Turnos de hoy. Filtra por estado, admite lista: ?estado=encola,llamado"""
    estados = {e.strip() for e in estado.split(",") if e.strip()} if estado else None

    if estados and estados <= set(repositorio.ESTADOS_ACTIVOS):
        turnos = repositorio.turnos_activos()  # índice chico, sin historial
    else:
        turnos = repositorio.turnos_desde(a_texto(inicio_dia_peru(0)))
    if estados:
        turnos = [t for t in turnos if t["estado"] in estados]
    return [_turno_en_lista(t) for t in turnos[:100]]


@router.get("/turnos/mio")
def mi_turno(usuario: dict = Depends(usuario_actual)):
    """El turno activo del usuario de la sesión (o null). Permite recuperar
    el ticket aunque se recargue la página."""
    turno = repositorio.turno_activo_de(usuario["id"])
    if turno is None:
        return None
    return datos_turno(turno, repositorio.turnos_activos())


@router.get("/turnos/panel")
def panel_alumno(usuario: dict = Depends(usuario_actual)):
    """Todo lo que la pantalla Turnos necesita en UNA llamada (servicios,
    cola en vivo y el turno propio). La pantalla se refresca sola, así que
    una llamada en vez de tres reduce a un tercio las invocaciones."""
    activos = repositorio.turnos_activos()
    turno = repositorio.turno_activo_de(usuario["id"])
    return {
        "servicios": _servicios_con_espera(activos),
        "cola": [_turno_en_lista(t) for t in activos[:100]],
        "mio": datos_turno(turno, activos) if turno else None,
    }
