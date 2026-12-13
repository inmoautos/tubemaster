# Vendored from _meta/canon/esqueleto-repo/verificar.py; canon SHA-256: 6f8b251678b10a32df167f116f5b18ed6c14d4a3411a11f692d6e03023cf44f6
"""Check a repo against the inheritable skeleton (E4). Read-only.

Usage: python3 -B skeleton.py <repo> [--remote owner/name], or skeleton.py --self-test.
Verification exits 0 on success and 1 on failure. Without --remote, a match
against any configured Git remote is accepted.
Caps follow _meta/config/topes-documentos.json (AGENTS.md: 120 lines, 12000 bytes).
EXENCIÓN lists waivers in the inline registry. Only 'centro' and 'engram'
identity checks may be waived; the registry and presence of engram.json are required.
FALLA: indice-git means Git could not list the tracked files to check for secrets.
Tracked secret names are exempt only when their final suffix is .example (case-insensitive).
Default diagnostics use fixed rule wording and item counts, not input paths or text.
Tracked files are identified by the first 12 hex digits of SHA-256 of their repo-relative path.
ESQUELETO_DIAGNOSTICO_COMPLETO=1 enables masked details locally only. Any of CI,
GITHUB_ACTIONS, GITLAB_CI, BUILD_NUMBER or JENKINS_URL disables it, even if empty.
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


VARIABLES_CI = ("CI", "GITHUB_ACTIONS", "GITLAB_CI", "BUILD_NUMBER", "JENKINS_URL")
AVISO_DIAGNOSTICO = "ESQUELETO_DIAGNOSTICO_COMPLETO=1: detalle enmascarado solo para uso local, nunca en CI."
AVISO_CI = "AVISO: detalle deshabilitado en CI."


def en_ci():
    return any(variable in os.environ for variable in VARIABLES_CI)


def modo_completo():
    return os.environ.get("ESQUELETO_DIAGNOSTICO_COMPLETO") == "1" and not en_ci()


def usuario_actual():
    try:
        return getuser()
    except (ImportError, KeyError, OSError):
        return None


def falla(mensaje, *, detalle_local=None, ruta_relativa=None):
    """Each finding counts one item; only a specific tracked file needs a locator."""
    if modo_completo():
        if detalle_local is not None:
            return redactar_diagnostico(detalle_local)
        if ruta_relativa is not None:
            return f"{mensaje} {redactar_diagnostico(ruta_relativa)}"
        return mensaje
    if ruta_relativa is not None:
        huella = sha256(ruta_relativa.encode("utf-8")).hexdigest()[:12]
        mensaje = f"{mensaje} sha256={huella}"
    return f"{mensaje}; cantidad=1"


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
        super().error(redactar_diagnostico(message) if modo_completo() else "argumentos inválidos")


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
        return {}, falla("engram.json no existe")
    except (OSError, ValueError) as exc:
        return {}, falla("engram.json ilegible:", detalle_local=f"engram.json ilegible: {exc}")
    if not isinstance(engram, dict):
        return {}, falla("engram.json ilegible: se esperaba un objeto")
    return engram, ""


def revisar(repo, esperado, reglas_exentas, engram, error_engram):
    fallas = []
    agents = repo / "AGENTS.md"
    if not agents.is_file():
        fallas.append(falla("AGENTS.md no existe"))
    else:
        datos = agents.read_bytes()
        filas = len(datos.decode("utf-8").splitlines())
        if filas > TOPE_FILAS or len(datos) > TOPE_BYTES:
            mensaje = "AGENTS.md supera el tope"
            fallas.append(falla(mensaje, detalle_local=f"{mensaje}: {filas} filas, {len(datos)} bytes"))
        texto = datos.decode("utf-8")
        if "centro" not in reglas_exentas and (not encabezado_centro(texto) or "Segundo Cerebro" not in texto):
            fallas.append(falla("AGENTS.md sin la sección '## Centro' que apunta al Segundo Cerebro"))
    if error_engram:
        fallas.append(error_engram)
    elif "engram" not in reglas_exentas:
        if not esperado:
            fallas.append(falla("engram.json no coincide con ningún remoto configurado"))
        elif engram.get("remote") != esperado or engram.get("project") != esperado.split("/")[-1]:
            mensaje = "engram.json no coincide con el remoto"
            fallas.append(falla(mensaje, detalle_local=f"{mensaje} '{esperado}'"))
    plantilla = repo / "odd/tasks/_plantilla.md"
    texto = plantilla.read_text(encoding="utf-8") if plantilla.is_file() else ""
    for titulo in ("## Specs", "## Tasks", "## Log"):
        if titulo not in texto:
            fallas.append(falla(f"odd/tasks/_plantilla.md sin '{titulo}'"))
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
    r = subprocess.run(["git", "-C", str(repo), "ls-files", "--full-name", "-z"],
                       check=True, capture_output=True)
    salida = []
    # No universal-newline conversion: the locator hashes the exact relative name.
    for ruta in r.stdout.decode("utf-8").split("\0"):
        nombre = ruta.rsplit("/", 1)[-1].lower()
        # The example suffix is case-insensitive: a real repo tracks `.EXAMPLE` too.
        if nombre.startswith(base) and not nombre.endswith(".example"):
            salida.append(ruta)
    return salida


def revisar_secretos(repo):
    """Every repo must ignore its secrets file and variants, but keep the example tracked."""
    base = ".env"
    fallas = []
    if not (repo / ".gitignore").is_file():
        return [falla(".gitignore no existe: debe ignorar " + base + " y " + base + ".*")]
    for nombre, patron in ((base, base), (base + ".local", base + ".*"), (base + ".production", base + ".*")):
        if not ignorado(repo, nombre):
            fallas.append(falla(f".gitignore no ignora '{patron}' (probado con {nombre})"))
    if ignorado(repo, base + ".example"):
        fallas.append(falla(f".gitignore ignora '{base}.example' (debe poder versionarse)"))
    try:
        rastreados = rastreados_secretos(repo)
    except subprocess.CalledProcessError:
        fallas.append(falla("indice-git: git ls-files falló; no se pudieron comprobar los archivos rastreados"))
    else:
        fallas.extend(falla("archivo de secretos ya rastreado:", ruta_relativa=ruta) for ruta in rastreados)
    return fallas


def main(argv):
    if en_ci() and os.environ.get("ESQUELETO_DIAGNOSTICO_COMPLETO") == "1":
        print(AVISO_CI, file=sys.stderr)
    parser = ParserEsqueleto(
        prog="skeleton.py",
        description="Verifica el esqueleto heredable de un repositorio.",
        epilog=("FALLA: indice-git indica que Git no pudo listar los archivos rastreados. "
                "Sin detalle, solo se muestran reglas, conteos y localizadores de archivos rastreados. "
                + AVISO_DIAGNOSTICO + " Variables que lo deshabilitan: " + ", ".join(VARIABLES_CI) + "."),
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
        mensaje = "no es un directorio"
        print("FALLA: " + falla(mensaje, detalle_local=f"{repo} {mensaje}"))
        return 1
    if not es_repo(repo):
        mensaje = ("no es un repositorio Git (git rev-parse --show-toplevel falló); "
                   "las reglas de .gitignore y de remoto no se pueden evaluar")
        print("FALLA: " + falla(f"repo {mensaje}", detalle_local=f"{repo} {mensaje}"))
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
        fallas.append(falla("registro de exenciones inválido"))
    else:
        if exencion:
            reglas_exentas = exencion["reglas_exentas"]
            if modo_completo():
                razon = " ".join(exencion["razon"].split())
                detalle = redactar_diagnostico(f"{esperado} ({', '.join(reglas_exentas)}): {razon}")
            else:
                detalle = f"reglas={','.join(sorted(set(reglas_exentas)))}; cantidad=1"
            print(f"EXENCIÓN: {detalle}")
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
        registro_invalido = "FALLA: registro de exenciones inválido; cantidad=1"

        def setUp(self):
            env = {k: v for k, v in os.environ.items()
                   if not k.startswith("GIT_") and k not in (
                       "ESQUELETO_DIAGNOSTICO_COMPLETO", "CI", "GITHUB_ACTIONS", "GITLAB_CI",
                       "BUILD_NUMBER", "JENKINS_URL",
                   )}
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

        def salida(self, rc, *lineas, args=(), repo=None, error=""):
            stdout, stderr = StringIO(), StringIO()
            with redirect_stdout(stdout), redirect_stderr(stderr):
                codigo = main([str(self.repo if repo is None else repo), *args])
            self.assertEqual((codigo, stdout.getvalue(), stderr.getvalue()),
                             (rc, "\n".join(lineas) + "\n", error))

        aviso_exencion = "EXENCIÓN: reglas=centro,engram; cantidad=1"

        def aviso_archivo_rastreado(self, ruta):
            huella = sha256(ruta.encode("utf-8")).hexdigest()[:12]
            return f"FALLA: archivo de secretos ya rastreado: sha256={huella}; cantidad=1"

        def test_remote_explicito_prevalece(self):
            self.engram(self.remoto)
            self.salida(0, self.ok, args=("--remote", self.remoto))
            self.salida(1, "FALLA: engram.json no coincide con el remoto; cantidad=1",
                        args=("--remote", "upstream/demo"))

        def test_remote_no_tiene_que_ser_origin(self):
            self.engram(self.remoto)
            self.salida(1, "FALLA: engram.json no coincide con el remoto; cantidad=1")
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
            self.salida(1, self.aviso_archivo_rastreado(privado))
            with patch.dict(os.environ, ESQUELETO_DIAGNOSTICO_COMPLETO="1"):
                self.salida(1, f"FALLA: archivo de secretos ya rastreado: {privado}")

        def test_diagnostico_oculta_correo(self):
            self.engram("upstream/demo")
            privado = "config/fixture.reader+parity@example.invalid/nested/.env"
            ruta = self.repo / privado
            ruta.parent.mkdir(parents=True)
            ruta.touch()
            self.git("add", "--force", "--", privado)
            self.salida(1, self.aviso_archivo_rastreado(privado))
            with patch.dict(os.environ, ESQUELETO_DIAGNOSTICO_COMPLETO="1"):
                self.salida(1, "FALLA: archivo de secretos ya rastreado: config/<correo>/nested/.env")

        def test_secreto_rastreado_oculta_telefono(self):
            self.engram("upstream/demo")
            privado = "config/123456/1234567/.env"
            ruta = self.repo / privado
            ruta.parent.mkdir(parents=True)
            ruta.touch()
            self.git("add", "--force", "--", privado)
            self.salida(1, self.aviso_archivo_rastreado(privado))
            with patch.dict(os.environ, ESQUELETO_DIAGNOSTICO_COMPLETO="1"):
                self.salida(1, "FALLA: archivo de secretos ya rastreado: config/123456/<telefono>/.env")

        def test_diagnostico_oculta_casa(self):
            casa = self.repo / "fixture-home"
            with patch.dict(os.environ, HOME=str(casa), ESQUELETO_DIAGNOSTICO_COMPLETO="1"):
                self.salida(1, "FALLA: ~/work/repo no es un directorio", repo=casa / "work/repo")

        def test_ruta_acotada(self):
            ruta = self.repo / Path("config", "fixture foreign account", "202\u00a0555\u202f0100",
                                    '"fixture reader"@example.invalid', "skeleton-fixture-account",
                                    "a" * 40, "b" * 41, "repo")
            self.salida(1, "FALLA: no es un directorio; cantidad=1", repo=ruta)

        def test_rutas_privadas_no_aparecen_por_defecto(self):
            for segmento in ("fixture.foreign-account", "202-555-0100", "202\u00a0555\u202f0100",
                             '"fixture reader"@example.invalid'):
                with self.subTest(segmento=segmento):
                    self.salida(1, "FALLA: no es un directorio; cantidad=1",
                                repo=self.repo / segmento / "missing")

        def test_cada_variable_ci_rechaza_detalle_aunque_este_vacia(self):
            repo = self.repo / "fixture.foreign-account" / "missing"
            for variable in ("CI", "GITHUB_ACTIONS", "GITLAB_CI", "BUILD_NUMBER", "JENKINS_URL"):
                with self.subTest(variable=variable), patch.dict(os.environ, {
                    variable: "", "ESQUELETO_DIAGNOSTICO_COMPLETO": "1",
                }):
                    self.salida(1, "FALLA: no es un directorio; cantidad=1", repo=repo,
                                error="AVISO: detalle deshabilitado en CI.\n")

        def test_localizador_estable_para_ruta_relativa_exacta(self):
            self.engram("upstream/demo")
            privado = ('fixture.foreign-account/202-555-0100/202\u00a0555\u202f0100/'
                       '"fixture reader"@example.invalid/linea\r/.env')
            ruta = self.repo / privado
            ruta.parent.mkdir(parents=True)
            ruta.touch()
            self.git("add", "--force", "--", privado)
            huella = sha256(privado.encode("utf-8")).hexdigest()[:12]
            esperado = f"FALLA: archivo de secretos ya rastreado: sha256={huella}; cantidad=1"
            self.salida(1, esperado)
            self.salida(1, esperado, repo=self.repo / ".git" / "..")

        def test_diagnostico_oculta_segmento_usuario(self):
            self.engram("upstream/demo")
            privado = "config/fixture-login/fixture-login-suffix/.env"
            ruta = self.repo / privado
            ruta.parent.mkdir(parents=True)
            ruta.touch()
            self.git("add", "--force", "--", privado)
            with patch.dict(os.environ, LOGNAME="fixture-login"):
                self.salida(1, "FALLA: engram.json no coincide con el remoto; cantidad=1",
                            self.aviso_archivo_rastreado(privado),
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
                                     (2, "", uso + "skeleton.py: error: argumentos inválidos\n"))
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
                self.salida(0, self.aviso_exencion, self.ok, args=("--remote", self.centro))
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
            for valor, stderr in (("0", "FALLA: error de ejecución; cantidad=1\n"), ("1", detalle)):
                with self.subTest(detalle_local=valor):
                    resultado = subprocess.run(comando, env={**os.environ, "ESQUELETO_DIAGNOSTICO_COMPLETO": valor},
                                               capture_output=True, text=True)
                    self.assertEqual((resultado.returncode, resultado.stdout, resultado.stderr), (1, "", stderr))

        def test_indice_git_corrupto(self):
            self.engram("upstream/demo")
            with (self.repo / ".git/index").open("xb") as indice:
                indice.write(b"not a valid Git index\n")
            self.salida(1, "FALLA: indice-git: git ls-files falló; no se pudieron comprobar los archivos rastreados; cantidad=1")

        def test_marcador_example_no_final_no_exime_el_archivo(self):
            self.engram("upstream/demo")
            privado = ".env.example.local"
            (self.repo / privado).touch()
            self.git("add", "--force", "--", privado)
            self.salida(1, self.aviso_archivo_rastreado(privado))
            with patch.dict(os.environ, ESQUELETO_DIAGNOSTICO_COMPLETO="1"):
                self.salida(1, f"FALLA: archivo de secretos ya rastreado: {privado}")

        def test_engram_ausente(self):
            self.salida(1, "FALLA: engram.json no existe; cantidad=1", args=("--remote", self.remoto))
            self.salida(1, self.aviso_exencion,
                        "FALLA: engram.json no existe; cantidad=1", args=("--remote", self.centro))

        def test_exencion_canonica_no_omite_el_tope(self):
            self.engram(self.centro)
            agents = self.repo / "AGENTS.md"
            agents.write_text("Centro canónico\n", encoding="utf-8")
            self.salida(0, self.aviso_exencion, self.ok, args=("--remote", self.centro))
            agents.write_text("x" * 12001, encoding="utf-8")
            self.salida(1, self.aviso_exencion, "FALLA: AGENTS.md supera el tope; cantidad=1",
                        args=("--remote", self.centro))
            with patch.dict(os.environ, ESQUELETO_DIAGNOSTICO_COMPLETO="1"):
                detalle = f"EXENCIÓN: {self.centro} (centro, engram): {EXENCIONES[self.centro]['razon']}"
                self.salida(1, detalle, "FALLA: AGENTS.md supera el tope: 1 filas, 12001 bytes",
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
                            "FALLA: AGENTS.md sin la sección '## Centro' que apunta al Segundo Cerebro; cantidad=1")

    suite = unittest.defaultTestLoader.loadTestsFromTestCase(SkeletonTest)
    informe = StringIO()
    resultado = unittest.TextTestRunner(stream=informe, verbosity=2).run(suite)
    if modo_completo():
        print(redactar_diagnostico(informe.getvalue()), end="", file=sys.stderr)
    else:
        print(f"Pruebas: {resultado.testsRun} ejecutadas, {len(resultado.failures)} fallos, "
              f"{len(resultado.errors)} errores", file=sys.stderr)
    return 0 if resultado.wasSuccessful() else 1


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception:
        if modo_completo():
            print(redactar_diagnostico(traceback.format_exc()), end="", file=sys.stderr)
        else:
            print("FALLA: " + falla("error de ejecución"), file=sys.stderr)
        sys.exit(1)
