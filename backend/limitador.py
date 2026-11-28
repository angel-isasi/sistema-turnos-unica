# limitador.py
# Límite de peticiones por IP (rate limiting).
#
# En Lambda cada petición puede caer en una instancia distinta, así que un
# contador en memoria no sirve: el contador vive en DynamoDB (ventana fija
# de un minuto, con TTL para que se borre solo).
#
# Uso en una ruta:   _: None = Depends(limite("login", 5))

from fastapi import HTTPException, Request

import repositorio


def ip_cliente(request: Request) -> str:
    return request.client.host if request.client else "desconocida"


def limite(nombre: str, por_minuto: int):
    def dependencia(request: Request):
        clave = f"{nombre}#{ip_cliente(request)}"
        if not repositorio.consumir_cupo(clave, por_minuto):
            raise HTTPException(
                status_code=429,
                detail="Demasiados intentos. Espera un minuto y vuelve a probar.",
            )

    return dependencia
