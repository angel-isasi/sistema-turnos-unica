# Configuración común de las pruebas.
# DynamoDB se simula en memoria con moto: no se toca ninguna cuenta de AWS.
import os

os.environ.update(
    AWS_DEFAULT_REGION="us-east-1",
    AWS_ACCESS_KEY_ID="pruebas",
    AWS_SECRET_ACCESS_KEY="pruebas",
    TABLA="turnos-pruebas",
    ENTORNO="desarrollo",
    MODO_DEMO="false",
    JWT_SECRET="secreto-solo-para-pruebas-con-32-bytes-o-mas",
    CORS_ORIGINS="http://localhost:5173",
)
os.environ.pop("DYNAMODB_ENDPOINT", None)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from moto import mock_aws  # noqa: E402

import db  # noqa: E402
import repositorio  # noqa: E402
from seguridad import hashear_password  # noqa: E402

PASSWORD = "clave-segura-123"
_HASH = hashear_password(PASSWORD)  # una vez: bcrypt es lento a propósito

SERVICIOS = [
    {"id": "constancia", "prefijo": "C", "nombre": "Constancia de estudios", "ventanilla": "Ventanilla 1"},
    {"id": "pagos", "prefijo": "P", "nombre": "Pagos y aranceles", "ventanilla": "Caja 1"},
]


@pytest.fixture
def aws():
    with mock_aws():
        db.reiniciar_conexion()
        db.crear_tabla_si_falta()
        yield
    db.reiniciar_conexion()


@pytest.fixture
def datos(aws):
    """Dos alumnos, dos administrativos y dos servicios."""
    usuarios = {
        "alumno": repositorio.crear_usuario("Ana Alumna", "ana@test.pe", _HASH, "alumno"),
        "alumno2": repositorio.crear_usuario("Beto Alumno", "beto@test.pe", _HASH, "alumno"),
        "admin": repositorio.crear_usuario("Olga Operadora", "olga@test.pe", _HASH, "administrativo"),
        "admin2": repositorio.crear_usuario("Raúl Operador", "raul@test.pe", _HASH, "administrativo"),
    }
    for orden, s in enumerate(SERVICIOS, 1):
        db.tabla().put_item(Item={
            "pk": "SERVICIO", "sk": s["id"], **s, "descripcion": "", "activo": True,
            "orden": orden, "atenciones_n": 0, "atenciones_seg": 0,
        })
    return usuarios


@pytest.fixture
def cliente(datos):
    from main import app

    return TestClient(app)


def login(cliente, email, password=PASSWORD):
    return cliente.post("/auth/login", json={"email": email, "password": password})


@pytest.fixture
def como(cliente, datos):
    """como("alumno") -> headers con un token válido de esa cuenta.
    Se firma directo (sin pasar por /auth/login) para no gastar el cupo
    del rate limit de login, que tiene sus propias pruebas."""
    from seguridad import crear_token

    def _headers(quien):
        return {"Authorization": f"Bearer {crear_token(datos[quien])}"}

    return _headers
