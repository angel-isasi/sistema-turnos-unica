import pytest

RUTAS_ADMINISTRATIVAS = [
    ("GET", "/atencion/estado", None),
    ("POST", "/atencion/llamar-siguiente", {"ventanilla": 1}),
    ("POST", "/atencion/atender", None),
    ("POST", "/atencion/no-presentado", None),
    ("GET", "/reportes/resumen", None),
    ("GET", "/auditoria", None),
    ("GET", "/usuarios", None),
    ("POST", "/usuarios", {"nombre": "Intruso", "email": "x@test.pe",
                           "password": "12345678", "rol": "administrativo"}),
    ("POST", "/servicios", {"nombre": "Falso", "prefijo": "F"}),
]


@pytest.mark.parametrize("metodo,ruta,cuerpo", RUTAS_ADMINISTRATIVAS)
def test_alumno_no_accede_al_back_office(cliente, como, metodo, ruta, cuerpo):
    r = cliente.request(metodo, ruta, json=cuerpo, headers=como("alumno"))
    assert r.status_code == 403


@pytest.mark.parametrize("metodo,ruta,cuerpo", RUTAS_ADMINISTRATIVAS)
def test_sin_sesion_no_se_accede(cliente, metodo, ruta, cuerpo):
    assert cliente.request(metodo, ruta, json=cuerpo).status_code == 401


@pytest.mark.parametrize("ruta", ["/atencion/estado", "/reportes/resumen", "/auditoria", "/usuarios"])
def test_administrativo_si_accede(cliente, como, ruta):
    assert cliente.get(ruta, headers=como("admin")).status_code == 200


def test_administrativo_crea_cuentas_y_el_correo_es_unico(cliente, como):
    nueva = {"nombre": "Carla Nueva", "email": "carla@test.pe", "password": "12345678", "rol": "alumno"}
    assert cliente.post("/usuarios", json=nueva, headers=como("admin")).status_code == 201
    assert cliente.post("/usuarios", json=nueva, headers=como("admin")).status_code == 409
    assert cliente.post("/auth/login", json={"email": "carla@test.pe", "password": "12345678"}).status_code == 200


def test_rol_invalido_es_rechazado(cliente, como):
    r = cliente.post("/usuarios", headers=como("admin"), json={
        "nombre": "Raro", "email": "raro@test.pe", "password": "12345678", "rol": "root"})
    assert r.status_code == 422


def test_el_turno_es_de_quien_tiene_la_sesion(cliente, como, datos):
    # Aunque el cuerpo diga otro usuario, el turno sale a nombre del token.
    r = cliente.post("/turnos", headers=como("alumno"),
                     json={"servicio_id": "constancia", "usuario_id": datos["alumno2"]["id"]})
    assert r.status_code == 201
    assert cliente.get("/turnos/mio", headers=como("alumno2")).json() is None
