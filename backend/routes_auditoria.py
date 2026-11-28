# routes_auditoria.py
# Consulta del registro de auditoría — solo administrativos.
# Las filas las escribe auditoria_automatica.py; aquí solo se leen.

from fastapi import APIRouter, Depends, Query

import repositorio
from seguridad import solo_administrativo

router = APIRouter(prefix="/auditoria", tags=["Auditoría"])


@router.get("")
def listar_auditoria(
    accion: str | None = None,
    limite: int = Query(default=200, ge=1, le=500),
    _admin: dict = Depends(solo_administrativo),
):
    return [
        {
            "id": a["id"],
            "fecha": a["fecha"],
            "usuario": a.get("usuario_nombre") or "—",
            "accion": a["accion"],
            "turno": a.get("turno_numero") or "—",
            "detalle": a.get("detalle", ""),
            "resultado": a["resultado"],
        }
        for a in repositorio.listar_auditoria(accion, limite)
    ]
