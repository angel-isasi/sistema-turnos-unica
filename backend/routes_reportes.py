# routes_reportes.py
# Métricas de gestión — solo administrativos.
# Todo sale de los turnos reales del período (conteos y promedios de tiempos
# de espera y de atención); nada de datos inventados.

from collections import defaultdict
from statistics import mean

from fastapi import APIRouter, Depends, HTTPException

import repositorio
from seguridad import solo_administrativo
from tiempo import a_texto, de_texto, fecha_peru, inicio_dia_peru, segundos_entre

router = APIRouter(prefix="/reportes", tags=["Reportes"])

# Rango -> cuántos días hacia atrás cubre (0 = solo hoy)
RANGOS = {"hoy": 0, "semana": 6, "mes": 29}
DIAS_GRAFICO = 5


def _minutos(segundos: list[float]) -> int:
    return round(mean(segundos) / 60) if segundos else 0


def _espera(t: dict) -> float | None:
    """Segundos entre la emisión y el llamado a ventanilla."""
    return segundos_entre(t["creado_en"], t["llamado_en"]) if t.get("llamado_en") else None


def _atencion(t: dict) -> float | None:
    """Segundos que el turno pasó en ventanilla."""
    if t.get("llamado_en") and t.get("cerrado_en"):
        return segundos_entre(t["llamado_en"], t["cerrado_en"])
    return None


@router.get("/resumen")
def resumen(rango: str = "hoy", _admin: dict = Depends(solo_administrativo)):
    if rango not in RANGOS:
        raise HTTPException(status_code=422, detail="Rango inválido: hoy, semana o mes")

    desde = a_texto(inicio_dia_peru(RANGOS[rango]))
    hoy = a_texto(inicio_dia_peru(0))
    ayer = a_texto(inicio_dia_peru(1))

    # Una sola lectura cubre el rango, el gráfico de 5 días y el día de ayer.
    base = min(desde, a_texto(inicio_dia_peru(DIAS_GRAFICO - 1)), ayer)
    todos = repositorio.turnos_desde(base)
    en_rango = [t for t in todos if t["creado_en"] >= desde]

    # ---- Tarjetas ------------------------------------------------------
    por_estado = defaultdict(int)
    for t in en_rango:
        por_estado[t["estado"]] += 1
    emitidos_ayer = sum(1 for t in todos if ayer <= t["creado_en"] < hoy)

    esperas = [s for s in map(_espera, en_rango) if s is not None]
    atenciones = [s for s in map(_atencion, en_rango) if s is not None]

    # ---- Gráfico: emitidos y atendidos por día (hora de Perú) ---------
    conteo_por_dia = defaultdict(lambda: {"emitidos": 0, "atendidos": 0})
    for t in todos:
        dia = conteo_por_dia[fecha_peru(de_texto(t["creado_en"]))]
        dia["emitidos"] += 1
        if t["estado"] == "atendido":
            dia["atendidos"] += 1
    por_dia = []
    for dias_atras in range(DIAS_GRAFICO - 1, -1, -1):  # del más antiguo a hoy
        fecha = fecha_peru(inicio_dia_peru(dias_atras))
        por_dia.append({"fecha": fecha, **conteo_por_dia[fecha]})

    # ---- Por servicio: atendidos y tiempos promedio --------------------
    por_servicio = defaultdict(list)
    for t in en_rango:
        if t["estado"] == "atendido":
            por_servicio[t["servicio"]].append(t)
    filas_servicio = sorted(
        (
            {
                "servicio": nombre,
                "atendidos": len(turnos),
                "esperaMin": _minutos([s for s in map(_espera, turnos) if s is not None]),
                "atencionMin": _minutos([s for s in map(_atencion, turnos) if s is not None]),
            }
            for nombre, turnos in por_servicio.items()
        ),
        key=lambda fila: fila["atendidos"],
        reverse=True,
    )

    return {
        "rango": rango,
        "emitidos": len(en_rango),
        "atendidos": por_estado["atendido"],
        "cancelados": por_estado["cancelado"],
        "emitidosAyer": emitidos_ayer,
        "esperaPromedioMin": _minutos(esperas),
        "atencionPromedioMin": _minutos(atenciones),
        "porDia": por_dia,
        "porServicio": filas_servicio,
    }
