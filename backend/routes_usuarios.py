# routes_usuarios.py
# Gestión de cuentas — SOLO para el rol administrativo.
#
# En lugar de un registro público, las cuentas nuevas se crean desde aquí,
# ya autenticado como administrativo. En la demo pública la creación está
# bloqueada para que nadie llene el sistema de cuentas.

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

import config
import repositorio
from routes_turnos import DEMO_BLOQUEADO
from seguridad import ROL_ADMINISTRATIVO, ROL_ALUMNO, hashear_password, solo_administrativo

router = APIRouter(prefix="/usuarios", tags=["Usuarios"])


class UsuarioCrear(BaseModel):
    nombre: str = Field(min_length=3, max_length=100)
    email: str = Field(max_length=100, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    # bcrypt admite máximo 72 bytes; 8 como mínimo razonable.
    password: str = Field(min_length=8, max_length=72)
    rol: str


@router.get("")
def listar_usuarios(_admin: dict = Depends(solo_administrativo)):
    return [
        {
            "id": u["id"],
            "nombre": u["nombre"],
            "email": u["email"],
            "rol": u["rol"],
            "creado_en": u["creado_en"],
        }
        for u in repositorio.listar_usuarios()
    ]


@router.post("", status_code=201)
def crear_usuario(
    request: Request,
    datos: UsuarioCrear,
    _admin: dict = Depends(solo_administrativo),
):
    if config.MODO_DEMO:
        raise HTTPException(status_code=403, detail=DEMO_BLOQUEADO)
    if datos.rol not in (ROL_ALUMNO, ROL_ADMINISTRATIVO):
        raise HTTPException(
            status_code=422,
            detail=f"Rol inválido: usa '{ROL_ALUMNO}' o '{ROL_ADMINISTRATIVO}'",
        )

    try:
        nuevo = repositorio.crear_usuario(
            nombre=datos.nombre.strip(),
            email=datos.email.strip().lower(),
            password_hash=hashear_password(datos.password),
            rol=datos.rol,
        )
    except repositorio.CorreoDuplicado as e:
        raise HTTPException(status_code=409, detail="Ya existe un usuario con ese correo") from e

    request.state.audit_detalle = f"{nuevo['email']} · rol {nuevo['rol']}"
    return {"id": nuevo["id"], "nombre": nuevo["nombre"], "email": nuevo["email"], "rol": nuevo["rol"]}
