# Vendored from _meta/canon/esqueleto-repo/verificar.py; canon SHA-256: ec989c937c431995bbe24806512cb0e1d785216c82dd082e3e1ded2aa0915a6a
"""Check a repo against the inheritable skeleton (E4). Read-only.

Usage: python3 -B skeleton.py <repo> [--remote owner/name], or skeleton.py --self-test.
Verification exits 0 on success and 1 on failure. Without --remote, a match
against any configured Git remote is accepted.
Caps follow _meta/config/topes-documentos.json (AGENTS.md: 120 lines, 12000 bytes).
EXENCIÓN lists waivers in the inline registry. Only 'centro' and 'engram'
identity checks may be waived; the registry and presence of engram.json are required.
FALLA: indice-git means Git could not list the tracked files to check for secrets.
Tracked secret names are exempt only when their final suffix is .example (case-insensitive).
Free-text diagnostics report line counts, rule IDs and a 12-digit SHA-256 prefix by default.
ESQUELETO_DIAGNOSTICO_COMPLETO=1 enables masked details for local runs only, never CI.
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
import traceback

TOPE_FILAS = 120
TOPE_BYTES = 12000
REGLAS_EXIMIBLES = ("centro", "engram")
ID_REMOTO = re.compile(r"[\w.-]+/[\w.-]+")
EXENCIONES = {
    "inmoautos/segundo-cerebro-brain": {
        "razon": (
            "El Segundo Cerebro es el Centro: una sección «## Centro» sería un puntero "
            "circular a sí mismo y un engram.json en la raíz duplicaría la identidad "
            "ya derivada del remoto Git."
        ),
        "fecha": "2026-12-13",
        "decision": "Allan 13-dic: Eximir con razón registrada (Recomendado)",
        "reglas_exentas": ["centro", "engram"],
    },
}


SEGMENTO_SEGURO = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,39}")
AVISO_DIAGNOSTICO = "ESQUELETO_DIAGNOSTICO_COMPLETO=1: detalle enmascarado solo para uso local, nunca en CI."


# Mantener las funciones de salida iguales al canon y a paridad/ejecutar.py.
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


class ParserEsqueleto(argparse.ArgumentParser):
    def error(self, message):
        super().error(diagnostico(message))


def es_repo(repo):
    """True when `repo` is inside a Git work tree. Checked before any git-dependent rule."""
    r = subprocess.run(["git", "-C", str(repo), "rev-parse", "--show-toplevel"], capture_output=True)
    return r.returncode == 0


def remotos(repo):
    git = ["git", "-C", str(repo), "remote"]
    nombres = subprocess.run(git, capture_output=True, text=True)
    if nombres.returncode != 0:
        return set()
    encontrados = set()
    for nombre in nombres.stdout.splitlines():
        urls = subprocess.run([*git, "get-url", "--all", nombre], capture_output=True, text=True)
        if urls.returncode != 0:
            continue
        for url in urls.stdout.splitlines():
            m = re.search(r"(?:^|[:/])([\w.-]+/[\w.-]+?)(?:\.git)?/?$", url)
            if m:
                encontrados.add(m.group(1))
    return encontrados


def encabezado_centro(texto):
    """True when a real '## Centro' heading exists outside fenced code blocks."""
    cerca = False
    for linea in texto.splitlines():
        if re.match(r"^\s*(?:```|~~~)", linea):
            cerca = not cerca
            continue
        if not cerca and re.match(r"^## Centro(\s|$|[—:-])", linea):
            return True
    return False


def cargar_exenciones():
    registro = EXENCIONES
    if not isinstance(registro, dict):
        raise ValueError("se esperaba un registro por remoto")
    for clave, entrada in registro.items():
        if not isinstance(clave, str) or not ID_REMOTO.fullmatch(clave) or not isinstance(entrada, dict):
            raise ValueError("entrada inválida")
        for campo in ("razon", "fecha", "decision"):
            valor = entrada.get(campo)
            if not isinstance(valor, str) or not valor.strip():
                raise ValueError(f"campo inválido: {campo}")
        reglas = entrada.get("reglas_exentas")
        if not isinstance(reglas, list) or not reglas or any(r not in REGLAS_EXIMIBLES for r in reglas):
            raise ValueError("reglas_exentas inválidas")
    return registro


def leer_engram(repo):
    try:
        engram = json.loads((repo / "engram.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}, "engram.json no existe"
    except (OSError, ValueError) as exc:
        return {}, f"engram.json ilegible: {diagnostico(str(exc), ('engram',))}"
    if not isinstance(engram, dict):
        return {}, "engram.json ilegible: se esperaba un objeto"
    return engram, ""


def revisar(repo, esperado, reglas_exentas, engram, error_engram):
    fallas = []
    agents = repo / "AGENTS.md"
    if not agents.is_file():
        fallas.append("AGENTS.md no existe")
    else:
        datos = agents.read_bytes()
        filas = len(datos.decode("utf-8").splitlines())
        if filas > TOPE_FILAS or len(datos) > TOPE_BYTES:
            fallas.append(f"AGENTS.md supera el tope: {filas} filas, {len(datos)} bytes")
        texto = datos.decode("utf-8")
        if "centro" not in reglas_exentas and (not encabezado_centro(texto) or "Segundo Cerebro" not in texto):
            fallas.append("AGENTS.md sin la sección '## Centro' que apunta al Segundo Cerebro")
    if error_engram:
        fallas.append(error_engram)
    elif "engram" not in reglas_exentas:
        if not esperado:
            fallas.append("engram.json no coincide con ningún remoto configurado")
        elif engram.get("remote") != esperado or engram.get("project") != esperado.split("/")[-1]:
            detalle = diagnostico(f"'{esperado}'", ("engram",))
            fallas.append(f"engram.json no coincide con el remoto {detalle}")
    plantilla = repo / "odd/tasks/_plantilla.md"
    texto = plantilla.read_text(encoding="utf-8") if plantilla.is_file() else ""
    for titulo in ("## Specs", "## Tasks", "## Log"):
        if titulo not in texto:
            fallas.append(f"odd/tasks/_plantilla.md sin '{titulo}'")
    fallas += revisar_secretos(repo)
    return fallas


def ignorado(repo, nombre):
    """True when git would ignore `nombre` in `repo` (path only; the file is never read)."""
    r = subprocess.run(["git", "-C", str(repo), "check-ignore", "-q", "--no-index", "--", nombre],
                       capture_output=True)
    return r.returncode == 0


def rastreados_secretos(repo):
    """Tracked secret env files, excluding the versionable examples. Names only, never contents."""
    base = ".env"
    r = subprocess.run(["git", "-C", str(repo), "ls-files", "-z"],
                       check=True, capture_output=True, text=True)
    salida = []
    for ruta in r.stdout.split("\0"):
        nombre = ruta.rsplit("/", 1)[-1].lower()
        if nombre.startswith(base) and not nombre.endswith(".example"):
            salida.append(ruta)
    return salida


def revisar_secretos(repo):
    """Every repo must ignore its secrets file and variants, but keep the example tracked."""
    base = ".env"
    fallas = []
    if not (repo / ".gitignore").is_file():
        return [".gitignore no existe: debe ignorar " + base + " y " + base + ".*"]
    for nombre, patron in ((base, base), (base + ".local", base + ".*"), (base + ".production", base + ".*")):
        if not ignorado(repo, nombre):
            fallas.append(f".gitignore no ignora '{patron}' (probado con {nombre})")
    if ignorado(repo, base + ".example"):
        fallas.append(f".gitignore ignora '{base}.example' (debe poder versionarse)")
    try:
        rastreados = rastreados_secretos(repo)
    except subprocess.CalledProcessError:
        fallas.append("indice-git: git ls-files falló; no se pudieron comprobar los archivos rastreados")
    else:
        fallas.extend(f"archivo de secretos ya rastreado: {ruta_visible(ruta)}" for ruta in rastreados)
    return fallas


def main(argv):
    parser = ParserEsqueleto(
        prog="skeleton.py",
        description="Verifica el esqueleto heredable de un repositorio.",
        epilog="FALLA: indice-git indica que Git no pudo listar los archivos rastreados. " + AVISO_DIAGNOSTICO,
    )
    parser.add_argument("repo", type=Path, nargs="?", help="ruta al repositorio")
    modo = parser.add_mutually_exclusive_group()
    modo.add_argument("--remote", metavar="owner/name", help="identidad del repositorio; si se omite, usa Git")
    modo.add_argument("--self-test", action="store_true", help="ejecuta pruebas en repositorios temporales")
    args = parser.parse_args(argv)
    if args.self_test:
        if args.repo is not None:
            parser.error("--self-test no acepta un repositorio")
        return self_test()
    if args.repo is None:
        parser.error("indica la ruta al repositorio o usa --self-test")
    if args.remote is not None and not ID_REMOTO.fullmatch(args.remote):
        parser.error("--remote debe usar el formato owner/name")

    repo = args.repo
    if not repo.is_dir():
        print(f"FALLA: {ruta_visible(repo)} no es un directorio")
        return 1
    if not es_repo(repo):
        print(f"FALLA: {ruta_visible(repo)} no es un repositorio Git (git rev-parse --show-toplevel falló); "
              "las reglas de .gitignore y de remoto no se pueden evaluar")
        return 1
    engram, error_engram = leer_engram(repo)
    esperado = args.remote
    if esperado is None:
        candidatos = remotos(repo)
        declarado = engram.get("remote")
        if isinstance(declarado, str) and declarado in candidatos:
            esperado = declarado
        elif len(candidatos) == 1:
            esperado = next(iter(candidatos))
    reglas_exentas = ()
    fallas = []
    try:
        exencion = cargar_exenciones().get(esperado)
    except ValueError:
        fallas.append("registro de exenciones inválido")
    else:
        if exencion:
            reglas_exentas = exencion["reglas_exentas"]
            razon = exencion["razon"]
            if modo_completo():
                razon = " ".join(razon.split())
            detalle = f"{esperado} ({', '.join(reglas_exentas)}): {razon}"
            print(f"EXENCIÓN: {diagnostico(detalle, reglas_exentas)}")
    fallas += revisar(repo, esperado, reglas_exentas, engram, error_engram)
    for f in fallas:
        print(f"FALLA: {f}")
    if not fallas:
        print("OK: el repo cumple el esqueleto heredable")
    return 1 if fallas else 0


def self_test():
    """Exercise the CLI with isolated repos and an in-memory exemption registry."""
    from contextlib import redirect_stderr, redirect_stdout
    from io import StringIO
    from tempfile import TemporaryDirectory
    import unittest
    from unittest.mock import patch

    class SkeletonTest(unittest.TestCase):
        remoto = "inmoautos/demo"
        centro = "inmoautos/segundo-cerebro-brain"
        ok = "OK: el repo cumple el esqueleto heredable"
        registro_invalido = "FALLA: registro de exenciones inválido"

        def setUp(self):
            env = {k: v for k, v in os.environ.items()
                   if not k.startswith("GIT_") and k != "ESQUELETO_DIAGNOSTICO_COMPLETO"}
            env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                       GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="core.excludesFile",
                       GIT_CONFIG_VALUE_0=os.devnull)
            entorno = patch.dict(os.environ, env, clear=True)
            entorno.start()
            self.addCleanup(entorno.stop)
            tmp = TemporaryDirectory()
            self.addCleanup(tmp.cleanup)
            self.repo = Path(tmp.name)
            identidad = patch.dict(os.environ, LOGNAME="skeleton-fixture-account")
            identidad.start()
            self.addCleanup(identidad.stop)
            self.git("init", "-q", "--template=")
            self.git("remote", "add", "origin", "https://github.com/upstream/demo.git")
            (self.repo / "AGENTS.md").write_text("## Centro\nSegundo Cerebro\n", encoding="utf-8")
            plantilla = self.repo / "odd/tasks/_plantilla.md"
            plantilla.parent.mkdir(parents=True)
            plantilla.write_text("## Specs\n## Tasks\n## Log\n", encoding="utf-8")
            base = ".env"
            (self.repo / ".gitignore").write_text(f"{base}\n{base}.*\n!{base}.example\n", encoding="utf-8")

        def git(self, *args):
            subprocess.run(["git", "-C", str(self.repo), *args], check=True, capture_output=True)

        def engram(self, remoto):
            (self.repo / "engram.json").write_text(
                json.dumps({"remote": remoto, "project": remoto.split("/")[-1]}), encoding="utf-8"
            )

        def salida(self, rc, *lineas, args=(), repo=None):
            stdout, stderr = StringIO(), StringIO()
            with redirect_stdout(stdout), redirect_stderr(stderr):
                codigo = main([str(self.repo if repo is None else repo), *args])
            self.assertEqual((codigo, stdout.getvalue(), stderr.getvalue()),
                             (rc, "\n".join(lineas) + "\n", ""))

        def resumen(self, texto, lineas, reglas="-"):
            huella = sha256(texto.encode("utf-8")).hexdigest()[:12]
            return f"líneas={lineas} reglas={reglas} sha256={huella}"

        def aviso_exencion(self, razon):
            detalle = f"{self.centro} (centro, engram): {razon}"
            return f"EXENCIÓN: {self.resumen(detalle, 1, 'centro,engram')}"

        def test_remote_explicito_prevalece(self):
            self.engram(self.remoto)
            self.salida(0, self.ok, args=("--remote", self.remoto))
            detalle = self.resumen("'upstream/demo'", 1, "engram")
            self.salida(1, f"FALLA: engram.json no coincide con el remoto {detalle}",
                        args=("--remote", "upstream/demo"))

        def test_remote_no_tiene_que_ser_origin(self):
            self.engram(self.remoto)
            detalle = self.resumen("'upstream/demo'", 1, "engram")
            self.salida(1, f"FALLA: engram.json no coincide con el remoto {detalle}")
            self.git("remote", "add", "fork", f"git@github.com:{self.remoto}.git")
            self.salida(0, self.ok)

        def test_origin_sigue_funcionando(self):
            self.engram("upstream/demo")
            self.salida(0, self.ok)

        def test_secreto_rastreado_no_incluye_ejemplo_en_mayusculas(self):
            self.engram("upstream/demo")
            base = ".env"
            ejemplo = base + ".EXAMPLE"
            privado = "config/" + base + ".production"
            (self.repo / ejemplo).touch()
            self.git("add", "--force", "--", ejemplo)
            self.salida(0, self.ok)
            (self.repo / "config").mkdir()
            (self.repo / privado).touch()
            self.git("add", "--force", "--", privado)
            self.salida(1, "FALLA: archivo de secretos ya rastreado: config/<seg>")
            with patch.dict(os.environ, ESQUELETO_DIAGNOSTICO_COMPLETO="1"):
                self.salida(1, f"FALLA: archivo de secretos ya rastreado: {privado}")

        def test_diagnostico_oculta_correo(self):
            self.engram("upstream/demo")
            privado = "config/fixture.reader+parity@example.invalid/nested/.env"
            ruta = self.repo / privado
            ruta.parent.mkdir(parents=True)
            ruta.touch()
            self.git("add", "--force", "--", privado)
            self.salida(1, "FALLA: archivo de secretos ya rastreado: config/<seg>/nested/<seg>")
            with patch.dict(os.environ, ESQUELETO_DIAGNOSTICO_COMPLETO="1"):
                self.salida(1, "FALLA: archivo de secretos ya rastreado: config/<correo>/nested/.env")

        def test_secreto_rastreado_oculta_telefono(self):
            self.engram("upstream/demo")
            privado = "config/123456/1234567/.env"
            ruta = self.repo / privado
            ruta.parent.mkdir(parents=True)
            ruta.touch()
            self.git("add", "--force", "--", privado)
            self.salida(1, "FALLA: archivo de secretos ya rastreado: config/123456/1234567/<seg>")
            with patch.dict(os.environ, ESQUELETO_DIAGNOSTICO_COMPLETO="1"):
                self.salida(1, "FALLA: archivo de secretos ya rastreado: config/123456/<telefono>/.env")

        def test_diagnostico_oculta_casa(self):
            casa = self.repo / "fixture-home"
            with patch.dict(os.environ, HOME=str(casa), ESQUELETO_DIAGNOSTICO_COMPLETO="1"):
                self.salida(1, "FALLA: ~/work/repo no es un directorio", repo=casa / "work/repo")

        def test_ruta_acotada(self):
            ruta = Path("config", "fixture foreign account", "202\u00a0555\u202f0100",
                        '"fixture reader"@example.invalid', "skeleton-fixture-account", "a" * 40,
                        "b" * 41, "repo")
            self.salida(1, f"FALLA: config/<seg>/<seg>/<seg>/<seg>/{'a' * 40}/<seg>/repo no es un directorio",
                        repo=ruta)

        def test_diagnostico_oculta_segmento_usuario(self):
            self.engram("upstream/demo")
            privado = "config/fixture-login/fixture-login-suffix/.env"
            ruta = self.repo / privado
            ruta.parent.mkdir(parents=True)
            ruta.touch()
            self.git("add", "--force", "--", privado)
            with patch.dict(os.environ, LOGNAME="fixture-login"):
                detalle = self.resumen("'fixture-login/demo'", 1, "engram")
                self.salida(1, f"FALLA: engram.json no coincide con el remoto {detalle}",
                            "FALLA: archivo de secretos ya rastreado: config/<seg>/fixture-login-suffix/<seg>",
                            args=("--remote", "fixture-login/demo"))
                with patch.dict(os.environ, ESQUELETO_DIAGNOSTICO_COMPLETO="1"):
                    self.salida(1, "FALLA: engram.json no coincide con el remoto '<usuario>/demo'",
                                "FALLA: archivo de secretos ya rastreado: config/<usuario>/fixture-login-suffix/.env",
                                args=("--remote", "fixture-login/demo"))

        def test_error_de_argumentos_oculta_identificadores(self):
            uso = "usage: skeleton.py [-h] [--remote owner/name | --self-test] [repo]\n"
            for argumento, esperado in (("extra/control", "extra/control"),
                                        ("extra/fixture.reader@example.invalid", "extra/<correo>"),
                                        ("extra/+1 (202) 555-0100", "extra/<telefono>")):
                with self.subTest(esperado=esperado):
                    stdout, stderr = StringIO(), StringIO()
                    with patch.object(sys, "argv", ["skeleton.py"]), patch.dict(os.environ, COLUMNS="80"):
                        with redirect_stdout(stdout), redirect_stderr(stderr), self.assertRaises(SystemExit) as salida:
                            main([str(self.repo), argumento])
                    self.assertEqual((salida.exception.code, stdout.getvalue(), stderr.getvalue()),
                                     (2, "", uso + "skeleton.py: error: " +
                                      self.resumen(f"unrecognized arguments: {argumento}", 1) + "\n"))
                    with patch.dict(os.environ, ESQUELETO_DIAGNOSTICO_COMPLETO="1", COLUMNS="80"):
                        stdout, stderr = StringIO(), StringIO()
                        with redirect_stdout(stdout), redirect_stderr(stderr), self.assertRaises(SystemExit) as salida:
                            main([str(self.repo), argumento])
                        self.assertEqual((salida.exception.code, stdout.getvalue(), stderr.getvalue()),
                                         (2, "", uso + f"skeleton.py: error: unrecognized arguments: {esperado}\n"))

        def test_traceback_oculta_casa(self):
            script = self.repo / "skeleton.py"
            script.write_bytes(Path(__file__).read_bytes())
            (self.repo / "AGENTS.md").write_bytes(b"\xff")
            resultado = subprocess.run([sys.executable, "-B", str(script), str(self.repo)],
                                       env={**os.environ, "HOME": str(self.repo),
                                            "ESQUELETO_DIAGNOSTICO_COMPLETO": "1"}, capture_output=True, text=True)
            self.assertEqual((resultado.returncode, resultado.stdout), (1, ""))
            self.assertIn('File "~/skeleton.py"', resultado.stderr)
            self.assertIn("UnicodeDecodeError:", resultado.stderr)
            self.assertNotIn(str(self.repo), resultado.stderr)

        def test_traceback_oculta_telefono(self):
            telefono = "202.555.0100"
            ejecutor = (
                "import runpy, sys\n"
                "from pathlib import Path\n"
                "from unittest.mock import patch\n"
                "sys.argv = sys.argv[1:]\n"
                f"with patch.object(Path, 'read_bytes', side_effect=OSError('fixture: {telefono}')):\n"
                "    runpy.run_path(sys.argv[0], run_name='__main__')\n"
            )
            resultado = subprocess.run([sys.executable, "-B", "-c", ejecutor,
                                        str(Path(__file__).resolve()), str(self.repo)],
                                       env={**os.environ, "ESQUELETO_DIAGNOSTICO_COMPLETO": "1"},
                                       capture_output=True, text=True)
            self.assertEqual((resultado.returncode, resultado.stdout), (1, ""))
            self.assertTrue(resultado.stderr.startswith("Traceback (most recent call last):\n"))
            self.assertEqual(resultado.stderr.splitlines()[-1], "OSError: fixture: <telefono>")
            self.assertNotIn(telefono, resultado.stderr)

        def test_diagnostico_libre_acotado_y_detalle_local(self):
            # Synthetic prose: these forms need not match any identifier regex.
            partes = ("fixture.foreign-account", "202\u00a0555\u202f0100", '"fixture reader"@example.invalid')
            razon = "\n".join(partes)
            self.engram(self.centro)
            entrada = {**EXENCIONES[self.centro], "razon": razon, "reglas_exentas": ["engram", "centro", "engram"]}
            detalle = f"{self.centro} (engram, centro, engram): "
            with patch.dict(EXENCIONES, {self.centro: entrada}):
                self.salida(0, f"EXENCIÓN: {self.resumen(detalle + razon, 3, 'centro,engram')}",
                            self.ok, args=("--remote", self.centro))
                with patch.dict(os.environ, ESQUELETO_DIAGNOSTICO_COMPLETO="1"):
                    local = detalle + " ".join(razon.split())
                    self.salida(0, f"EXENCIÓN: {local.replace('202 555 0100', '<telefono>')}",
                                self.ok, args=("--remote", self.centro))

        def test_traceback_acotado_y_detalle_local(self):
            detalle = 'Traza de fixture\nfixture.foreign-account 202\u00a0555\u202f0100 "fixture reader"@example.invalid\n'
            ejecutor = (
                "import runpy, sys\n"
                "from pathlib import Path\n"
                "from unittest.mock import patch\n"
                "sys.argv = sys.argv[1:]\n"
                f"with patch('traceback.format_exc', return_value={detalle!r}), "
                "patch.object(Path, 'read_bytes', side_effect=OSError('fixture')):\n"
                "    runpy.run_path(sys.argv[0], run_name='__main__')\n"
            )
            comando = [sys.executable, "-B", "-c", ejecutor, str(Path(__file__).resolve()), str(self.repo)]
            for valor, stderr in (("0", self.resumen(detalle, 2) + "\n"), ("1", detalle)):
                with self.subTest(detalle_local=valor):
                    resultado = subprocess.run(comando, env={**os.environ, "ESQUELETO_DIAGNOSTICO_COMPLETO": valor},
                                               capture_output=True, text=True)
                    self.assertEqual((resultado.returncode, resultado.stdout, resultado.stderr), (1, "", stderr))

        def test_indice_git_corrupto(self):
            self.engram("upstream/demo")
            with (self.repo / ".git/index").open("xb") as indice:
                indice.write(b"not a valid Git index\n")
            self.salida(1, "FALLA: indice-git: git ls-files falló; no se pudieron comprobar los archivos rastreados")

        def test_marcador_example_no_final_no_exime_el_archivo(self):
            self.engram("upstream/demo")
            privado = ".env.example.local"
            (self.repo / privado).touch()
            self.git("add", "--force", "--", privado)
            self.salida(1, "FALLA: archivo de secretos ya rastreado: <seg>")
            with patch.dict(os.environ, ESQUELETO_DIAGNOSTICO_COMPLETO="1"):
                self.salida(1, f"FALLA: archivo de secretos ya rastreado: {privado}")

        def test_engram_ausente(self):
            self.salida(1, "FALLA: engram.json no existe", args=("--remote", self.remoto))
            razon = EXENCIONES[self.centro]["razon"]
            self.salida(1, self.aviso_exencion(razon),
                        "FALLA: engram.json no existe", args=("--remote", self.centro))

        def test_exencion_canonica_no_omite_el_tope(self):
            self.engram(self.centro)
            agents = self.repo / "AGENTS.md"
            agents.write_text("Centro canónico\n", encoding="utf-8")
            razon = EXENCIONES[self.centro]["razon"]
            aviso = self.aviso_exencion(razon)
            self.salida(0, aviso, self.ok, args=("--remote", self.centro))
            agents.write_text("x" * 12001, encoding="utf-8")
            self.salida(1, aviso, "FALLA: AGENTS.md supera el tope: 1 filas, 12001 bytes",
                        args=("--remote", self.centro))

        def test_exencion_malformada_falla_aunque_repo_cumpla(self):
            self.engram("upstream/demo")
            with patch(f"{__name__}.EXENCIONES", {self.centro: []}):
                self.salida(1, self.registro_invalido)

        def test_razon_vacia_falla_sin_aplicar_exencion(self):
            self.engram("upstream/demo")
            (self.repo / "AGENTS.md").write_text("Sin puntero\n", encoding="utf-8")
            entrada = {**EXENCIONES[self.centro], "razon": " \t"}
            with patch(f"{__name__}.EXENCIONES", {"upstream/demo": entrada}):
                self.salida(1, self.registro_invalido,
                            "FALLA: AGENTS.md sin la sección '## Centro' que apunta al Segundo Cerebro")

    suite = unittest.defaultTestLoader.loadTestsFromTestCase(SkeletonTest)
    informe = StringIO()
    resultado = unittest.TextTestRunner(stream=informe, verbosity=2).run(suite)
    if modo_completo():
        print(redactar_diagnostico(informe.getvalue()), end="", file=sys.stderr)
    else:
        print(f"Pruebas: {resultado.testsRun} ejecutadas, {len(resultado.failures)} fallos, "
              f"{len(resultado.errors)} errores", file=sys.stderr)
        if not resultado.wasSuccessful():
            print(resumir_diagnostico(informe.getvalue()), file=sys.stderr)
    return 0 if resultado.wasSuccessful() else 1


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception:
        print(diagnostico(traceback.format_exc()), end="" if modo_completo() else "\n", file=sys.stderr)
        sys.exit(1)
