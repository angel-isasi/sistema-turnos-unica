from tests.conftest import login


def test_login_se_bloquea_al_sexto_intento_por_minuto(cliente):
    codigos = [login(cliente, "ana@test.pe", "incorrecta").status_code for _ in range(6)]
    assert codigos == [401] * 5 + [429]
    # Sigue bloqueado aunque ahora la contraseña sea la correcta.
    assert login(cliente, "ana@test.pe").status_code == 429


def test_el_bloqueo_queda_en_la_auditoria(cliente, como):
    for _ in range(6):
        login(cliente, "ana@test.pe", "incorrecta")
    filas = cliente.get("/auditoria?accion=SESION_INICIADA", headers=como("admin")).json()
    assert filas[0]["resultado"] == "error"
    assert filas[0]["detalle"] == "Rechazado con código 429"


def test_sacar_turnos_tambien_tiene_limite(cliente, como):
    alumno = como("alumno")
    codigos = [
        cliente.post("/turnos", json={"servicio_id": "constancia"}, headers=alumno).status_code
        for _ in range(11)
    ]
    assert codigos[0] == 201
    assert codigos[1:10] == [409] * 9  # ya tiene un turno activo
    assert codigos[10] == 429
