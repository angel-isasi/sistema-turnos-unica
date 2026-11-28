# demo.py
# Datos de demostración realistas y reinicio de la demo pública.
#
#   python demo.py          reinicia la tabla configurada (TABLA / .env)
#
# En AWS, una regla de EventBridge invoca la Lambda una vez al día con
# {"accion": "reiniciar-demo"}: todo lo que los visitantes hayan hecho se
# borra y se vuelve a generar un historial limpio de dos semanas.
#
# Las personas son ficticias. Las cuentas de ejemplo (alumnos de la cola)
# no tienen contraseña válida: solo las dos cuentas demo pueden entrar.

import random
import unicodedata
from datetime import datetime, timedelta

import repositorio
from seguridad import ROL_ADMINISTRATIVO, ROL_ALUMNO, hashear_password
from tiempo import ZONA_PERU, a_texto, ahora, de_texto, epoch, fecha_peru, inicio_dia_peru

# Cuentas públicas de la demo (se muestran en el login y en el README).
CUENTAS_DEMO = [
    {"id": "demo-admin", "nombre": "Rosa Peña Aquije", "email": "admin@demo.test",
     "password": "DemoAdmin2026", "rol": ROL_ADMINISTRATIVO},
    {"id": "demo-alumno", "nombre": "Luis Huamán Soto", "email": "alumno@demo.test",
     "password": "DemoAlumno2026", "rol": ROL_ALUMNO},
]

# (id, prefijo, nombre, descripción, ventanilla, minutos típicos, peso)
SERVICIOS = [
    ("constancia", "C", "Constancia de estudios",
     "Emisión de constancias de matrícula, egreso y quinto superior", "Ventanilla 1", 4, 30),
    ("academica", "A", "Consulta académica",
     "Récord de notas, convalidaciones y rectificación de matrícula", "Ventanilla 2", 8, 22),
    ("mesa-partes", "M", "Mesa de partes",
     "Recepción de solicitudes, expedientes y documentos en general", "Ventanilla 3", 5, 25),
    ("pagos", "P", "Pagos y aranceles",
     "Consulta de deudas, fraccionamiento y constancia de no adeudo", "Caja 1", 6, 15),
    ("titulo", "T", "Trámite de título",
     "Bachillerato, título profesional y duplicado de diploma", "Ventanilla 4", 11, 8),
]

ALUMNOS_EJEMPLO = [
    "María Quispe Rojas", "José Mendoza Huamaní", "Ana Torres Cárdenas",
    "Carlos Ramos Yupanqui", "Lucía Flores Pariona", "Diego Castillo Ccahua",
    "Valeria Gutiérrez Loayza", "Jorge Vargas Hernández", "Camila Chávez Palomino",
    "Miguel Espinoza Tasayco", "Daniela Salazar Uchuya", "Renzo Aquije Muñante",
    "Fiorella Díaz Pachas", "Kevin Rojas Vilca", "Andrea Medina Saravia",
    "Bruno Cabrera Navarro", "Sofía Muñoz Lévano", "Piero Gonzales Bendezú",
    "Ximena Paredes Ormeño", "Álvaro Huarcaya Ríos", "Gabriela Núñez Lozano",
    "Sebastián Ortiz Matta",
]

DIAS_HISTORIA = 14
DIAS_CON_AUDITORIA = 3
OPERADOR_DEMO = CUENTAS_DEMO[0]


def _sin_password() -> str:
    # No es un hash bcrypt: verificar_password() lo rechaza siempre.
    return "!cuenta-de-ejemplo-sin-acceso"


def _sin_tildes(texto: str) -> str:
    return unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()


def _alumnos_ejemplo() -> list[dict]:
    return [
        {"id": f"ejemplo-{i:02d}", "nombre": nombre,
         "email": f"{_sin_tildes(nombre.split()[0]).lower()}.{i:02d}@demo.test", "rol": ROL_ALUMNO}
        for i, nombre in enumerate(ALUMNOS_EJEMPLO, start=1)
    ]


def _item_usuario(u: dict, password_hash: str, creado_en: str) -> list[dict]:
    datos = {"id": u["id"], "nombre": u["nombre"], "email": u["email"],
             "password": password_hash, "rol": u["rol"], "creado_en": creado_en}
    return [
        {"pk": "USUARIO", "sk": u["id"], **datos},
        {"pk": "EMAIL", "sk": u["email"], "usuario_id": u["id"]},
    ]


def _dias_habiles(hoy_peru: datetime) -> list[datetime]:
    """Los últimos DIAS_HISTORIA días hábiles (lunes a viernes), sin hoy."""
    dias = []
    for atras in range(DIAS_HISTORIA, 0, -1):
        dia = hoy_peru - timedelta(days=atras)
        if dia.weekday() < 5:
            dias.append(dia)
    return dias


def _historial(rng: random.Random, alumnos: list[dict]) -> tuple[list[dict], list[dict], dict]:
    """Turnos cerrados de los últimos días hábiles, auditoría de los más
    recientes y el acumulado de tiempos por servicio."""
    hoy_peru = inicio_dia_peru(0).astimezone(ZONA_PERU)
    pesos = [s[6] for s in SERVICIOS]
    turnos, auditoria = [], []
    acumulado = {s[0]: {"n": 0, "seg": 0} for s in SERVICIOS}
    dias = _dias_habiles(hoy_peru)

    for indice_dia, dia in enumerate(dias):
        con_auditoria = indice_dia >= len(dias) - DIAS_CON_AUDITORIA
        correlativos = {s[0]: 0 for s in SERVICIOS}
        cantidad = rng.randint(14, 24)
        # Llegadas entre 8:00 y 15:30, con más gente a media mañana.
        minutos = sorted(
            min(450, max(0, int(rng.triangular(0, 450, 150)))) for _ in range(cantidad)
        )
        apertura = dia.replace(hour=8)
        if con_auditoria:
            auditoria.append(_auditoria(
                apertura - timedelta(minutes=10), "SESION_INICIADA", OPERADOR_DEMO,
                detalle="Ingreso al sistema · rol administrativo"))

        for minuto in minutos:
            sid, prefijo, nombre, _, _, tipico, _ = rng.choices(SERVICIOS, weights=pesos)[0]
            alumno = rng.choice(alumnos)
            correlativos[sid] += 1
            numero = f"{prefijo}-{correlativos[sid]:03d}"
            creado = apertura + timedelta(minutes=minuto, seconds=rng.randint(0, 59))
            llamado = creado + timedelta(minutes=rng.randint(3, 22), seconds=rng.randint(0, 59))
            no_vino = rng.random() < 0.08
            duracion = (timedelta(minutes=2) if no_vino else
                        timedelta(seconds=int(max(90, rng.gauss(tipico * 60, tipico * 15)))))
            cerrado = llamado + duracion
            estado = "cancelado" if no_vino else "atendido"
            turno_id = f"{a_texto(creado)}#{rng.getrandbits(24):06x}"
            ventanilla = f"Ventanilla {rng.randint(1, 4)}"
            turnos.append({
                "pk": "TURNO", "sk": turno_id, "id": turno_id, "numero": numero,
                "estado": estado, "creado_en": a_texto(creado), "llamado_en": a_texto(llamado),
                "cerrado_en": a_texto(cerrado), "servicio_id": sid, "servicio": nombre,
                "usuario_id": alumno["id"], "solicitante": alumno["nombre"],
                "operador_id": OPERADOR_DEMO["id"], "ventanilla_atencion": ventanilla,
            })
            if not no_vino:
                acumulado[sid]["n"] += 1
                acumulado[sid]["seg"] += int(duracion.total_seconds())

            if con_auditoria:
                ip = f"10.20.{rng.randint(0, 9)}.{rng.randint(2, 250)}"
                auditoria += [
                    _auditoria(creado, "TURNO_CREADO", alumno, numero,
                               f"{nombre} · {alumno['nombre']}", ip),
                    _auditoria(llamado, "TURNO_LLAMADO", OPERADOR_DEMO, numero,
                               f"Llamado a {ventanilla}"),
                    _auditoria(cerrado, "TURNO_CANCELADO" if no_vino else "TURNO_ATENDIDO",
                               OPERADOR_DEMO, numero,
                               f"{'No se presentó' if no_vino else 'Atención cerrada'} en "
                               f"{max(1, round(duracion.total_seconds() / 60))} min · {ventanilla}"),
                ]
        if con_auditoria:  # un intento fallido de vez en cuando, como en la vida real
            auditoria.append(_auditoria(
                apertura + timedelta(minutes=rng.randint(30, 300)), "SESION_INICIADA", None,
                detalle="Rechazado con código 401", resultado="error"))

    return turnos, auditoria, acumulado


def _auditoria(cuando: datetime, accion: str, usuario: dict | None, turno: str | None = None,
               detalle: str | None = None, ip: str = "10.20.0.15", resultado: str = "ok") -> dict:
    fecha = a_texto(cuando)
    item = {
        "pk": "AUDITORIA", "sk": f"{fecha}#{random.getrandbits(24):06x}", "fecha": fecha,
        "accion": accion, "resultado": resultado, "ip_host": ip,
        "expira": epoch(cuando + timedelta(days=repositorio.DIAS_AUDITORIA)),
    }
    if usuario:
        item.update(usuario_id=usuario["id"], usuario_nombre=usuario["nombre"])
    if turno:
        item["turno_numero"] = turno
    if detalle:
        item["detalle"] = detalle
    return item


def reiniciar_demo(semilla: int | None = None) -> dict:
    """Borra todo y genera la demo desde cero. Idempotente."""
    rng = random.Random(semilla)
    repositorio.vaciar_particiones()

    hace_un_mes = a_texto(ahora() - timedelta(days=30))
    alumnos = _alumnos_ejemplo()
    items = []
    for cuenta in CUENTAS_DEMO:
        items += _item_usuario(cuenta, hashear_password(cuenta["password"]), hace_un_mes)
    for alumno in alumnos:
        items += _item_usuario(alumno, _sin_password(), hace_un_mes)

    turnos, auditoria, acumulado = _historial(rng, alumnos)
    for orden, (sid, prefijo, nombre, descripcion, ventanilla, _, _) in enumerate(SERVICIOS, 1):
        items.append({
            "pk": "SERVICIO", "sk": sid, "id": sid, "prefijo": prefijo, "nombre": nombre,
            "descripcion": descripcion, "ventanilla": ventanilla, "activo": True, "orden": orden,
            "atenciones_n": acumulado[sid]["n"], "atenciones_seg": acumulado[sid]["seg"],
        })
    repositorio.escribir_en_lote(items + turnos + auditoria)

    en_cola = rellenar_cola_si_hace_falta(rng, minimo=4)
    return {"usuarios": len(CUENTAS_DEMO) + len(alumnos), "turnos": len(turnos) + en_cola,
            "auditoria": len(auditoria)}


def rellenar_cola_si_hace_falta(rng: random.Random | None = None, minimo: int = 2) -> int:
    """Si quedan menos de `minimo` turnos en cola, agrega alumnos de ejemplo
    hasta completar. Así quien prueba la ventanilla siempre tiene a quién
    llamar. Devuelve cuántos turnos agregó."""
    rng = rng or random.Random()
    activos = repositorio.turnos_activos()
    faltan = minimo - sum(1 for t in activos if t["estado"] == "encola")
    if faltan <= 0:
        return 0

    ocupados = {t["usuario_id"] for t in activos}
    libres = [a for a in _alumnos_ejemplo() if a["id"] not in ocupados]
    servicios = {s["id"]: s for s in repositorio.listar_servicios()}
    pesos = {s[0]: s[6] for s in SERVICIOS}
    ids = [sid for sid in servicios if sid in pesos]
    if not ids:
        return 0

    momento = ahora()
    # Los nuevos van siempre al final de la cola: nadie que ya esté esperando
    # (por ejemplo, alguien probando la demo) pierde su lugar.
    ultimo = de_texto(activos[-1]["creado_en"]) if activos else None
    agregados = 0
    for i, alumno in enumerate(rng.sample(libres, min(faltan, len(libres)))):
        servicio = servicios[rng.choices(ids, weights=[pesos[s] for s in ids])[0]]
        creado = momento - timedelta(minutes=(faltan - i) * 3)
        if ultimo and creado <= ultimo:
            creado = ultimo + timedelta(seconds=i + 1)
        try:
            repositorio.crear_turno(alumno, servicio, fecha_peru(momento), a_texto(creado))
            agregados += 1
        except repositorio.TurnoActivoExistente:
            continue
    return agregados


if __name__ == "__main__":
    import db

    db.crear_tabla_si_falta()
    print("Demo reiniciada:", reiniciar_demo())
