# dev_local.py
# Levanta la API en local SIN cuenta de AWS: DynamoDB se simula en memoria
# con moto y se carga la demo completa.
#
#   python dev_local.py        -> http://localhost:8000  (docs en /docs)
#
# Los datos viven mientras corre el proceso.

import os

os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")
os.environ.setdefault("AWS_ACCESS_KEY_ID", "local")
os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "local")

from moto import mock_aws  # noqa: E402

if __name__ == "__main__":
    import uvicorn

    with mock_aws():
        import db
        import demo

        db.crear_tabla_si_falta()
        print("Demo cargada:", demo.reiniciar_demo())
        for cuenta in demo.CUENTAS_DEMO:
            print(f"  {cuenta['rol']:<15} {cuenta['email']:<20} {cuenta['password']}")

        from main import app

        uvicorn.run(app, host="127.0.0.1", port=8000)
