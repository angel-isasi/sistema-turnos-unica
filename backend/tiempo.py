# tiempo.py
# Utilidades de fecha y hora.
#
# Convención: las fechas se guardan como texto ISO 8601 en UTC con ancho fijo
# y milisegundos ("2026-11-28T15:04:05.123Z"). Así el orden alfabético es el
# orden cronológico, sirven directo como clave de ordenamiento en DynamoDB y
# cualquier navegador las entiende con new Date(...).
#
# Para agrupar por día se usa la hora de Perú (UTC-5, sin horario de verano):
# un turno emitido a las 8 pm en Ica ya cae en el día UTC siguiente.

from datetime import datetime, timedelta, timezone

ZONA_PERU = timezone(timedelta(hours=-5))
FORMATO = "%Y-%m-%dT%H:%M:%S.%fZ"


def ahora() -> datetime:
    return datetime.now(timezone.utc)


def a_texto(dt: datetime) -> str:
    utc = dt.astimezone(timezone.utc)
    return f"{utc:%Y-%m-%dT%H:%M:%S}.{utc.microsecond // 1000:03d}Z"


def de_texto(texto: str) -> datetime:
    return datetime.strptime(texto, FORMATO).replace(tzinfo=timezone.utc)


def ahora_texto() -> str:
    return a_texto(ahora())


def segundos_entre(desde: str, hasta: str) -> float:
    return (de_texto(hasta) - de_texto(desde)).total_seconds()


def inicio_dia_peru(dias_atras: int = 0) -> datetime:
    """Inicio (00:00) de un día de Perú, como datetime UTC.
    dias_atras=0 es hoy, 1 es ayer, etc."""
    dia = (datetime.now(ZONA_PERU) - timedelta(days=dias_atras)).date()
    return datetime(dia.year, dia.month, dia.day, tzinfo=ZONA_PERU).astimezone(timezone.utc)


def fecha_peru(dt: datetime) -> str:
    """Fecha (YYYY-MM-DD) de un instante, vista desde Perú."""
    return dt.astimezone(ZONA_PERU).strftime("%Y-%m-%d")


def epoch(dt: datetime) -> int:
    """Segundos Unix: el formato que usa el TTL de DynamoDB."""
    return int(dt.timestamp())
