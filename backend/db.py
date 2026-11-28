# db.py
# Acceso a la tabla DynamoDB (diseño de tabla única).
#
# Todo vive en UNA tabla con clave (pk, sk). Cada tipo de dato usa su propia
# partición:
#
#   pk                sk                          qué guarda
#   ----------------  --------------------------  ---------------------------
#   USUARIO           <id>                        cuenta (hash bcrypt, rol)
#   EMAIL             <correo>                    puntero correo -> id (único)
#   SERVICIO          <id>                        servicio + acumulado de tiempos
#   TURNO             <creado_en>#<sufijo>        turno (el sk ES su id)
#   ACTIVO_USUARIO    <usuario_id>                candado: 1 turno activo/persona
#   OPERADOR          <operador_id>               candado: 1 atención/operador
#   CONTADOR          <servicio>#<fecha>          correlativo diario (M-001...)
#   AUDITORIA         <timestamp>#<sufijo>        registro de auditoría
#   LIMITE            <clave>#<ventana>           contador del rate limit
#
# Índice "activos" (gsi1pk/gsi1sk): índice disperso con SOLO los turnos en
# cola o llamados. Así la cola en vivo se lee sin recorrer el historial.
#
# Atributo "expira" (TTL): DynamoDB borra solo, y gratis, la auditoría vieja,
# los contadores y los registros del rate limit.

from functools import lru_cache

import boto3

import config

INDICE_ACTIVOS = "activos"

# Esquema compartido por la plantilla de CloudFormation (infra/plantilla.yaml),
# las pruebas y el modo de desarrollo local.
ESQUEMA = {
    "AttributeDefinitions": [
        {"AttributeName": "pk", "AttributeType": "S"},
        {"AttributeName": "sk", "AttributeType": "S"},
        {"AttributeName": "gsi1pk", "AttributeType": "S"},
        {"AttributeName": "gsi1sk", "AttributeType": "S"},
    ],
    "KeySchema": [
        {"AttributeName": "pk", "KeyType": "HASH"},
        {"AttributeName": "sk", "KeyType": "RANGE"},
    ],
    "GlobalSecondaryIndexes": [
        {
            "IndexName": INDICE_ACTIVOS,
            "KeySchema": [
                {"AttributeName": "gsi1pk", "KeyType": "HASH"},
                {"AttributeName": "gsi1sk", "KeyType": "RANGE"},
            ],
            "Projection": {"ProjectionType": "ALL"},
            "ProvisionedThroughput": {"ReadCapacityUnits": 4, "WriteCapacityUnits": 4},
        }
    ],
    # Capacidad fija dentro del nivel gratuito permanente (25 + 25 por cuenta).
    # Si alguien abusa, DynamoDB frena las peticiones en vez de cobrar.
    "BillingMode": "PROVISIONED",
    "ProvisionedThroughput": {"ReadCapacityUnits": 8, "WriteCapacityUnits": 8},
}

@lru_cache(maxsize=1)
def recurso():
    return boto3.resource("dynamodb", endpoint_url=config.DYNAMODB_ENDPOINT)


def tabla():
    return recurso().Table(config.TABLA)


def cliente():
    return recurso().meta.client


def reiniciar_conexion():
    """Olvida el cliente en caché (las pruebas crean uno por prueba)."""
    recurso.cache_clear()


def crear_tabla_si_falta():
    """Crea la tabla con el mismo esquema que la plantilla. Solo para
    pruebas y desarrollo local: en AWS la crea CloudFormation."""
    existentes = cliente().list_tables()["TableNames"]
    if config.TABLA in existentes:
        return
    recurso().create_table(TableName=config.TABLA, **ESQUEMA).wait_until_exists()
    cliente().update_time_to_live(
        TableName=config.TABLA,
        TimeToLiveSpecification={"Enabled": True, "AttributeName": "expira"},
    )


def transaccion(operaciones: list[dict]):
    """TransactWriteItems con valores Python normales.

    El cliente que expone el recurso de boto3 ya convierte los tipos de
    Python a los de DynamoDB; aquí solo se agrega el nombre de la tabla.
    """
    cliente().transact_write_items(TransactItems=[
        {tipo: {**cuerpo, "TableName": config.TABLA}}
        for operacion in operaciones
        for tipo, cuerpo in operacion.items()
    ])


def consultar_todo(**parametros) -> list[dict]:
    """Query paginada: devuelve todos los ítems que cumplen la condición."""
    items, inicio = [], None
    while True:
        if inicio:
            parametros["ExclusiveStartKey"] = inicio
        respuesta = tabla().query(**parametros)
        items.extend(respuesta["Items"])
        inicio = respuesta.get("LastEvaluatedKey")
        if not inicio:
            return items
