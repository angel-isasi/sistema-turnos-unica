# main.py
# Punto de entrada de la API. Une rutas, auditoría y CORS.
# En AWS lo ejecuta lambda_function.py; en local, uvicorn (ver dev_local.py).

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

import config
import routes_atencion
import routes_auditoria
import routes_auth
import routes_reportes
import routes_turnos
import routes_usuarios
from auditoria_automatica import middleware_auditoria

app = FastAPI(
    title="Sistema de Turnos UNICA",
    # En producción /docs y /openapi.json se apagan: el catálogo de
    # endpoints no se sirve en bandeja.
    docs_url=None if config.EN_PRODUCCION else "/docs",
    redoc_url=None,
    openapi_url=None if config.EN_PRODUCCION else "/openapi.json",
)

# El de CORS se agrega al final para quedar en la capa más externa y
# responder los preflight (OPTIONS) antes que todo lo demás. Nunca "*".
app.middleware("http")(middleware_auditoria)
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_methods=["GET", "POST"],
    allow_headers=["authorization", "content-type"],
    max_age=86400,
)

app.include_router(routes_auth.router)
app.include_router(routes_usuarios.router)
app.include_router(routes_turnos.router)
app.include_router(routes_atencion.router)
app.include_router(routes_reportes.router)
app.include_router(routes_auditoria.router)


@app.get("/")
def inicio():
    """Salud del servicio. El frontend lo llama al abrir el login para
    "despertar" la Lambda mientras el usuario escribe."""
    return {"estado": "ok", "demo": config.MODO_DEMO}
