"""Paridad del esqueleto: código de salida + IDs de líneas FALLA:, no texto literal.

En casos.json v1, canon es SHA-256 de los bytes de verificar.py. sha256 es
SHA-256 del JSON sin el campo sha256, con claves ordenadas, UTF-8 sin escapes
ASCII forzados y separadores compactos (",", ":"). Cada archivo contiene texto
UTF-8 literal o {texto, repetir, veces} para el relleno de los casos de tope.
git.init:false deja un directorio sin inicializar; git.add rastrea cada archivo
como git add normal: queda en el disco y en el índice. La clave opcional git.solo_indice
(subconjunto de git.add) lo deja únicamente en el índice (blob + update-index; el archivo
nunca se escribe en disco), p. ej. un archivo de secretos. git.indice_corrupto:true
crea un índice inválido en un repo inicializado sin git.add. Cada ID debe ser un
slug ASCII en minúsculas: [a-z0-9][a-z0-9-]* con al menos una letra a-z.
En un caso con salida 0 (p. ej. remoto-barra), reglas etiqueta la regresión;
no debe haber FALLA:.

Requiere Git y Python 3; para --lang js, también Node. La copia recibe solo la
ruta del repo. Salidas del runner: 0 paridad, 1 divergencia, 2 error de ejecución.
ROJO solo informa el ID del caso, códigos, reglas y conteos. Los IDs inválidos
se identifican solo por los primeros 12 hex de su SHA-256. El runner no imprime
rutas ni salida del verificador.
"""

import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

AQUI = Path(__file__).resolve().parent
PREFIJO = "FALLA: "
PATRONES = {
    "tope": r"AGENTS\.md supera el tope\b",
    "centro": r"AGENTS\.md sin la sección ['«]## Centro\b",
    "engram": r"engram\.json (?:ilegible:|no existe\b|no coincide\b|sin remoto\b)",
    "plantilla-log": r"odd/tasks/_plantilla\.md sin ['«]## Log\b",
    "secretos-variantes": (
        r"\.gitignore no ignora (?:'\.env\.\*'(?: \(probado con \.env\.production\))?"
        r"|'\.env\.production')(?:; cantidad=[0-9]+)?$"
    ),
    "secreto-rastreado": r"archivo de secretos ya rastreado:",
    "indice-git": r"indice-git:",
    "no-es-repo": r".+ no es un repositorio Git\b",
}
REGLAS = set(PATRONES) | {"remoto-barra"}


class ParserParidad(argparse.ArgumentParser):
    def error(self, _message):
        super().error("argumentos inválidos")

    def error_verificador_ausente(self):
        super().error("no existe el verificador")


class IDInvalido(ValueError):
    def __init__(self, valor):
        texto = valor if isinstance(valor, str) else json.dumps(
            valor, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        self.huella = sha256(texto.encode("utf-8", errors="surrogatepass")).hexdigest()[:12]


def validar_id(valor):
    if (not isinstance(valor, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", valor)
            or not re.search(r"[a-z]", valor)):
        raise IDInvalido(valor)
    return valor


def cargar_casos():
    datos = json.loads((AQUI / "casos.json").read_bytes())
    if datos["version"] != 1:
        raise ValueError("versión de casos.json no admitida")
    esperado = datos.pop("sha256")
    contenido = json.dumps(datos, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    if sha256(contenido.encode("utf-8")).hexdigest() != esperado:
        raise ValueError("SHA-256 de casos.json no coincide")
    # Freshness of the canon is only checkable where the canon file sits next to the runner.
    # A vendored copy carries the recorded hash and must still run offline (judge/worker finding).
    canon_file = AQUI.parent / "verificar.py"
    hay_canon = canon_file.is_file()
    if hay_canon and sha256(canon_file.read_bytes()).hexdigest() != datos["canon"]:
        raise ValueError("SHA-256 de verificar.py no coincide con casos.json")

    casos = datos["casos"]
    ids = [validar_id(caso["id"]) for caso in casos]
    if not hay_canon:
        print("AVISO: sin verificar.py adyacente; se usa el hash del canon registrado en casos.json")
    if not ids or len(set(ids)) != len(ids):
        raise ValueError("casos.json sin casos o con IDs repetidos")
    for caso in casos:
        reglas = set(caso["reglas"])
        salida = caso["salida"]
        if (reglas - REGLAS or salida not in (0, 1)
                or (salida == 1 and (not reglas or "remoto-barra" in reglas))):
            raise ValueError(f"{caso['id']}: reglas o salida inválidas")
    return casos


def entorno_git(raiz):
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("GIT_", "PYTHON")) and k not in ("NODE_OPTIONS", "NODE_PATH")}
    return {**env, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "core.excludesFile",
            "GIT_CONFIG_VALUE_0": os.devnull, "GIT_CEILING_DIRECTORIES": str(raiz)}


def correr_caso(caso, comando):
    with TemporaryDirectory(prefix="esqueleto-paridad-") as tmp:
        raiz = Path(tmp).resolve()
        repo = raiz / "repo"
        repo.mkdir()
        env = entorno_git(raiz)

        def git(*args, entrada=None):
            return subprocess.run(["git", *args], cwd=repo, env=env, check=True, input=entrada,
                                  capture_output=True, encoding="utf-8", timeout=30)

        estado = caso["git"]
        # Solo los de git.solo_indice viven únicamente en el índice; el resto de git.add va a disco.
        solo_indice = set(estado.get("solo_indice", []))
        if not solo_indice <= set(estado["add"]):
            raise ValueError("git.solo_indice debe ser subconjunto de git.add")
        contenidos = {}
        for nombre, valor in caso["archivos"].items():
            ruta = Path(nombre)
            if not ruta.parts or ruta.anchor or ".." in ruta.parts or ".git" in ruta.parts:
                raise ValueError("ruta de fixture inválida")
            texto = valor if isinstance(valor, str) else valor["texto"] + valor["repetir"] * valor["veces"]
            contenidos[nombre] = texto
            if nombre in solo_indice:
                continue
            destino = repo / ruta
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_bytes(texto.encode("utf-8"))

        if estado.get("init", True):
            git("init", "--quiet", "--template=")
            for nombre, url in estado["remotes"].items():
                git("remote", "add", "--", nombre, url)
            añadidos = estado["add"]
            if añadidos:
                if not set(añadidos).issubset(caso["archivos"]):
                    raise ValueError("git.add solo admite archivos del fixture")
                for nombre in añadidos:
                    blob = git("hash-object", "-w", "--stdin", entrada=contenidos[nombre]).stdout.strip()
                    git("update-index", "--add", "--cacheinfo", f"100644,{blob},{nombre}")
            if estado.get("indice_corrupto"):
                with (repo / ".git/index").open("xb") as indice:
                    indice.write(b"not a valid Git index\n")
        elif estado["remotes"] or estado["add"]:
            raise ValueError("un caso sin repo no admite remotos ni git.add")

        return subprocess.run([*comando, str(repo)], cwd=repo, env=env,
                              capture_output=True, encoding="utf-8", timeout=30)


def regla_de_linea(linea):
    if linea.startswith(PREFIJO):
        mensaje = linea.splitlines()[0][len(PREFIJO):]
        return next((r for r, patron in PATRONES.items() if re.match(patron, mensaje)), None)
    return None


def diferencias(caso, resultado):
    # Para casos positivos, reglas nombra la capacidad, no una FALLA: esperada.
    esperadas = set(caso["reglas"]) if caso["salida"] else set()
    conteos = Counter()
    sin_id = 0
    for texto in (resultado.stdout, resultado.stderr):
        for linea in texto.splitlines():
            if linea.startswith(PREFIJO):
                regla = regla_de_linea(linea)
                if regla is None:
                    sin_id += 1
                else:
                    conteos[regla] += 1

    vistas = set(conteos)
    cambios = []
    if resultado.returncode != caso["salida"]:
        cambios.append(f"salida esperada {caso['salida']}, obtenida {resultado.returncode}")
    if esperadas - vistas:
        cambios.append("faltan FALLA: " + ", ".join(sorted(esperadas - vistas)))
    if vistas - esperadas:
        cambios.append("FALLA: inesperadas: " + ", ".join(sorted(vistas - esperadas)))
    if sin_id:
        cambios.append(f"líneas sin ID: {sin_id}")
    if cambios and conteos:
        cambios.append("reglas vistas: " + ", ".join(f"{regla}={conteos[regla]}" for regla in sorted(conteos)))
    return cambios


def main():
    parser = ParserParidad(prog="ejecutar.py", description="Compara un verificador con los casos del canon.",
                           epilog="Los informes no muestran rutas ni salida del verificador. "
                                  "Los IDs requieren al menos una letra ASCII minúscula; "
                                  "si son inválidos, solo se muestra su huella.")
    parser.add_argument("script", type=Path, help="ruta al verificador que se probará")
    parser.add_argument("--lang", choices=("py", "js"), required=True,
                        help="intérprete de la copia: Python o Node")
    args = parser.parse_args()
    script = args.script.expanduser().resolve()
    if not script.is_file():
        parser.error_verificador_ausente()
    interprete = [sys.executable, "-B"] if args.lang == "py" else ["node"]
    comando = [*interprete, str(script)]

    id_caso = None
    try:
        casos = cargar_casos()
        fallidos = 0
        for caso in casos:
            # El ID se valida pero NUNCA se imprime: un slug válido todavía puede
            # contener un nombre de cuenta o un teléfono con prefijo de texto.
            # ROJO y ERROR identifican el caso sólo por su huella de 12 hex.
            id_caso = validar_id(caso["id"])
            huella_caso = sha256(id_caso.encode("utf-8")).hexdigest()[:12]
            resultado = correr_caso(caso, comando)
            cambios = diferencias(caso, resultado)
            if cambios:
                fallidos += 1
                objetivo = ", ".join(caso["reglas"]) or "control conforme"
                print(f"ROJO sha256={huella_caso} [{objetivo}]: " + "; ".join(cambios))
    except IDInvalido as exc:
        print(f"ERROR ID inválido: sha256={exc.huella}", file=sys.stderr)
        return 2
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        if id_caso is None:
            print("ERROR fixture: no se pudo leer o validar", file=sys.stderr)
        else:
            print(f"ERROR sha256={huella_caso}: no se pudo ejecutar el caso", file=sys.stderr)
        return 2

    print(f"Paridad: {len(casos) - fallidos}/{len(casos)} casos")
    return int(fallidos > 0)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        print("ERROR: no se pudo completar la paridad", file=sys.stderr)
        sys.exit(1)
