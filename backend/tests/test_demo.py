import json

import pytest
from fastapi.testclient import TestClient

import config
import demo
import repositorio
from seguridad import crear_token
from tests.conftest import login


@pytest.fixture
def modo_demo(monkeypatch):
    monkeypatch.setattr(config, "MODO_DEMO", True)


def _app():
    from main import app

    return TestClient(app)


def test_demo_bloquea_crear_cuentas_y_servicios(cliente, como, modo_demo):
    admin = como("admin")
    r = cliente.post("/usuarios", headers=admin, json={
        "nombre": "Spam", "email": "spam@test.pe", "password": "12345678", "rol": "alumno"})
    assert r.status_code == 403
    r = cliente.post("/servicios", headers=admin, json={"nombre": "Spam", "prefijo": "S"})
    assert r.status_code == 403


def test_reiniciar_demo_genera_datos_realistas(aws):
    resumen = demo.reiniciar_demo(semilla=7)
    assert resumen["turnos"] > 50
    assert len(repositorio.listar_servicios()) == 5
    en_cola = [t for t in repositorio.turnos_activos() if t["estado"] == "encola"]
    assert len(en_cola) == 4


def test_cuentas_demo_entran_y_las_de_ejemplo_no(aws):
    demo.reiniciar_demo(semilla=1)
    cliente = _app()
    for cuenta in demo.CUENTAS_DEMO:
        r = login(cliente, cuenta["email"], cuenta["password"])
        assert r.status_code == 200
        assert r.json()["usuario"]["rol"] == cuenta["rol"]
    assert login(cliente, "maria.01@demo.test", "!cuenta-de-ejemplo-sin-acceso").status_code == 401


def test_reiniciar_borra_lo_que_hicieron_los_visitantes(aws):
    demo.reiniciar_demo(semilla=1)
    repositorio.crear_usuario("Visitante", "visita@test.pe", "x", "alumno")
    demo.reiniciar_demo(semilla=1)
    assert repositorio.usuario_por_email("visita@test.pe") is None
    assert len(repositorio.listar_usuarios()) == len(demo.CUENTAS_DEMO) + len(demo.ALUMNOS_EJEMPLO)


def test_reportes_del_mes_con_historial(aws):
    demo.reiniciar_demo(semilla=3)
    admin = repositorio.usuario_por_email("admin@demo.test")
    r = _app().get("/reportes/resumen?rango=mes",
                   headers={"Authorization": f"Bearer {crear_token(admin)}"}).json()
    assert r["atendidos"] > 0
    assert r["esperaPromedioMin"] > 0
    assert len(r["porServicio"]) == 5


def test_la_cola_se_rellena_al_final(cliente, como, modo_demo):
    demo_alumnos = demo._alumnos_ejemplo()[:3]
    for alumno in demo_alumnos:  # las cuentas de ejemplo existen en la demo real
        repositorio.crear_usuario(alumno["nombre"], alumno["email"], "!", "alumno", alumno["id"])
    cliente.post("/turnos", json={"servicio_id": "constancia"}, headers=como("alumno"))

    cola = cliente.get("/atencion/estado", headers=como("admin")).json()["cola"]
    assert len(cola) == 2
    assert cola[0]["solicitante"] == "Ana Alumna"  # quien ya esperaba no pierde su lugar


def test_lambda_reinicia_la_demo_y_responde_http(aws):
    import lambda_function

    assert lambda_function.handler({"accion": "reiniciar-demo"}, None)["turnos"] > 0

    evento = {
        "version": "2.0", "routeKey": "$default", "rawPath": "/", "rawQueryString": "",
        "headers": {"host": "x.lambda-url.us-east-1.on.aws"},
        "requestContext": {
            "http": {"method": "GET", "path": "/", "protocol": "HTTP/1.1",
                     "sourceIp": "1.2.3.4", "userAgent": "pytest"},
            "domainName": "x.lambda-url.us-east-1.on.aws", "stage": "$default",
        },
        "isBase64Encoded": False,
    }

    class Contexto:
        aws_request_id = "prueba"

    r = lambda_function.handler(evento, Contexto())
    assert r["statusCode"] == 200
    assert json.loads(r["body"])["estado"] == "ok"
