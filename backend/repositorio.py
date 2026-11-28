# repositorio.py
# Todas las lecturas y escrituras a DynamoDB pasan por aquí. Las rutas no
# conocen claves ni expresiones: solo llaman funciones con nombres de negocio.
#
# Las reglas que deben cumplirse aunque dos peticiones lleguen al mismo
# tiempo (un turno activo por persona, una atención por operador, que dos
# operadores no llamen el mismo turno) se garantizan con transacciones y
# condiciones de DynamoDB, no con lecturas previas.

import secrets
from datetime import timedelta
from decimal import Decimal

from boto3.dynamodb.conditions import Attr, Key
from botocore.exceptions import ClientError

from db import INDICE_ACTIVOS, consultar_todo, tabla, transaccion
from tiempo import ahora, ahora_texto, de_texto, epoch, segundos_entre

ESTADOS_ACTIVOS = ("encola", "llamado")
MINUTOS_POR_ATENCION_DEFECTO = 5
DIAS_AUDITORIA = 45


# ---------------------------------------------------------------------------
# Errores de negocio (las rutas los traducen a códigos HTTP)
# ---------------------------------------------------------------------------

class CorreoDuplicado(Exception):
    pass


class TurnoActivoExistente(Exception):
    def __init__(self, turno: dict):
        self.turno = turno


class AtencionAbierta(Exception):
    def __init__(self, turno: dict):
        self.turno = turno


class ColaVacia(Exception):
    pass


class TurnoTomado(Exception):
    pass


class SinAtencion(Exception):
    pass


def _cancelada(error: ClientError) -> bool:
    return error.response["Error"]["Code"] in (
        "TransactionCanceledException",
        "ConditionalCheckFailedException",
    )


def _sufijo() -> str:
    return secrets.token_hex(3)


def _limpio(item: dict | None) -> dict | None:
    """Quita las claves internas y convierte Decimal a int."""
    if item is None:
        return None
    resultado = {}
    for clave, valor in item.items():
        if clave in ("pk", "sk", "gsi1pk", "gsi1sk", "expira"):
            continue
        if isinstance(valor, Decimal):
            valor = int(valor)
        resultado[clave] = valor
    return resultado


def _obtener(pk: str, sk: str) -> dict | None:
    return _limpio(tabla().get_item(Key={"pk": pk, "sk": sk}).get("Item"))


# ===========================================================================
# USUARIOS
# ===========================================================================

def obtener_usuario(usuario_id: str) -> dict | None:
    return _obtener("USUARIO", usuario_id)


def usuario_por_email(email: str) -> dict | None:
    puntero = _obtener("EMAIL", email)
    return obtener_usuario(puntero["usuario_id"]) if puntero else None


def listar_usuarios() -> list[dict]:
    items = consultar_todo(KeyConditionExpression=Key("pk").eq("USUARIO"))
    usuarios = [_limpio(i) for i in items]
    return sorted(usuarios, key=lambda u: u["creado_en"], reverse=True)


def crear_usuario(
    nombre: str, email: str, password_hash: str, rol: str, usuario_id: str | None = None
) -> dict:
    """Crea la cuenta y su puntero de correo en una sola transacción: si el
    correo ya existe, no se crea nada."""
    usuario = {
        "id": usuario_id or f"u-{secrets.token_hex(5)}",
        "nombre": nombre,
        "email": email,
        "password": password_hash,
        "rol": rol,
        "creado_en": ahora_texto(),
    }
    try:
        transaccion([
            {"Put": {
                "Item": {"pk": "USUARIO", "sk": usuario["id"], **usuario},
                "ConditionExpression": "attribute_not_exists(pk)",
            }},
            {"Put": {
                "Item": {"pk": "EMAIL", "sk": email, "usuario_id": usuario["id"]},
                "ConditionExpression": "attribute_not_exists(pk)",
            }},
        ])
    except ClientError as error:
        if _cancelada(error):
            raise CorreoDuplicado() from error
        raise
    return usuario


# ===========================================================================
# SERVICIOS
# ===========================================================================

def listar_servicios(solo_activos: bool = True) -> list[dict]:
    items = [_limpio(i) for i in consultar_todo(KeyConditionExpression=Key("pk").eq("SERVICIO"))]
    if solo_activos:
        items = [s for s in items if s.get("activo", True)]
    return sorted(items, key=lambda s: s.get("orden", 99))


def obtener_servicio(servicio_id: str) -> dict | None:
    return _obtener("SERVICIO", servicio_id)


def crear_servicio(nombre: str, prefijo: str, descripcion: str, ventanilla: str, activo: bool) -> dict:
    servicio = {
        "id": f"s-{secrets.token_hex(3)}",
        "nombre": nombre,
        "prefijo": prefijo,
        "descripcion": descripcion,
        "ventanilla": ventanilla,
        "activo": activo,
        "orden": 99,
        "atenciones_n": 0,
        "atenciones_seg": 0,
    }
    tabla().put_item(Item={"pk": "SERVICIO", "sk": servicio["id"], **servicio})
    return servicio


def minutos_promedio(servicio: dict) -> float:
    """Duración promedio de una atención del servicio. Se lleva como un
    acumulado (cantidad y segundos totales) en el propio servicio, así no
    hay que recorrer el historial en cada consulta."""
    n = servicio.get("atenciones_n", 0)
    if not n:
        return MINUTOS_POR_ATENCION_DEFECTO
    return servicio["atenciones_seg"] / n / 60


def _sumar_duracion(servicio_id: str, segundos: int):
    tabla().update_item(
        Key={"pk": "SERVICIO", "sk": servicio_id},
        UpdateExpression="ADD atenciones_n :uno, atenciones_seg :seg",
        ExpressionAttributeValues={":uno": 1, ":seg": int(segundos)},
    )


# ===========================================================================
# TURNOS
# ===========================================================================

def obtener_turno(turno_id: str) -> dict | None:
    return _obtener("TURNO", turno_id)


def turnos_activos() -> list[dict]:
    """Turnos en cola o llamados, del más antiguo al más nuevo. Lee el
    índice disperso "activos": nunca toca el historial."""
    items = consultar_todo(
        IndexName=INDICE_ACTIVOS,
        KeyConditionExpression=Key("gsi1pk").eq("ACTIVO"),
    )
    return [_limpio(i) for i in items]


def turnos_desde(desde: str) -> list[dict]:
    """Todos los turnos emitidos desde una fecha (texto ISO), en orden."""
    items = consultar_todo(
        KeyConditionExpression=Key("pk").eq("TURNO") & Key("sk").gte(desde)
    )
    return [_limpio(i) for i in items]


def turno_activo_de(usuario_id: str) -> dict | None:
    candado = _obtener("ACTIVO_USUARIO", usuario_id)
    if candado is None:
        return None
    turno = obtener_turno(candado["turno_id"])
    if turno is None or turno["estado"] not in ESTADOS_ACTIVOS:
        return None
    return turno


def _siguiente_correlativo(servicio_id: str, fecha: str) -> int:
    respuesta = tabla().update_item(
        Key={"pk": "CONTADOR", "sk": f"{servicio_id}#{fecha}"},
        UpdateExpression="ADD valor :uno SET expira = :expira",
        ExpressionAttributeValues={
            ":uno": 1,
            ":expira": epoch(ahora() + timedelta(days=3)),
        },
        ReturnValues="UPDATED_NEW",
    )
    return int(respuesta["Attributes"]["valor"])


def crear_turno(usuario: dict, servicio: dict, fecha_peru: str, creado_en: str | None = None) -> dict:
    """Emite un turno. El candado ACTIVO_USUARIO, escrito en la misma
    transacción, garantiza un solo turno activo por persona."""
    existente = turno_activo_de(usuario["id"])
    if existente is not None:
        raise TurnoActivoExistente(existente)

    correlativo = _siguiente_correlativo(servicio["id"], fecha_peru)
    creado_en = creado_en or ahora_texto()
    turno_id = f"{creado_en}#{_sufijo()}"
    turno = {
        "id": turno_id,
        "numero": f"{servicio['prefijo']}-{correlativo:03d}",
        "estado": "encola",
        "creado_en": creado_en,
        "servicio_id": servicio["id"],
        "servicio": servicio["nombre"],
        "usuario_id": usuario["id"],
        "solicitante": usuario["nombre"],
    }
    try:
        transaccion([
            {"Put": {"Item": {
                "pk": "TURNO", "sk": turno_id,
                "gsi1pk": "ACTIVO", "gsi1sk": turno_id,
                **turno,
            }}},
            {"Put": {
                "Item": {"pk": "ACTIVO_USUARIO", "sk": usuario["id"], "turno_id": turno_id},
                "ConditionExpression": "attribute_not_exists(pk)",
            }},
        ])
    except ClientError as error:
        if _cancelada(error):
            raise TurnoActivoExistente(turno_activo_de(usuario["id"]) or turno) from error
        raise
    return turno


def atencion_abierta(operador_id: str) -> dict | None:
    candado = _obtener("OPERADOR", operador_id)
    return obtener_turno(candado["turno_id"]) if candado else None


def llamar_siguiente(operador: dict, ventanilla: int) -> dict:
    """Pasa el turno más antiguo de la cola a ventanilla.

    La condición estado = encola evita que dos operadores tomen el mismo
    turno; el candado OPERADOR, que nadie atienda dos a la vez.
    """
    abierta = atencion_abierta(operador["id"])
    if abierta is not None:
        raise AtencionAbierta(abierta)

    en_cola = [t for t in turnos_activos() if t["estado"] == "encola"]
    if not en_cola:
        raise ColaVacia()
    turno = en_cola[0]

    llamado_en = ahora_texto()
    etiqueta = f"Ventanilla {ventanilla}"
    try:
        transaccion([
            {"Update": {
                "Key": {"pk": "TURNO", "sk": turno["id"]},
                "UpdateExpression": (
                    "SET estado = :llamado, llamado_en = :ahora, "
                    "operador_id = :op, ventanilla_atencion = :vent"
                ),
                "ConditionExpression": "estado = :encola",
                "ExpressionAttributeValues": {
                    ":llamado": "llamado", ":encola": "encola", ":ahora": llamado_en,
                    ":op": operador["id"], ":vent": etiqueta,
                },
            }},
            {"Put": {
                "Item": {"pk": "OPERADOR", "sk": operador["id"], "turno_id": turno["id"]},
                "ConditionExpression": "attribute_not_exists(pk)",
            }},
        ])
    except ClientError as error:
        if _cancelada(error):
            raise TurnoTomado() from error
        raise

    return {
        **turno,
        "estado": "llamado",
        "llamado_en": llamado_en,
        "operador_id": operador["id"],
        "ventanilla_atencion": etiqueta,
    }


def cerrar_atencion(operador: dict, estado_final: str) -> dict:
    """Cierra la atención abierta del operador: atendido o cancelado.
    Libera los candados del operador y del alumno, y saca el turno del
    índice de activos."""
    turno = atencion_abierta(operador["id"])
    if turno is None:
        raise SinAtencion()

    cerrado_en = ahora_texto()
    transaccion([
        {"Update": {
            "Key": {"pk": "TURNO", "sk": turno["id"]},
            "UpdateExpression": "SET estado = :final, cerrado_en = :ahora REMOVE gsi1pk, gsi1sk",
            "ConditionExpression": "estado = :llamado",
            "ExpressionAttributeValues": {
                ":final": estado_final, ":ahora": cerrado_en, ":llamado": "llamado",
            },
        }},
        {"Delete": {"Key": {"pk": "OPERADOR", "sk": operador["id"]}}},
        {"Delete": {"Key": {"pk": "ACTIVO_USUARIO", "sk": turno["usuario_id"]}}},
    ])

    if estado_final == "atendido":
        _sumar_duracion(turno["servicio_id"], segundos_entre(turno["llamado_en"], cerrado_en))

    return {**turno, "estado": estado_final, "cerrado_en": cerrado_en}


# ===========================================================================
# AUDITORÍA
# ===========================================================================

def registrar_auditoria(
    accion: str,
    resultado: str,
    usuario_id: str | None = None,
    usuario_nombre: str | None = None,
    ip_host: str | None = None,
    turno_numero: str | None = None,
    detalle: str | None = None,
    fecha: str | None = None,
):
    fecha = fecha or ahora_texto()
    item = {
        "pk": "AUDITORIA",
        "sk": f"{fecha}#{_sufijo()}",
        "fecha": fecha,
        "accion": accion,
        "resultado": resultado,
        "expira": epoch(de_texto(fecha) + timedelta(days=DIAS_AUDITORIA)),
    }
    opcionales = {
        "usuario_id": usuario_id, "usuario_nombre": usuario_nombre, "ip_host": ip_host,
        "turno_numero": turno_numero, "detalle": detalle,
    }
    item.update({k: v for k, v in opcionales.items() if v is not None})
    tabla().put_item(Item=item)


def listar_auditoria(accion: str | None, limite: int) -> list[dict]:
    """Los registros más recientes primero. Con filtro de acción se leen
    páginas hasta juntar `limite` filas (máximo 10 páginas)."""
    parametros = {
        "KeyConditionExpression": Key("pk").eq("AUDITORIA"),
        "ScanIndexForward": False,
        "Limit": limite,
    }
    if accion:
        parametros["FilterExpression"] = Attr("accion").eq(accion)

    filas = []
    for _ in range(10):
        respuesta = tabla().query(**parametros)
        filas.extend({**_limpio(i), "id": i["sk"]} for i in respuesta["Items"])
        inicio = respuesta.get("LastEvaluatedKey")
        if len(filas) >= limite or not inicio:
            break
        parametros["ExclusiveStartKey"] = inicio
    return filas[:limite]


# ===========================================================================
# RATE LIMIT (ventana fija por minuto, compartida entre instancias de Lambda)
# ===========================================================================

def consumir_cupo(clave: str, maximo: int, ventana_seg: int = 60) -> bool:
    """Suma 1 al contador de la ventana actual. False si ya se llegó al
    máximo (la petición debe rechazarse con 429)."""
    instante = epoch(ahora())
    ventana = instante - instante % ventana_seg
    try:
        tabla().update_item(
            Key={"pk": "LIMITE", "sk": f"{clave}#{ventana}"},
            UpdateExpression="ADD n :uno SET expira = :expira",
            ConditionExpression="attribute_not_exists(n) OR n < :maximo",
            ExpressionAttributeValues={
                ":uno": 1, ":maximo": maximo, ":expira": ventana + ventana_seg * 2,
            },
        )
        return True
    except ClientError as error:
        if _cancelada(error):
            return False
        raise


# ===========================================================================
# MANTENIMIENTO (reinicio de la demo)
# ===========================================================================

PARTICIONES = (
    "USUARIO", "EMAIL", "SERVICIO", "TURNO", "ACTIVO_USUARIO",
    "OPERADOR", "CONTADOR", "AUDITORIA",
)


def vaciar_particiones(particiones=PARTICIONES):
    """Borra todos los ítems de las particiones indicadas."""
    with tabla().batch_writer() as lote:
        for pk in particiones:
            for item in consultar_todo(
                KeyConditionExpression=Key("pk").eq(pk),
                ProjectionExpression="pk, sk",
            ):
                lote.delete_item(Key={"pk": item["pk"], "sk": item["sk"]})


def escribir_en_lote(items: list[dict]):
    """Escritura masiva (la usa el generador de datos de la demo)."""
    with tabla().batch_writer() as lote:
        for item in items:
            lote.put_item(Item=item)

