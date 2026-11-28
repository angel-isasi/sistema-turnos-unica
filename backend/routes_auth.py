# routes_auth.py
# Login del sistema. No hay registro público a propósito: las cuentas se
# crean desde el panel de usuarios (solo administrativos).

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

import repositorio
from limitador import limite
from seguridad import crear_token, usuario_actual, verificar_password

router = APIRouter(prefix="/auth", tags=["Autenticación"])


class CredencialesLogin(BaseModel):
    email: str = Field(max_length=100)
    password: str = Field(max_length=72)


def usuario_publico(u: dict) -> dict:
    """Los datos del usuario que sí pueden viajar al frontend (sin password)."""
    return {"id": u["id"], "nombre": u["nombre"], "email": u["email"], "rol": u["rol"]}


@router.post("/login", dependencies=[Depends(limite("login", 5))])  # frena fuerza bruta
def login(request: Request, credenciales: CredencialesLogin):
    usuario = repositorio.usuario_por_email(credenciales.email.strip().lower())

    # Mensaje genérico a propósito: nunca se revela si el correo existe.
    if usuario is None or not verificar_password(credenciales.password, usuario["password"]):
        raise HTTPException(status_code=401, detail="Usuario o contraseña incorrectos")

    request.state.audit_usuario = usuario
    request.state.audit_detalle = f"Ingreso al sistema · rol {usuario['rol']}"

    return {"token": crear_token(usuario), "usuario": usuario_publico(usuario)}


@router.get("/yo")
def yo(usuario: dict = Depends(usuario_actual)):
    """El usuario de la sesión actual. El frontend lo usa para restaurar la
    sesión al recargar la página."""
    return usuario_publico(usuario)
