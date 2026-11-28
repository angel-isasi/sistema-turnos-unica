# config.py
# Variables de entorno del backend, leídas en un solo lugar.
#
#   TABLA              nombre de la tabla DynamoDB (default: turnos-unica)
#   DYNAMODB_ENDPOINT  URL alternativa de DynamoDB (solo pruebas/desarrollo)
#   JWT_SECRET         clave para firmar tokens (obligatoria en producción)
#   CORS_ORIGINS       orígenes permitidos, separados por coma
#   ENTORNO            "desarrollo" (default) o "produccion"
#   MODO_DEMO          "true" en la demo pública: bloquea crear cuentas y
#                      servicios, y rellena la cola si se queda vacía

import os

from dotenv import load_dotenv

load_dotenv()

TABLA = os.getenv("TABLA", "turnos-unica")
DYNAMODB_ENDPOINT = os.getenv("DYNAMODB_ENDPOINT") or None

EN_PRODUCCION = os.getenv("ENTORNO", "desarrollo") == "produccion"

JWT_SECRET = os.getenv("JWT_SECRET", "")
if not JWT_SECRET:
    if EN_PRODUCCION:
        raise RuntimeError("JWT_SECRET es obligatoria en producción")
    JWT_SECRET = "solo-para-desarrollo-local-no-usar-en-produccion"

CORS_ORIGINS = [
    origen.strip()
    for origen in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",")
    if origen.strip()
]

MODO_DEMO = os.getenv("MODO_DEMO", "false").lower() == "true"
