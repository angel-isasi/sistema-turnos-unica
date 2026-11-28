# routes_atencion.py
# Módulo de ventanilla (back-office). TODOS los endpoints exigen rol
# administrativo, validado en el backend (no solo escondido en el menú).
#
# Flujo: llamar-siguiente (encola -> llamado)
#        atender          (llamado -> atendido)
#        no-presentado    (llamado -> cancelado)

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

import config
import demo
import repositorio
from seguridad import solo_administrativo
from tiempo import a_texto, inicio_dia_peru, segundos_entre

router = APIRouter(prefix="/atencion", tags=["Atención"])


class LlamarSiguiente(BaseModel):
    ventanilla: int = Field(ge=1, le=99)


def _en_ventanilla(turno: dict) -> dict:
    return {
        "turnoId": turno["id"],
        "numero": turno["numero"],
        "servicio": turno["servicio"],
        "solicitante": turno["solicitante"],
        "emitido": turno["creado_en"],
        "llamadoEn": turno["llamado_en"],
        "ventanilla": turno.get("ventanilla_atencion", "Ventanilla"),
    }


@router.get("/estado")
def estado_ventanilla(operador: dict = Depends(solo_administrativo)):
    """Todo lo que la pantalla de Atención necesita en una sola llamada:
    el turno en ventanilla, la cola de espera y el historial de hoy."""
    if config.MODO_DEMO:
        # En la demo pública la cola nunca se queda vacía para quien llega.
        demo.rellenar_cola_si_hace_falta()

    abierta = repositorio.atencion_abierta(operador["id"])
    cola = [t for t in repositorio.turnos_activos() if t["estado"] == "encola"]
    cerrados_hoy = [
        t for t in repositorio.turnos_desde(a_texto(inicio_dia_peru(0))) if t.get("cerrado_en")
    ]
    cerrados_hoy.sort(key=lambda t: t["cerrado_en"], reverse=True)

    return {
        "actual": _en_ventanilla(abierta) if abierta else None,
        "cola": [
            {
                "id": t["id"],
                "numero": t["numero"],
                "servicio": t["servicio"],
                "solicitante": t["solicitante"],
                "emitido": t["creado_en"],
            }
            for t in cola[:50]
        ],
        "historial": [
            {
                "id": t["id"],
                "numero": t["numero"],
                "servicio": t["servicio"],
                "solicitante": t["solicitante"],
                "estado": t["estado"],
                "emitido": t["creado_en"],
                "cerrado": t["cerrado_en"],
            }
            for t in cerrados_hoy[:20]
        ],
    }


@router.post("/llamar-siguiente")
def llamar_siguiente(
    request: Request,
    datos: LlamarSiguiente,
    operador: dict = Depends(solo_administrativo),
):
    """Toma el turno más antiguo de la cola y lo pasa a ventanilla."""
    try:
        turno = repositorio.llamar_siguiente(operador, datos.ventanilla)
    except repositorio.AtencionAbierta as e:
        raise HTTPException(
            status_code=409,
            detail=f"Ya estás atendiendo el turno {e.turno['numero']}. Ciérralo primero.",
        ) from e
    except repositorio.ColaVacia as e:
        raise HTTPException(status_code=409, detail="No hay turnos en espera") from e
    except repositorio.TurnoTomado as e:
        raise HTTPException(
            status_code=409, detail="Otro operador tomó ese turno; intenta de nuevo"
        ) from e

    request.state.audit_turno = turno["numero"]
    request.state.audit_detalle = f"Llamado a Ventanilla {datos.ventanilla}"
    return _en_ventanilla(turno)


def _cerrar(request: Request, operador: dict, estado_final: str, detalle: str) -> dict:
    try:
        turno = repositorio.cerrar_atencion(operador, estado_final)
    except repositorio.SinAtencion as e:
        raise HTTPException(status_code=409, detail="No tienes ningún turno en ventanilla") from e

    minutos = max(1, round(segundos_entre(turno["llamado_en"], turno["cerrado_en"]) / 60))
    request.state.audit_turno = turno["numero"]
    request.state.audit_detalle = f"{detalle} en {minutos} min · {turno['ventanilla_atencion']}"
    return {"numero": turno["numero"], "estado": estado_final}


@router.post("/atender")
def marcar_atendido(request: Request, operador: dict = Depends(solo_administrativo)):
    return _cerrar(request, operador, "atendido", "Atención cerrada")


@router.post("/no-presentado")
def no_presentado(request: Request, operador: dict = Depends(solo_administrativo)):
    return _cerrar(request, operador, "cancelado", "No se presentó")
