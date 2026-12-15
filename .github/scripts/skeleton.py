# Parity fixture v1 SHA-256: f14d5515f7d147b33325be1b6b5e4d413c54afb5176143930f397a766d49401b
# Vendored from _meta/canon/esqueleto-repo/verificar.py; canon SHA-256: 1a9301472c1bdafd24ffba3377d1c401fcdd255354142a503143827335eeed73
"""Check a repo against the inheritable skeleton (E4). Read-only.

Usage: python3 -B skeleton.py <repo> [--remote owner/name], or skeleton.py --self-test.
Verification exits 0 on success and 1 on failure. Without --remote, the identity comes only from the
effective fetch URL of 'origin' (`git remote get-url origin`).
Caps follow _meta/config/topes-documentos.json (AGENTS.md: 120 lines, 12000 bytes).
EXENCIÓN lists waivers in the inline registry. Only 'centro' and 'engram'
identity checks may be waived; the registry and presence of engram.json are required.
FALLA: indice-git means Git could not list the tracked files to check for secrets.
Tracked secret names are exempt only when their final suffix is .example or .template (case-insensitive).
The checked folder must be the top level of its Git work tree; remotes must be network URLs with owner/repo.
An exemption applies only to an explicit --remote or an exact GitHub origin fetch URL (host github.com, https or ssh).
The Centro heading follows the strict format contract documented in estado_centro (not a renderer).
AGENTS.md must decode as UTF-8; the registry rejects any fecha that is not a real YYYY-MM-DD date.
Diagnostics always use fixed rule wording and item counts, not input paths or text.
Tracked files are identified by the first 12 hex digits of SHA-256 of their repo-relative path.
"""
import argparse
from datetime import date
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import urlsplit

TOPE_FILAS = 120
TOPE_BYTES = 12000
REGLAS_EXIMIBLES = ("centro", "engram")
ID_REMOTO = re.compile(r"[\w.-]+/[\w.-]+")
VACIO = ("", "", "")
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


def falla(mensaje, *, ruta_relativa=None):
    """Each finding counts one item; only a specific tracked file needs a locator."""
    if ruta_relativa is not None:
        huella = sha256(ruta_relativa.encode("utf-8")).hexdigest()[:12]
        mensaje = f"{mensaje} sha256={huella}"
    return f"{mensaje}; cantidad=1"


class ParserEsqueleto(argparse.ArgumentParser):
    def error(self, _message):
        super().error("argumentos inválidos")


def es_repo(repo):
    """True when `repo` is inside a Git work tree. Checked before any git-dependent rule."""
    r = subprocess.run(["git", "-C", str(repo), "rev-parse", "--show-toplevel"], capture_output=True)
    return r.returncode == 0


def es_raiz(repo):
    """True when `repo` is the top level of its work tree.

    A subfolder would inherit the parent's remote and `ls-files` would only scan the subfolder,
    missing credentials tracked elsewhere in the repo, so it fails closed.
    """
    r = subprocess.run(["git", "-C", str(repo), "rev-parse", "--show-toplevel"], capture_output=True)
    if r.returncode:
        return False
    try:
        raiz = r.stdout.decode("utf-8").removesuffix("\n")
        return os.path.samefile(raiz, repo)
    except (OSError, UnicodeDecodeError):
        return False


def origen(repo):
    """(scheme, host, owner/repo) of the effective fetch URL of 'origin'; VACIO when absent or local."""
    r = subprocess.run(["git", "-C", str(repo), "remote", "get-url", "origin"],
                       capture_output=True, encoding="utf-8", errors="replace")
    if r.returncode:
        return VACIO
    return parsear_url(r.stdout.removesuffix("\n"))


def remotos(repo):
    """Identity candidates: only the effective fetch URL of 'origin' (never push or secondary URLs)."""
    identidad = origen(repo)
    return {identidad} if identidad[2] else set()


def origin_github(repo):
    """owner/repo slug of origin when its fetch URL is a GitHub https/ssh URL."""
    esq, host, slug = origen(repo)
    return {slug} if slug and esq in ("https", "ssh") and host == "github.com" else set()


def parsear_url(url):
    """(scheme, host, owner/repo) of one remote URL; ("", "", "") when it is not a network URL."""
    if re.search(r"[\s\x00-\x1f\x7f\\\ufffd]", url):
        return VACIO
    if "://" not in url:
        if re.match(r"^[A-Za-z]:", url):  # A drive letter is not an SSH host.
            return VACIO
        scp = re.fullmatch(r"((?:[^@:/]+@)?(?:\[[0-9a-fA-F:]+\]|[A-Za-z0-9._-]+)):/?([^/].*)", url)
        if not scp:
            return VACIO
        url = f"ssh://{scp[1]}/{scp[2]}"
    try:
        partes = urlsplit(url)
        host, puerto = partes.hostname, partes.port  # Access validates the port, if present.
    except ValueError:
        return VACIO
    if (partes.scheme not in ("https", "http", "ssh", "git", "git+ssh", "ssh+git")
            or not host or not re.fullmatch(r"[A-Za-z0-9._-]+|[0-9a-fA-F:.]+", host)
            or partes.query or partes.fragment):
        return VACIO
    m = re.fullmatch(r"/([\w.-]+)/([\w.-]+)/?", partes.path)
    if not m:
        return VACIO
    owner, repo_slug = m[1], m[2].removesuffix(".git")
    if owner in (".", "..") or repo_slug in ("", ".", ".."):
        return VACIO
    return partes.scheme, host.lower(), f"{owner}/{repo_slug}"



# Only ASCII space and tab count as blank, so every port (Python strip, JS trim) agrees byte for byte.
BLANCOS = " \t"
CENTRO_EXACTO = re.compile(r"## Centro(?: +— [^<\t]*)?")  # matched against the line without trailing spaces (never tabs: rstrip(" ")); linear, no nested quantifiers
MARCA_DE_LISTA = re.compile(r"(?:[-*+]|[0-9]{1,9}[.)])[ \t]+")
CERCA = re.compile(r"(`{3,}|~{3,})(.*)$")


def estado_centro(texto):
    """Strict format check of the '## Centro' heading: "ok", "ausente" or "comentario".

    This is a FORMAT CONTRACT, not a Markdown renderer: it never emulates CommonMark and fails
    closed (anything doubtful is rejected). AGENTS.md passes only when:
    (a) some line is exactly '## Centro', optionally followed by ' — <description>' (spaces, an
        em dash, spaces, text without '<' or tab) and trailing spaces (only spaces are stripped, never tabs), starting at column 0 (no
        indentation, no tab, no other trailing text such as '## Centro x' or '## Centro<!-- -->x');
    (b) that line is not inside a fenced block. A fence line is one whose stripped form, after an
        optional list marker ('-', '*', '+', '1.', '1)'), starts with ``` or ~~~ at any
        indentation. A fence closes only on a line of just the same character, at least as long
        as the opener (an info string such as '```js' never closes); an unclosed fence runs to
        the end of the file;
    (c) no '<!--' appears anywhere before that line (code, escapes and fences included).
    The first line meeting (a) and (b) decides: (c) then gives "ok" or "comentario"; with no such
    line the result is "ausente".
    """
    cerca = ""
    previo = []
    for linea in texto.splitlines():
        if cerca:
            # A closing fence is the bare fence line; a list marker never closes an open fence.
            marca = CERCA.match(linea.strip(BLANCOS))
            if marca and marca[1][0] == cerca[0] and len(marca[1]) >= len(cerca) and not marca[2].strip(BLANCOS):
                cerca = ""
        elif marca := CERCA.match(MARCA_DE_LISTA.sub("", linea.strip(BLANCOS), count=1)):
            cerca = marca[1]
        elif CENTRO_EXACTO.fullmatch(linea.rstrip(" ")):
            return "comentario" if any("<!--" in anterior for anterior in previo) else "ok"
        previo.append(linea)
    return "ausente"


def fecha_valida(valor):
    try:
        return re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", valor) is not None and bool(date.fromisoformat(valor))
    except ValueError:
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
        if not fecha_valida(entrada["fecha"]):
            raise ValueError("fecha inválida")
        reglas = entrada.get("reglas_exentas")
        if not isinstance(reglas, list) or not reglas or any(r not in REGLAS_EXIMIBLES for r in reglas):
            raise ValueError("reglas_exentas inválidas")
    return registro


def leer_engram(repo):
    try:
        engram = json.loads((repo / "engram.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}, falla("engram.json no existe")
    except (OSError, ValueError):
        return {}, falla("engram.json ilegible:")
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
        try:
            texto = datos.decode("utf-8")
        except UnicodeDecodeError:
            fallas.append(falla("AGENTS.md no se pudo decodificar como UTF-8"))
        else:
            if len(texto.splitlines()) > TOPE_FILAS or len(datos) > TOPE_BYTES:
                fallas.append(falla("AGENTS.md supera el tope"))
            if "centro" not in reglas_exentas:
                centro = estado_centro(texto)
                if centro == "comentario":
                    fallas.append(falla("AGENTS.md sin la sección '## Centro' válida: usa `## Centro` sin comentarios HTML antes"))
                elif centro != "ok" or "Segundo Cerebro" not in texto:
                    fallas.append(falla("AGENTS.md sin la sección '## Centro' que apunta al Segundo Cerebro"))
    if error_engram:
        fallas.append(error_engram)
    elif "engram" not in reglas_exentas:
        if not esperado:
            fallas.append(falla("engram.json no coincide con ningún remoto configurado"))
        elif engram.get("remote") != esperado or engram.get("project") != esperado.split("/")[-1]:
            fallas.append(falla("engram.json no coincide con el remoto"))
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
        # Same reach as the Cerebro .gitignore: `**/*.env`, `**/*.env.*`, `**/.envrc`; the sample
        # suffix (.example, .template; case-insensitive) is the only name left versionable.
        if (nombre.startswith(base) or nombre.endswith(base) or base + "." in nombre) \
                and not nombre.endswith((".example", ".template")):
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
    parser = ParserEsqueleto(
        prog="skeleton.py",
        description="Verifica el esqueleto heredable de un repositorio.",
        epilog=("FALLA: indice-git indica que Git no pudo listar los archivos rastreados. "
                "Solo se muestran reglas, conteos y localizadores de archivos rastreados."),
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
        print("FALLA: " + falla("no es un directorio"))
        return 1
    if not es_repo(repo):
        mensaje = ("repo no es un repositorio Git (git rev-parse --show-toplevel falló); "
                   "las reglas de .gitignore y de remoto no se pueden evaluar")
        print("FALLA: " + falla(mensaje))
        return 1
    if not es_raiz(repo):
        mensaje = ("repo no es un repositorio Git en su raíz (git rev-parse --show-toplevel difiere de la carpeta); "
                   "una subcarpeta no hereda el remoto ni revisa todo el índice")
        print("FALLA: " + falla(mensaje))
        return 1
    engram, error_engram = leer_engram(repo)
    esperado = args.remote
    if esperado is None:
        candidatos = {slug for _, _, slug in remotos(repo)}
        github_exacto = origin_github(repo)
    else:  # --remote supplies the identity: Git remotes are not read at all.
        candidatos, github_exacto = set(), set()
    if esperado is None:
        declarado = engram.get("remote")
        if isinstance(declarado, str) and declarado in candidatos:
            esperado = declarado
        elif len(candidatos) == 1:
            esperado = next(iter(candidatos))
    reglas_exentas = ()
    fallas = []
    try:
        exencion = cargar_exenciones().get(esperado)
        if exencion and args.remote is None and esperado not in github_exacto:
            exencion = None
    except ValueError:
        fallas.append(falla("registro de exenciones inválido"))
    else:
        if exencion:
            reglas_exentas = exencion["reglas_exentas"]
            reglas = ",".join(sorted(set(reglas_exentas)))
            print(f"EXENCIÓN: reglas={reglas}; cantidad=1")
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
    import os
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
                   if not k.startswith("GIT_") and k not in self.variable_retirada}
            env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                       GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="core.excludesFile",
                       GIT_CONFIG_VALUE_0=os.devnull)
            entorno = patch.dict(os.environ, env, clear=True)
            entorno.start()
            self.addCleanup(entorno.stop)
            tmp = TemporaryDirectory()
            self.addCleanup(tmp.cleanup)
            self.repo = Path(tmp.name)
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

        def test_otro_remoto_no_aporta_identidad(self):
            self.engram(self.remoto)
            self.salida(1, "FALLA: engram.json no coincide con el remoto; cantidad=1")
            self.git("remote", "add", "fork", f"git@github.com:{self.remoto}.git")
            self.salida(1, "FALLA: engram.json no coincide con el remoto; cantidad=1")

        def test_url_secundaria_o_push_de_origin_no_exime(self):
            self.engram(self.centro)
            (self.repo / "AGENTS.md").write_text("Sin puntero\n", encoding="utf-8")
            sin_centro = "FALLA: AGENTS.md sin la sección '## Centro' que apunta al Segundo Cerebro; cantidad=1"
            discrepa = "FALLA: engram.json no coincide con el remoto; cantidad=1"
            exento = f"https://github.com/{self.centro}.git"
            self.git("remote", "set-url", "--push", "origin", exento)
            self.salida(1, sin_centro, discrepa)
            self.git("remote", "set-url", "--add", "origin", exento)
            self.salida(1, sin_centro, discrepa)
            self.git("remote", "add", "otro", exento)
            self.salida(1, sin_centro, discrepa)

        def test_origin_efectivo_exento_sigue_eximiendo(self):
            self.engram(self.centro)
            (self.repo / "AGENTS.md").write_text("Sin puntero\n", encoding="utf-8")
            self.git("remote", "set-url", "origin", f"git@github.com:{self.centro}.git")
            self.git("remote", "set-url", "--add", "origin", "https://github.com/upstream/demo.git")
            self.salida(0, self.aviso_exencion, self.ok)

        def test_remote_explicito_no_lee_remotos_no_utf8(self):
            self.engram(self.remoto)
            self.git("remote", "add", "local", os.fsdecode(b"/tmp/\xff-remoto"))
            self.salida(0, self.ok, args=("--remote", self.remoto))

        def test_remotos_no_utf8_no_abortan_sin_remote(self):
            self.engram("upstream/demo")
            self.git("remote", "add", "local", os.fsdecode(b"/tmp/\xff-remoto"))
            self.salida(0, self.ok)

        # Regla de formato ESTRICTA (no es un renderizador de CommonMark): (nombre, texto, resultado).
        # «ok»: pasa; «ausente»: ninguna línea válida; «comentario»: línea válida pero hay «<!--» antes.
        CASOS_ESTRICTOS = (
            ("exacto", "## Centro\n", "ok"),
            ("espacios-finales", "## Centro   \n", "ok"),
            ("tras-otras-secciones", "# Demo\n\n## Centro\n", "ok"),
            ("tras-cerca-cerrada", "```\nx\n```\n## Centro\n", "ok"),
            ("tras-cerca-tilde-cerrada", "~~~~\nx\n~~~~~\n## Centro\n", "ok"),
            ("comentario-despues", "## Centro\nSegundo Cerebro\n<!-- nota -->\n", "ok"),
            ("primero-en-cerca-luego-real", "```md\n## Centro\n```\n## Centro\n", "ok"),
            # Casos de los jueces (T16/S4, ronda 4 sobre tubemaster #4).
            ("cerca-dentro-de-lista", "- ```md\n  ## Centro\n  ````\n", "ausente"),
            ("comentario-pegado-al-texto", "## Centro<!-- nota -->américa\n", "ausente"),
            ("cerca-de-lista-con-centro-en-columna-0", "- ```md\n## Centro\n  ```\n", "ausente"),
            ("cerca-numerada-de-lista", "1. ~~~\n## Centro\n", "ausente"),
            ("texto-final", "## Centro x\n", "ausente"),
            ("guion-final", "## Centro — fuente\n", "ok"),
            ("guion-con-comentario", "## Centro — fuente <!-- x -->\n", "ausente"),
            ("guion-pegado", "## Centro—fuente\n", "ausente"),
            ("lista-dentro-de-cerca-no-cierra", "```\n- ```\n## Centro\n```\n", "ausente"),
            ("cierre-con-bom-no-cierra", "```\n```\ufeff\n## Centro\n", "ausente"),
            ("cierre-con-control-no-cierra", "```\n```\x1f\n## Centro\n", "ausente"),
            ("guion-espacios-largos", "## Centro — " + " " * 5000 + "x\n", "ok"),
            ("dentro-de-cerca", "```md\n## Centro\n```\n", "ausente"),
            ("dentro-de-cerca-tilde", "~~~\n## Centro\n~~~\n", "ausente"),
            ("cerca-sin-cerrar", "```\n## Centro\n", "ausente"),
            ("cierre-mas-corto-no-cierra", "````\n```\n## Centro\n````\n", "ausente"),
            ("cierre-de-otro-caracter-no-cierra", "```\n~~~\n## Centro\n```\n", "ausente"),
            ("cierre-con-info-no-cierra", "```\n```js\n## Centro\n", "ausente"),
            ("indentado-un-espacio", " ## Centro\n", "ausente"),
            ("indentado-cuatro-espacios", "    ## Centro\n", "ausente"),
            ("tercer-nivel", "### Centro\n", "ausente"),
            ("sin-espacio", "##Centro\n", "ausente"),
            ("tabulador-final", "## Centro\t\n", "ausente"),
            ("guion-con-tabulador-final", "## Centro — fuente\t\n", "ausente"),
            ("guion-vacio-con-tabulador", "## Centro — \t\n", "ausente"),
            ("minuscula", "## centro\n", "ausente"),
            ("sin-encabezado", "Segundo Cerebro\n", "ausente"),
            ("comentario-antes", "<!-- nota -->\n## Centro\n", "comentario"),
            ("comentario-sin-cerrar-antes", "<!-- nota\n## Centro\n", "comentario"),
            ("comentario-multilinea-antes", "<!-- a\n\nb\n## Centro\n-->\n", "comentario"),
            ("comentario-en-linea-antes", "x <!-- a --> y\n## Centro\n", "comentario"),
            ("comentario-en-codigo-antes", "`<!--`\n## Centro\n", "comentario"),
            ("comentario-escapado-antes", "\\<!--\n## Centro\n", "comentario"),
            ("comentario-dentro-de-cerca-antes", "```\n<!--\n```\n## Centro\n", "comentario"),
        )

        def test_regla_estricta_del_encabezado_centro(self):
            self.engram("upstream/demo")
            sin_centro = "FALLA: AGENTS.md sin la sección '## Centro' que apunta al Segundo Cerebro; cantidad=1"
            sin_comentario = ("FALLA: AGENTS.md sin la sección '## Centro' válida: "
                              "usa `## Centro` sin comentarios HTML antes; cantidad=1")
            esperado = {"ok": (0, self.ok), "ausente": (1, sin_centro), "comentario": (1, sin_comentario)}
            agents = self.repo / "AGENTS.md"
            for nombre, texto, veredicto in self.CASOS_ESTRICTOS:
                with self.subTest(nombre):
                    completo = texto + "Segundo Cerebro\n"
                    agents.write_text(completo, encoding="utf-8")
                    self.salida(*esperado[veredicto])
                    self.assertEqual(agents.read_text(encoding="utf-8"), completo)

        def test_la_regla_estricta_sigue_exigiendo_segundo_cerebro(self):
            self.engram("upstream/demo")
            (self.repo / "AGENTS.md").write_text("## Centro\n", encoding="utf-8")
            self.salida(1, "FALLA: AGENTS.md sin la sección '## Centro' que apunta al Segundo Cerebro; cantidad=1")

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
                self.salida(1, self.aviso_archivo_rastreado(privado))

        def test_diagnostico_oculta_correo(self):
            self.engram("upstream/demo")
            privado = "config/fixture.reader+parity@example.invalid/nested/.env"
            ruta = self.repo / privado
            ruta.parent.mkdir(parents=True)
            ruta.touch()
            self.git("add", "--force", "--", privado)
            self.salida(1, self.aviso_archivo_rastreado(privado))
            with patch.dict(os.environ, ESQUELETO_DIAGNOSTICO_COMPLETO="1"):
                self.salida(1, self.aviso_archivo_rastreado(privado))

        def test_secreto_rastreado_oculta_telefono(self):
            self.engram("upstream/demo")
            privado = "config/123456/1234567/.env"
            ruta = self.repo / privado
            ruta.parent.mkdir(parents=True)
            ruta.touch()
            self.git("add", "--force", "--", privado)
            self.salida(1, self.aviso_archivo_rastreado(privado))
            with patch.dict(os.environ, ESQUELETO_DIAGNOSTICO_COMPLETO="1"):
                self.salida(1, self.aviso_archivo_rastreado(privado))

        def test_ruta_acotada(self):
            ruta = self.repo / Path("config", "fixture foreign account", "202\u00a0555\u202f0100",
                                    '"fixture reader"@example.invalid', "skeleton-fixture-account",
                                    "a" * 40, "b" * 41, "repo")
            self.salida(1, "FALLA: no es un directorio; cantidad=1", repo=ruta)

        identificadores = ("fixture.foreign-account", "202\u00a0555\u202f0100", '"fixture reader"@example.invalid')
        variable_retirada = {"ESQUELETO_DIAGNOSTICO_COMPLETO": "1"}
        entornos = ({}, variable_retirada)

        def test_rutas_privadas_no_aparecen_con_o_sin_variable_retirada(self):
            for segmento in self.identificadores + ("202-555-0100",):
                for variables in self.entornos:
                    with self.subTest(segmento=segmento, variables=variables), patch.dict(os.environ, variables):
                        self.salida(1, "FALLA: no es un directorio; cantidad=1",
                                    repo=self.repo / segmento / "missing")

        def test_variable_retirada_no_cambia_stdout_ni_stderr_en_ci(self):
            repo = self.repo / "fixture.foreign-account" / "missing"
            with patch.dict(os.environ, CI=""):
                self.salida(1, "FALLA: no es un directorio; cantidad=1", repo=repo)
                with patch.dict(os.environ, self.variable_retirada):
                    self.salida(1, "FALLA: no es un directorio; cantidad=1", repo=repo)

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
            for variables in self.entornos:
                with self.subTest(variables=variables), patch.dict(os.environ, variables):
                    self.salida(1, "FALLA: engram.json no coincide con el remoto; cantidad=1",
                                self.aviso_archivo_rastreado(privado), args=("--remote", "fixture-login/demo"))

        def test_error_de_argumentos_oculta_identificadores(self):
            uso = "usage: skeleton.py [-h] [--remote owner/name | --self-test] [repo]\n"
            for argumento in self.identificadores:
                for variables in self.entornos:
                    with self.subTest(argumento=argumento, variables=variables):
                        stdout, stderr = StringIO(), StringIO()
                        with patch.dict(os.environ, {"COLUMNS": "80", **variables}):
                            with redirect_stdout(stdout), redirect_stderr(stderr), self.assertRaises(SystemExit) as salida:
                                main([str(self.repo), argumento])
                        self.assertEqual((salida.exception.code, stdout.getvalue(), stderr.getvalue()),
                                         (2, "", uso + "skeleton.py: error: argumentos inválidos\n"))

        def test_exencion_no_imprime_remoto_ni_razon(self):
            self.engram(self.centro)
            entrada = {**EXENCIONES[self.centro], "razon": "\n".join(self.identificadores),
                       "reglas_exentas": ["engram", "centro", "engram"]}
            with patch.dict(EXENCIONES, {self.centro: entrada}):
                for variables in self.entornos:
                    with self.subTest(variables=variables), patch.dict(os.environ, variables):
                        self.salida(0, self.aviso_exencion, self.ok, args=("--remote", self.centro))

        def test_error_de_ejecucion_no_imprime_excepcion_ni_traza(self):
            mensaje = " ".join(self.identificadores)
            ejecutor = (
                "import runpy, sys\n"
                "from pathlib import Path\n"
                "from unittest.mock import patch\n"
                "sys.argv = sys.argv[1:]\n"
                f"with patch.object(Path, 'read_bytes', side_effect=OSError({mensaje!r})):\n"
                "    runpy.run_path(sys.argv[0], run_name='__main__')\n"
            )
            comando = [sys.executable, "-B", "-c", ejecutor, str(Path(__file__).resolve()), str(self.repo)]
            for variables in self.entornos:
                with self.subTest(variables=variables):
                    resultado = subprocess.run(comando, env={**os.environ, **variables}, capture_output=True, text=True)
                    self.assertEqual((resultado.returncode, resultado.stdout, resultado.stderr),
                                     (1, "", "FALLA: error de ejecución; cantidad=1\n"))

        def test_paridad_rechaza_id_antes_de_ejecutar(self):
            paridad = Path(__file__).resolve().with_name("paridad")
            aislado = self.repo / "paridad"
            aislado.mkdir()
            runner = aislado / "ejecutar.py"
            runner.write_bytes((paridad / runner.name).read_bytes())
            casos = json.loads((paridad / "casos.json").read_bytes())
            control = casos["casos"][0]
            id_invalido = "202-555-0100"
            huella = sha256(id_invalido.encode("ascii")).hexdigest()[:12]
            verificador = aislado / "verificador.py"
            marca = verificador.with_name("ejecutado")
            verificador.write_text("from pathlib import Path\n"
                                   "Path(__file__).with_name('ejecutado').touch()\n"
                                   "raise SystemExit(1)\n", encoding="utf-8")
            comando = [sys.executable, "-B", str(runner), str(verificador), "--lang", "py"]
            for escenario, archivos in (("divergencia", control["archivos"]), ("error", {"../invalido": ""})):
                for variables in self.entornos:
                    with self.subTest(escenario=escenario, variables=variables):
                        datos = {"version": casos["version"], "canon": casos["canon"],
                                 "casos": [{**control, "id": id_invalido, "archivos": archivos}]}
                        contenido = json.dumps(datos, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                        datos["sha256"] = sha256(contenido.encode("utf-8")).hexdigest()
                        (aislado / "casos.json").write_text(json.dumps(datos), encoding="utf-8")
                        resultado = subprocess.run(comando, env={**os.environ, **variables}, capture_output=True, text=True)
                        self.assertEqual((resultado.returncode, resultado.stdout, resultado.stderr, marca.exists()),
                                         (2, "", f"ERROR ID inválido: sha256={huella}\n", False))

        def test_paridad_acepta_los_25_ids(self):
            verificador = Path(__file__).resolve()
            runner = verificador.with_name("paridad") / "ejecutar.py"
            resultado = subprocess.run([sys.executable, "-B", str(runner), str(verificador), "--lang", "py"],
                                       capture_output=True, text=True)
            self.assertEqual((resultado.returncode, resultado.stdout, resultado.stderr),
                             (0, "AVISO: sin verificar.py adyacente; se usa el hash del canon registrado en casos.json\n"
                                 "Paridad: 25/25 casos\n", ""))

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
                self.salida(1, self.aviso_archivo_rastreado(privado))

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
                self.salida(1, self.aviso_exencion, "FALLA: AGENTS.md supera el tope; cantidad=1",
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
    resultado = suite.run(unittest.TestResult())
    print(f"Pruebas: {resultado.testsRun} ejecutadas, {len(resultado.failures)} fallos, "
          f"{len(resultado.errors)} errores", file=sys.stderr)
    return 0 if resultado.wasSuccessful() else 1


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception:
        print("FALLA: " + falla("error de ejecución"), file=sys.stderr)
        sys.exit(1)
