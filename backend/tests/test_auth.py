from datetime import timedelta

import jwt

import config
from tests.conftest import login
from tiempo import ahora


def test_login_correcto_devuelve_token_y_usuario_sin_password(cliente):
    r = login(cliente, "ana@test.pe")
    assert r.status_code == 200
    cuerpo = r.json()
    assert cuerpo["token"]
    assert cuerpo["usuario"] == {
        "id": cuerpo["usuario"]["id"], "nombre": "Ana Alumna",
        "email": "ana@test.pe", "rol": "alumno",
    }


def test_login_ignora_mayusculas_y_espacios_del_correo(cliente):
    assert login(cliente, "  ANA@Test.pe ").status_code == 200


def test_login_fallido_no_revela_si_el_correo_existe(cliente):
    mal_password = login(cliente, "ana@test.pe", "incorrecta")
    no_existe = login(cliente, "nadie@test.pe")
    assert mal_password.status_code == no_existe.status_code == 401
    assert mal_password.json() == no_existe.json() == {"detail": "Usuario o contraseña incorrectos"}


def test_yo_exige_token(cliente):
    assert cliente.get("/auth/yo").status_code == 401


def test_yo_devuelve_la_sesion(cliente, como):
    r = cliente.get("/auth/yo", headers=como("admin"))
    assert r.status_code == 200
    assert r.json()["rol"] == "administrativo"


def test_token_manipulado_es_rechazado(cliente, como):
    headers = como("alumno")
    datos = jwt.decode(headers["Authorization"][7:], options={"verify_signature": False})
    datos["rol"] = "administrativo"
    falso = jwt.encode(datos, "otra-clave-que-no-es-la-del-servidor-1234", algorithm="HS256")
    r = cliente.get("/atencion/estado", headers={"Authorization": f"Bearer {falso}"})
    assert r.status_code == 401


def test_token_vencido_es_rechazado(cliente, datos):
    momento = ahora() - timedelta(hours=9)
    vencido = jwt.encode(
        {"sub": datos["alumno"]["id"], "rol": "alumno", "iat": momento,
         "exp": momento + timedelta(hours=8)},
        config.JWT_SECRET, algorithm="HS256",
    )
    r = cliente.get("/auth/yo", headers={"Authorization": f"Bearer {vencido}"})
    assert r.status_code == 401
