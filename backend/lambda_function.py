# lambda_function.py
# Entrada de AWS Lambda.
#
#   - Peticiones HTTP (Function URL): Mangum las traduce a ASGI para FastAPI.
#   - {"accion": "reiniciar-demo"}: lo envía la regla diaria de EventBridge.
#     Un visitante no puede mandarlo: por la URL solo llegan eventos HTTP,
#     y su cuerpo viaja dentro de event["body"], nunca en la raíz.

import logging

from mangum import Mangum

import demo
from main import app

logging.getLogger().setLevel(logging.INFO)

_http = Mangum(app, lifespan="off")


def handler(event, context):
    if isinstance(event, dict) and event.get("accion") == "reiniciar-demo":
        resultado = demo.reiniciar_demo()
        logging.info("Demo reiniciada: %s", resultado)
        return resultado
    return _http(event, context)
