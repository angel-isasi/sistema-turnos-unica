# Ciclo de vida completo de un turno: encola -> llamado -> atendido/cancelado.


def sacar(cliente, headers, servicio="constancia"):
    return cliente.post("/turnos", json={"servicio_id": servicio}, headers=headers)


def test_sacar_turno_asigna_numero_y_posicion(cliente, como):
    r = sacar(cliente, como("alumno"))
    assert r.status_code == 201
    turno = r.json()
    assert turno["numero"] == "C-001"
    assert turno["estado"] == "encola"
    assert turno["posicion"] == 1
    assert turno["ventanilla"] == "Ventanilla 1"

    segundo = sacar(cliente, como("alumno2")).json()
    assert segundo["numero"] == "C-002"
    assert segundo["posicion"] == 2


def test_correlativo_es_por_servicio(cliente, como):
    assert sacar(cliente, como("alumno"), "constancia").json()["numero"] == "C-001"
    assert sacar(cliente, como("alumno2"), "pagos").json()["numero"] == "P-001"


def test_solo_un_turno_activo_por_persona(cliente, como):
    assert sacar(cliente, como("alumno")).status_code == 201
    r = sacar(cliente, como("alumno"), "pagos")
    assert r.status_code == 409
    assert "C-001" in r.json()["detail"]


def test_servicio_inexistente(cliente, como):
    assert sacar(cliente, como("alumno"), "no-existe").status_code == 404


def test_ciclo_completo_atendido(cliente, como):
    alumno, admin = como("alumno"), como("admin")
    sacar(cliente, alumno)

    llamado = cliente.post("/atencion/llamar-siguiente", json={"ventanilla": 3}, headers=admin)
    assert llamado.status_code == 200
    assert llamado.json()["numero"] == "C-001"
    assert llamado.json()["ventanilla"] == "Ventanilla 3"

    mio = cliente.get("/turnos/mio", headers=alumno).json()
    assert mio["estado"] == "llamado"
    assert mio["posicion"] == 0
    assert mio["ventanilla"] == "Ventanilla 3"

    estado = cliente.get("/atencion/estado", headers=admin).json()
    assert estado["actual"]["numero"] == "C-001"

    cerrado = cliente.post("/atencion/atender", headers=admin)
    assert cerrado.json() == {"numero": "C-001", "estado": "atendido"}

    assert cliente.get("/turnos/mio", headers=alumno).json() is None
    historial = cliente.get("/atencion/estado", headers=admin).json()["historial"]
    assert [t["estado"] for t in historial] == ["atendido"]

    # Liberado: ya puede sacar otro turno.
    assert sacar(cliente, alumno).json()["numero"] == "C-002"


def test_no_presentado_cancela_el_turno(cliente, como):
    sacar(cliente, como("alumno"))
    admin = como("admin")
    cliente.post("/atencion/llamar-siguiente", json={"ventanilla": 1}, headers=admin)
    r = cliente.post("/atencion/no-presentado", headers=admin)
    assert r.json()["estado"] == "cancelado"
    assert cliente.get("/turnos/mio", headers=como("alumno")).json() is None


def test_la_cola_respeta_el_orden_de_llegada(cliente, como):
    sacar(cliente, como("alumno"), "pagos")
    sacar(cliente, como("alumno2"), "constancia")
    admin = como("admin")
    primero = cliente.post("/atencion/llamar-siguiente", json={"ventanilla": 1}, headers=admin)
    assert primero.json()["numero"] == "P-001"
    assert cliente.get("/turnos/mio", headers=como("alumno2")).json()["posicion"] == 1


def test_operador_no_atiende_dos_turnos_a_la_vez(cliente, como):
    sacar(cliente, como("alumno"))
    sacar(cliente, como("alumno2"))
    admin = como("admin")
    cliente.post("/atencion/llamar-siguiente", json={"ventanilla": 1}, headers=admin)
    r = cliente.post("/atencion/llamar-siguiente", json={"ventanilla": 1}, headers=admin)
    assert r.status_code == 409
    assert "C-001" in r.json()["detail"]


def test_dos_operadores_no_toman_el_mismo_turno(cliente, como):
    sacar(cliente, como("alumno"))
    a = cliente.post("/atencion/llamar-siguiente", json={"ventanilla": 1}, headers=como("admin"))
    b = cliente.post("/atencion/llamar-siguiente", json={"ventanilla": 2}, headers=como("admin2"))
    assert a.status_code == 200
    assert b.status_code == 409


def test_cola_vacia_y_cerrar_sin_atencion(cliente, como):
    admin = como("admin")
    r = cliente.post("/atencion/llamar-siguiente", json={"ventanilla": 1}, headers=admin)
    assert r.status_code == 409
    assert cliente.post("/atencion/atender", headers=admin).status_code == 409


def test_panel_del_alumno_en_una_sola_llamada(cliente, como):
    sacar(cliente, como("alumno2"), "pagos")
    sacar(cliente, como("alumno"), "pagos")
    panel = cliente.get("/turnos/panel", headers=como("alumno")).json()
    pagos = next(s for s in panel["servicios"] if s["id"] == "pagos")
    assert pagos["enEspera"] == 2
    assert [t["numero"] for t in panel["cola"]] == ["P-001", "P-002"]
    assert panel["mio"]["posicion"] == 2


def test_listar_turnos_filtra_por_estado(cliente, como):
    sacar(cliente, como("alumno"))
    sacar(cliente, como("alumno2"))
    admin = como("admin")
    cliente.post("/atencion/llamar-siguiente", json={"ventanilla": 1}, headers=admin)
    cliente.post("/atencion/atender", headers=admin)

    en_cola = cliente.get("/turnos?estado=encola", headers=admin).json()
    assert [t["numero"] for t in en_cola] == ["C-002"]
    hoy = cliente.get("/turnos", headers=admin).json()
    assert {t["estado"] for t in hoy} == {"atendido", "encola"}


def test_reportes_cuentan_el_dia(cliente, como):
    sacar(cliente, como("alumno"))
    sacar(cliente, como("alumno2"), "pagos")
    admin = como("admin")
    cliente.post("/atencion/llamar-siguiente", json={"ventanilla": 1}, headers=admin)
    cliente.post("/atencion/atender", headers=admin)
    cliente.post("/atencion/llamar-siguiente", json={"ventanilla": 1}, headers=admin)
    cliente.post("/atencion/no-presentado", headers=admin)

    r = cliente.get("/reportes/resumen?rango=hoy", headers=admin).json()
    assert (r["emitidos"], r["atendidos"], r["cancelados"]) == (2, 1, 1)
    assert r["porDia"][-1]["emitidos"] == 2
    assert r["porServicio"] == [
        {"servicio": "Constancia de estudios", "atendidos": 1, "esperaMin": 0, "atencionMin": 0}
    ]
    assert cliente.get("/reportes/resumen?rango=siglo", headers=admin).status_code == 422


def test_auditoria_registra_el_ciclo(cliente, como):
    sacar(cliente, como("alumno"))
    admin = como("admin")
    cliente.post("/atencion/llamar-siguiente", json={"ventanilla": 2}, headers=admin)
    cliente.post("/atencion/atender", headers=admin)
    cliente.post("/auth/login", json={"email": "olga@test.pe", "password": "mala"})

    filas = cliente.get("/auditoria", headers=admin).json()
    acciones = [(f["accion"], f["resultado"]) for f in filas]
    assert acciones == [
        ("SESION_INICIADA", "error"),
        ("TURNO_ATENDIDO", "ok"),
        ("TURNO_LLAMADO", "ok"),
        ("TURNO_CREADO", "ok"),
    ]
    assert filas[2]["usuario"] == "Olga Operadora"
    assert filas[2]["turno"] == "C-001"
    assert filas[3]["usuario"] == "Ana Alumna"

    solo_llamados = cliente.get("/auditoria?accion=TURNO_LLAMADO", headers=admin).json()
    assert [f["accion"] for f in solo_llamados] == ["TURNO_LLAMADO"]
