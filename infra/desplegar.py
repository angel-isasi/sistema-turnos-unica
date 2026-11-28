"""Despliegue del backend en AWS (usa tu AWS CLI ya configurado).

    python infra/desplegar.py crear       crea o actualiza la pila, sube el código y carga la demo
    python infra/desplegar.py codigo      solo vuelve a empaquetar y subir el código
    python infra/desplegar.py reiniciar   reinicia los datos de la demo ahora
    python infra/desplegar.py estado      muestra la URL, si responde, el freno y los costos
    python infra/desplegar.py costos      gasto real del mes y consumo del nivel gratuito
    python infra/desplegar.py reactivar   suelta el freno de emergencia (ver infra/plantilla.yaml)
    python infra/desplegar.py borrar      borra todo (tabla incluida)

La clave de los JWT se genera la primera vez y se guarda en infra/.secretos.json
(no va al repo). El paquete se arma para Linux x86_64 / Python 3.13, que es el
runtime de la Lambda, aunque lo corras desde Windows.
"""

import json
import secrets
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

PILA = "turnos-unica"
REGION = "us-east-1"
FUNCION = "turnos-unica-api"
CORS = "https://sistema-turnos-unica.vercel.app"

RAIZ = Path(__file__).resolve().parent.parent
BACKEND = RAIZ / "backend"
INFRA = RAIZ / "infra"
BUILD = INFRA / "build"
SECRETOS = INFRA / ".secretos.json"

# Lo que no viaja en el paquete: boto3 ya viene en el runtime de Lambda.
SIN_EMPAQUETAR = {"boto3"}
SOLO_LOCAL = {"dev_local.py"}


def aws(*args: str, capturar: bool = True) -> str:
    resultado = subprocess.run(
        ["aws", *args, "--region", REGION],
        check=True, text=True, capture_output=capturar,
    )
    return (resultado.stdout or "").strip()


def secretos() -> dict:
    datos = json.loads(SECRETOS.read_text()) if SECRETOS.exists() else {}
    if "jwt_secret" not in datos:
        datos["jwt_secret"] = secrets.token_urlsafe(48)
        SECRETOS.write_text(json.dumps(datos, indent=2))
    return datos


def empaquetar() -> Path:
    paquete = BUILD / "paquete"
    shutil.rmtree(BUILD, ignore_errors=True)
    paquete.mkdir(parents=True)

    requisitos = BUILD / "requisitos.txt"
    lineas = (BACKEND / "requirements.txt").read_text().splitlines()
    requisitos.write_text("\n".join(
        l for l in lineas
        if l.strip() and not l.startswith("#") and l.split("==")[0].strip() not in SIN_EMPAQUETAR
    ))
    print("Instalando dependencias para Linux x86_64 / Python 3.13…")
    subprocess.run([
        sys.executable, "-m", "pip", "install", "-q", "-r", str(requisitos),
        "--target", str(paquete), "--platform", "manylinux2014_x86_64",
        "--implementation", "cp", "--python-version", "3.13", "--only-binary=:all:",
    ], check=True)

    for archivo in BACKEND.glob("*.py"):
        if archivo.name not in SOLO_LOCAL:
            shutil.copy2(archivo, paquete / archivo.name)

    zip_path = BUILD / "funcion.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for ruta in sorted(paquete.rglob("*")):
            if ruta.is_file() and "__pycache__" not in ruta.parts:
                zf.write(ruta, ruta.relative_to(paquete))
    print(f"Paquete listo: {zip_path.stat().st_size / 1e6:.1f} MB")
    return zip_path


def subir_codigo():
    zip_path = empaquetar()
    aws("lambda", "wait", "function-updated", "--function-name", FUNCION)
    aws("lambda", "update-function-code", "--function-name", FUNCION,
        "--zip-file", f"fileb://{zip_path}")
    aws("lambda", "wait", "function-updated", "--function-name", FUNCION)
    print("Código subido.")


def url_api() -> str:
    return aws("cloudformation", "describe-stacks", "--stack-name", PILA,
               "--query", "Stacks[0].Outputs[?OutputKey=='ApiUrl'].OutputValue", "--output", "text")


def reiniciar():
    salida = BUILD / "respuesta.json"
    BUILD.mkdir(parents=True, exist_ok=True)
    print("Reiniciando la demo (tarda alrededor de un minuto)…")
    aws("lambda", "invoke", "--function-name", FUNCION, "--cli-read-timeout", "180",
        "--cli-binary-format", "raw-in-base64-out",
        "--payload", json.dumps({"accion": "reiniciar-demo"}), str(salida))
    print("Resultado:", salida.read_text())


def crear():
    datos = secretos()
    print(f"Desplegando la pila {PILA}…")
    aws("cloudformation", "deploy", "--stack-name", PILA,
        "--template-file", str(INFRA / "plantilla.yaml"),
        "--capabilities", "CAPABILITY_IAM", "--no-fail-on-empty-changeset",
        "--parameter-overrides", f"JwtSecret={datos['jwt_secret']}", f"CorsOrigins={CORS}",
        capturar=False)
    subir_codigo()
    reiniciar()
    print("\nURL de la API (va en VITE_API_URL en Vercel):", url_api())


def estado():
    url = url_api()
    print("URL:", url)
    try:
        with urllib.request.urlopen(url, timeout=20) as r:
            print("Responde:", r.status, r.read().decode())
    except Exception as e:  # noqa: BLE001
        print("No responde:", e)
    concurrencia = aws("lambda", "get-function-concurrency", "--function-name", FUNCION,
                       "--query", "ReservedConcurrentExecutions", "--output", "text")
    frenada = concurrencia == "0"
    print("Freno de emergencia:", "ACTIVO (usa 'reactivar')" if frenada else "sin activar")
    print()
    costos()


def costos():
    """Gasto real del mes y consumo del nivel gratuito. Usa solo APIs gratis
    (Budgets y Free Tier); Cost Explorer cobra USD 0,01 por consulta."""
    cuenta = aws("sts", "get-caller-identity", "--query", "Account", "--output", "text")
    presupuestos = json.loads(aws("budgets", "describe-budgets", "--account-id", cuenta,
                                  "--output", "json")).get("Budgets", [])
    if not presupuestos:
        print("AVISO: no hay ningún presupuesto con alerta de gasto en la cuenta.")
    for p in presupuestos:
        gasto = p.get("CalculatedSpend", {})
        real = float(gasto.get("ActualSpend", {}).get("Amount", 0))
        pronostico = float(gasto.get("ForecastedSpend", {}).get("Amount", 0))
        print(f"Presupuesto '{p['BudgetName']}': gastado USD {real:.2f}, "
              f"pronóstico del mes USD {pronostico:.2f}")
        if real > 0:
            print("  ¡ATENCIÓN! Hay gasto real este mes.")

    usos = json.loads(aws("freetier", "get-free-tier-usage", "--output", "json"))["freeTierUsages"]
    print("\nNivel gratuito (pronóstico del mes / límite):")
    for u in sorted(usos, key=lambda u: -u["forecastedUsageAmount"] / (u["limit"] or 1)):
        porcentaje = 100 * u["forecastedUsageAmount"] / (u["limit"] or 1)
        if porcentaje >= 1:
            marca = "  <-- cerca del límite" if porcentaje >= 80 else ""
            print(f"  {porcentaje:5.1f}%  {u['service']} · {u['usageType']}{marca}")


def reactivar():
    aws("lambda", "delete-function-concurrency", "--function-name", FUNCION)
    print("API reactivada.")


def borrar():
    aws("cloudformation", "delete-stack", "--stack-name", PILA)
    aws("cloudformation", "wait", "stack-delete-complete", "--stack-name", PILA)
    print("Pila borrada.")


COMANDOS = {
    "crear": crear, "codigo": subir_codigo, "reiniciar": reiniciar,
    "estado": estado, "costos": costos, "reactivar": reactivar, "borrar": borrar,
}

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in COMANDOS:
        print(__doc__)
        sys.exit(1)
    COMANDOS[sys.argv[1]]()
