# seguridad.py
# Autenticación y autorización:
#   - hash de contraseñas con bcrypt (nunca se guarda texto plano)
#   - creación y validación de JWT (el token lleva el rol adentro)
#   - dependencias reutilizables para proteger endpoints por rol
#
# La validación de rol vive AQUÍ, en el backend. Ocultar un enlace en el
# frontend es solo estética: cualquiera puede copiar el token desde DevTools
# y llamar la API con curl. Estas dependencias son la protección real.

from datetime import timedelta

import bcrypt
import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

import config
import repositorio
from tiempo import ahora

JWT_ALGORITMO = "HS256"
TOKEN_HORAS = 8  # una jornada; no hay tokens eternos

ROL_ALUMNO = "alumno"
ROL_ADMINISTRATIVO = "administrativo"

# auto_error=False para responder con un mensaje claro en español.
esquema_bearer = HTTPBearer(auto_error=False)


def hashear_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verificar_password(password: str, hash_guardado: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), hash_guardado.encode())
    except ValueError:
        # No es un hash bcrypt válido (p. ej. cuentas de ejemplo sin
        # contraseña): se trata como contraseña incorrecta.
        return False


def crear_token(usuario: dict) -> str:
    momento = ahora()
    return jwt.encode(
        {
            "sub": usuario["id"],
            "nombre": usuario["nombre"],
            "rol": usuario["rol"],
            "iat": momento,
            "exp": momento + timedelta(hours=TOKEN_HORAS),
        },
        config.JWT_SECRET,
        algorithm=JWT_ALGORITMO,
    )


def decodificar_token(token: str) -> dict | None:
    """Contenido del token, o None si es inválido o expiró."""
    try:
        return jwt.decode(token, config.JWT_SECRET, algorithms=[JWT_ALGORITMO])
    except jwt.InvalidTokenError:
        return None


def usuario_actual(
    credenciales: HTTPAuthorizationCredentials | None = Depends(esquema_bearer),
) -> dict:
    """Dependencia: exige un token válido y devuelve el usuario guardado."""
    if credenciales is None:
        raise HTTPException(status_code=401, detail="Falta el token de sesión")

    datos = decodificar_token(credenciales.credentials)
    if datos is None:
        raise HTTPException(status_code=401, detail="Sesión inválida o expirada")

    usuario = repositorio.obtener_usuario(datos["sub"])
    if usuario is None:
        raise HTTPException(status_code=401, detail="Sesión inválida o expirada")
    return usuario


def solo_administrativo(usuario: dict = Depends(usuario_actual)) -> dict:
    """Dependencia: sesión válida Y rol administrativo."""
    if usuario["rol"] != ROL_ADMINISTRATIVO:
        raise HTTPException(status_code=403, detail="No tienes permiso para esta operación")
    return usuario
