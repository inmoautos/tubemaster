"""Paridad del esqueleto: código de salida + IDs de líneas FALLA:, no texto literal.

En casos.json v1, canon es SHA-256 de los bytes de verificar.py. sha256 es
SHA-256 del JSON sin el campo sha256, con claves ordenadas, UTF-8 sin escapes
ASCII forzados y separadores compactos (",", ":"). Cada archivo contiene texto
UTF-8 literal o {texto, repetir, veces} para el relleno de los casos de tope.
git.init:false deja un directorio sin inicializar; git.add fuerza el agregado
para probar archivos ignorados pero ya rastreados. git.indice_corrupto:true
crea un índice inválido en un repo inicializado sin git.add. Cada ID debe ser un
slug ASCII en minúsculas: [a-z0-9][a-z0-9-]*. En un caso con salida 0
(p. ej. remoto-barra), reglas etiqueta la regresión; no debe haber FALLA:.

Requiere Git y Python 3; para --lang js, también Node. La copia recibe solo la
ruta del repo. Salidas del runner: 0 paridad, 1 divergencia, 2 error de ejecución.
El texto libre se resume con líneas, reglas reconocidas y un prefijo SHA-256.
ESQUELETO_DIAGNOSTICO_COMPLETO=1 muestra detalle enmascarado solo en local, nunca
en CI. El stderr del verificador bajo ROJO siempre se resume.
"""

import argparse
from getpass import getuser
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import traceback

AQUI = Path(__file__).resolve().parent
PREFIJO = "FALLA: "
PATRONES = {
    "tope": r"AGENTS\.md supera el tope\b",
    "centro": r"AGENTS\.md sin la sección ['«]## Centro\b",
    "engram": r"engram\.json (?:ilegible:|no existe\b|no coincide\b|sin remoto\b)",
    "plantilla-log": r"odd/tasks/_plantilla\.md sin ['«]## Log\b",
    "secretos-variantes": (
        r"\.gitignore no ignora (?:'\.env\.\*'(?: \(probado con \.env\.production\))?"
        r"|'\.env\.production')$"
    ),
    "secreto-rastreado": r"archivo de secretos ya rastreado:",
    "indice-git": r"indice-git:",
    "no-es-repo": r".+ no es un repositorio Git\b",
}
REGLAS = set(PATRONES) | {"remoto-barra"}


SEGMENTO_SEGURO = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,39}")
AVISO_DIAGNOSTICO = "ESQUELETO_DIAGNOSTICO_COMPLETO=1: detalle enmascarado solo para uso local, nunca en CI."


# El runner debe funcionar sin verificar.py adyacente; mantener estas funciones iguales al canon.
def modo_completo():
    return os.environ.get("ESQUELETO_DIAGNOSTICO_COMPLETO") == "1"


def usuario_actual():
    try:
        return getuser()
    except (ImportError, KeyError, OSError):
        return None


def ruta_visible(ruta):
    if modo_completo():
        return redactar_diagnostico(str(ruta))
    ruta = ruta.as_posix() if isinstance(ruta, Path) else ruta
    raiz = "/" if ruta.startswith("/") else ""
    partes = ruta.lstrip("/")
    usuario = usuario_actual()
    return raiz + ("/".join(
        segmento if usuario and segmento != usuario and SEGMENTO_SEGURO.fullmatch(segmento) else "<seg>"
        for segmento in partes.split("/")
    ) if partes else "")


def resumir_diagnostico(texto, reglas=(), *, cantidad=None):
    ids = ",".join(sorted(set(reglas))) or "-"
    huella = sha256(texto.encode("utf-8", errors="surrogatepass")).hexdigest()[:12]
    lineas = len(texto.splitlines()) if cantidad is None else cantidad
    return f"líneas={lineas} reglas={ids} sha256={huella}"


def diagnostico(texto, reglas=()):
    return redactar_diagnostico(texto) if modo_completo() else resumir_diagnostico(texto, reglas)


def redactar_diagnostico(texto):
    """Segunda capa para el detalle local; no modifica los datos que se validan."""
    inicio = r"(?<![^\s'\"=:(\[<{])"
    fin = r"(?=$|[/\\\s'\":)\]}>;,])"
    try:
        casa = Path.home()
    except RuntimeError:
        pass
    else:
        if casa.is_absolute() and casa != Path(casa.anchor):
            texto = re.sub(inicio + re.escape(str(casa)) + fin, "~", texto)

    texto = re.sub(r"[\w%+-]+(?:[.'][\w%+-]+)*@[\w-]+(?:\.[\w-]+)*", "<correo>", texto)
    usuario = usuario_actual()
    if usuario:
        cuenta = re.escape(usuario)
        # Un nombre suelto en prosa no es un segmento: debe haber una barra a un lado.
        texto = re.sub(rf"(?<=[/\\]){cuenta}{fin}|{inicio}{cuenta}(?=[/\\])", "<usuario>", texto)

    # Siete dígitos o más; los espacios no incluyen saltos de línea.
    return re.sub(r"(?:\+ *)?(?:\( *)?\d(?:[ .()-]*\d){6,}\)?", "<telefono>", texto)

class ParserParidad(argparse.ArgumentParser):
    def error(self, message):
        super().error(diagnostico(message, reglas_vistas(message)))

    def error_ruta(self, ruta):
        super().error(f"no existe el verificador: {ruta_visible(ruta)}")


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
    if canon_file.is_file():
        if sha256(canon_file.read_bytes()).hexdigest() != datos["canon"]:
            raise ValueError("SHA-256 de verificar.py no coincide con casos.json")
    else:
        print("AVISO: sin verificar.py adyacente; se usa el hash del canon registrado en casos.json")

    casos = datos["casos"]
    ids = [caso["id"] for caso in casos]
    if any(not isinstance(id_caso, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", id_caso)
           for id_caso in ids):
        raise ValueError("ID inválido en casos.json (se esperaba un slug ASCII en minúsculas)")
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

        def git(*args):
            subprocess.run(["git", *args], cwd=repo, env=env, check=True,
                           capture_output=True, encoding="utf-8", timeout=30)

        for nombre, valor in caso["archivos"].items():
            ruta = Path(nombre)
            if not ruta.parts or ruta.anchor or ".." in ruta.parts or ".git" in ruta.parts:
                raise ValueError(f"ruta de fixture inválida: {nombre}")
            destino = repo / ruta
            destino.parent.mkdir(parents=True, exist_ok=True)
            texto = valor if isinstance(valor, str) else valor["texto"] + valor["repetir"] * valor["veces"]
            destino.write_bytes(texto.encode("utf-8"))

        estado = caso["git"]
        if estado.get("init", True):
            git("init", "--quiet", "--template=")
            for nombre, url in estado["remotes"].items():
                git("remote", "add", "--", nombre, url)
            añadidos = estado["add"]
            if añadidos:
                if not set(añadidos).issubset(caso["archivos"]):
                    raise ValueError("git.add solo admite archivos del fixture")
                git("--literal-pathspecs", "add", "--force", "--", *añadidos)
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


def reglas_vistas(texto):
    return {regla for linea in texto.splitlines() if (regla := regla_de_linea(linea))}


def diferencias(caso, resultado):
    # Para casos positivos, reglas nombra la capacidad, no una FALLA: esperada.
    esperadas = set(caso["reglas"]) if caso["salida"] else set()
    vistas = set()
    sin_id_stdout, sin_id_stderr = [], []
    for texto, desconocidas in ((resultado.stdout, sin_id_stdout), (resultado.stderr, sin_id_stderr)):
        for linea in texto.splitlines(keepends=True):
            if linea.startswith(PREFIJO):
                regla = regla_de_linea(linea)
                if regla is None:
                    desconocidas.append(linea)
                else:
                    vistas.add(regla)

    cambios = []
    if resultado.returncode != caso["salida"]:
        cambios.append(f"salida esperada {caso['salida']}, obtenida {resultado.returncode}")
    if esperadas - vistas:
        cambios.append("faltan FALLA: " + ", ".join(sorted(esperadas - vistas)))
    if vistas - esperadas:
        cambios.append("FALLA: inesperadas: " + ", ".join(sorted(vistas - esperadas)))
    desconocidas = sin_id_stdout + sin_id_stderr
    if desconocidas:
        if modo_completo():
            detalles = [redactar_diagnostico(linea.splitlines()[0]) for linea in sin_id_stdout]
            if sin_id_stderr:
                detalles.append("stderr: " + resumir_diagnostico("".join(sin_id_stderr)))
            detalle = "; ".join(detalles)
        else:
            # Al unir flujos, el último renglón de stdout puede no terminar en salto.
            detalle = resumir_diagnostico("".join(desconocidas), cantidad=len(desconocidas))
        cambios.append("líneas sin ID: " + detalle)
    return cambios


def main():
    parser = ParserParidad(prog="ejecutar.py", description="Compara un verificador con los casos del canon.",
                           epilog=AVISO_DIAGNOSTICO + " El stderr del verificador se resume siempre.")
    parser.add_argument("script", type=Path, help="ruta al verificador que se probará")
    parser.add_argument("--lang", choices=("py", "js"), required=True,
                        help="intérprete de la copia: Python o Node")
    args = parser.parse_args()
    script = args.script.expanduser().resolve()
    if not script.is_file():
        parser.error_ruta(script)
    interprete = [sys.executable, "-B"] if args.lang == "py" else ["node"]
    comando = [*interprete, str(script)]

    contexto = "casos.json"
    try:
        casos = cargar_casos()
        fallidos = 0
        for caso in casos:
            contexto = caso["id"]
            resultado = correr_caso(caso, comando)
            cambios = diferencias(caso, resultado)
            if cambios:
                fallidos += 1
                objetivo = ", ".join(caso["reglas"]) or "control conforme"
                print(f"ROJO {contexto} [{objetivo}]: " + "; ".join(cambios))
                if resultado.stderr:
                    print(resumir_diagnostico(resultado.stderr, reglas_vistas(resultado.stderr)), file=sys.stderr)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        detalle = exc.stderr if isinstance(exc, subprocess.CalledProcessError) and exc.stderr else ""
        if modo_completo():
            detalle = detalle.strip()
        mensaje = str(exc)
        reglas = reglas_vistas(mensaje) | reglas_vistas(detalle)
        if detalle:
            mensaje += f": {detalle}"
        print(f"ERROR {contexto}: {diagnostico(mensaje, reglas)}", file=sys.stderr)
        return 2

    print(f"Paridad: {len(casos) - fallidos}/{len(casos)} casos")
    return int(fallidos > 0)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        detalle = traceback.format_exc()
        print(diagnostico(detalle, reglas_vistas(detalle)), end="" if modo_completo() else "\n", file=sys.stderr)
        sys.exit(1)
