# Parity fixture v1 SHA-256: aa0cadc385d0a4f64481f017193defd795ce42d5162ce597680d67eed325b3ac
# Vendored from _meta/canon/esqueleto-repo/verificar.py; canon SHA-256: 9802a9c52c0479e0ad6a71ec78b9b1e8aa0c541fd991a13a866d5d003ab4e55a
"""Check a repo against the inheritable skeleton (E4). Read-only.

Usage: python3 -B skeleton.py <repo> [--remote owner/name], or skeleton.py --self-test.
Verification exits 0 on success and 1 on failure. Without --remote, a match
against any configured Git remote is accepted.
Caps follow _meta/config/topes-documentos.json (AGENTS.md: 120 lines, 12000 bytes).
EXENCIÓN lists waivers in the inline registry. Only 'centro' and 'engram'
identity checks may be waived; the registry and presence of engram.json are required.
FALLA: indice-git means Git could not list the tracked files to check for secrets.
Tracked secret names are exempt only when their final suffix is .example or .template (case-insensitive).
The checked folder must be the top level of its Git work tree; remotes must be network URLs with owner/repo.
An exemption applies only to an explicit --remote or an exact GitHub origin (host github.com, https or ssh).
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


def remotos(repo):
    """Every configured remote as (scheme, host, owner/repo); local or unknown URLs are dropped."""
    git = ["git", "-C", str(repo), "remote"]
    nombres = subprocess.run(git, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if nombres.returncode != 0:
        return set()
    encontrados = set()
    for nombre in nombres.stdout.splitlines():
        urls = subprocess.run([*git, "get-url", "--all", nombre], capture_output=True, text=True, encoding="utf-8", errors="replace")
        if urls.returncode != 0:
            continue
        for url in urls.stdout.splitlines():
            identidad = parsear_url(url)
            if identidad[2]:
                encontrados.add(identidad)
    return encontrados


def origin_github(repo):
    """owner/repo slugs of the GitHub https/ssh URLs of the remote named exactly 'origin'."""
    urls = subprocess.run(["git", "-C", str(repo), "remote", "get-url", "--all", "origin"],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    if urls.returncode != 0:
        return set()
    ids = (parsear_url(u) for u in urls.stdout.splitlines())
    return {slug for esq, host, slug in ids if slug and esq in ("https", "ssh") and host == "github.com"}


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



def _apertura_de_comentario(linea, desde):
    """Index of the next unescaped '<!--' outside inline code spans, or -1.

    CommonMark 0.31: a backslash before ASCII punctuation escapes it (§2.4), so '\\<!--' is
    text and '\\\\<!--' is an escaped backslash plus a real opener; a code span is a backtick
    run closed by a run of equal length, an unmatched run is literal (§6.1).
    """
    i = desde
    while i < len(linea):
        c = linea[i]
        if c == "\\" and i + 1 < len(linea) and linea[i + 1] in PUNTUACION_ASCII:
            i += 2
        elif c == "`":
            j = i
            while j < len(linea) and linea[j] == "`":
                j += 1
            n = j - i
            k = j
            while k < len(linea):
                if linea[k] == "`":
                    m = k
                    while m < len(linea) and linea[m] == "`":
                        m += 1
                    if m - k == n:
                        break
                    k = m
                else:
                    k += 1
            i = (k + n) if k < len(linea) else j  # An unmatched run is literal text.
        elif linea.startswith("<!--", i):
            return i
        else:
            i += 1
    return -1


PUNTUACION_ASCII = "!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~"


def _fin_de_comentario(linea, ini):
    """Index just past the '-->' that closes the comment opened at `ini`, or -1 (CommonMark 0.31: '<!-->' and '<!--->' are complete)."""
    fin = linea.find("-->", ini + 2)
    return fin + 3 if fin >= 0 else -1


def _comentario_sin_cerrar(linea, desde):
    """True when, scanning `linea` from `desde`, an inline comment opens and is not closed on this line."""
    while True:
        ini = _apertura_de_comentario(linea, desde)
        if ini < 0:
            return False
        desde = _fin_de_comentario(linea, ini)
        if desde < 0:
            return True


def _sin_comentarios_completos(texto):
    """Heading text without its complete inline comments; an unterminated '<!--' stays literal text."""
    desde = 0
    while True:
        ini = _apertura_de_comentario(texto, desde)
        fin = _fin_de_comentario(texto, ini) if ini >= 0 else -1
        if fin < 0:
            return texto.strip()
        texto, desde = texto[:ini] + " " + texto[fin:], ini


def _interrumpe_parrafo(linea):
    """True when `linea` ends the open paragraph (CommonMark 0.31): blank (§4.9), ATX heading (§4.2),
    fence opening (§4.5) or HTML block type 2 (§4.6). An indented line only continues it (§4.4)."""
    if not linea.strip():
        return True
    if re.match(r"^ {0,3}#{1,6}(?:[ \t]|$)", linea) or re.match(r"^ {0,3}<!--", linea):
        return True
    marca = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", linea)
    return bool(marca) and not (marca[1][0] == "`" and "`" in marca[2])


def encabezado_centro(texto):
    """True when a real '## Centro' heading exists outside code blocks and HTML comments.

    Order of recognition per line (CommonMark 0.31):
    1. Inside a fence: only a closing fence matters (§4.5); nothing else is recognized.
    2. Inside a comment: look for '-->'. Nothing in that line is a fence or a heading.
    3. §4.4 indented code: 4+ columns of indent when not continuing a paragraph.
    4. §4.5 fence opening: 0-3 spaces, >=3 of '`' or '~'. The info string is literal text, so
       '<!--' inside it is not a comment; a backtick fence's info string has no backtick.
    5. §4.2 ATX heading: level 2 whose text starts with 'Centro'. Complete trailing comments
       are removed before matching; an unterminated '<!--' is literal heading text.
    6. §4.6 type 2 HTML block: a line that starts (0-3 spaces) with '<!--'. It ends at the first
       line holding '-->' and the whole line belongs to the block; it can interrupt a paragraph
       and the next line is not a paragraph continuation.
    7. §6.6 inline comment inside a paragraph line: '<!--' opens it unless escaped (§2.4) or
       inside an inline code span (§6.1); it ends at '-->', possibly lines later, and the paragraph
       continues after it. It only spans lines of the same paragraph: a blank line, an ATX
       heading, a fence or an HTML block start ends the paragraph and the comment with it (§6.6).
    """
    cerca = ""
    comentario = ""  # "" | "bloque" | "linea"
    parrafo = False
    for linea in texto.splitlines():
        if cerca:
            marca = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", linea)
            if marca and marca[1][0] == cerca[0] and len(marca[1]) >= len(cerca) and not marca[2].strip():
                cerca, parrafo = "", False
            continue
        if comentario == "linea" and _interrumpe_parrafo(linea):
            comentario, parrafo = "", False  # §6.6: el comentario en línea muere con su párrafo.
        if comentario:
            fin = linea.find("-->")
            if fin < 0:
                continue
            if comentario == "bloque":
                comentario, parrafo = "", False
            else:
                comentario = "linea" if _comentario_sin_cerrar(linea, fin + 3) else ""
            continue
        sangria = len(linea.expandtabs(4)) - len(linea.expandtabs(4).lstrip(" "))
        if sangria >= 4 and not parrafo:
            continue  # Indented code block (§4.4).
        marca = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", linea)
        if marca and marca[1][0] == "`" and "`" in marca[2]:
            marca = None  # A backtick fence cannot carry a backtick in its info string.
        if marca:
            cerca, parrafo = marca[1], False
            continue
        atx = re.match(r"^ {0,3}(#{1,6})(?:[ \t]+(.*))?$", linea)
        if atx:
            parrafo = False
            if len(atx[1]) == 2 and re.match(r"Centro(\s|$|[—:-])", _sin_comentarios_completos(atx[2] or "")):
                return True
            continue
        bloque = re.match(r"^ {0,3}<!--", linea)
        if bloque:
            parrafo = False
            if _fin_de_comentario(linea, bloque.end() - 4) < 0:
                comentario = "bloque"
            continue
        parrafo = bool(linea.strip())
        if parrafo and _comentario_sin_cerrar(linea, 0):
            comentario = "linea"
    return False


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
            if "centro" not in reglas_exentas and (not encabezado_centro(texto) or "Segundo Cerebro" not in texto):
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

        def test_remote_no_tiene_que_ser_origin(self):
            self.engram(self.remoto)
            self.salida(1, "FALLA: engram.json no coincide con el remoto; cantidad=1")
            self.git("remote", "add", "fork", f"git@github.com:{self.remoto}.git")
            self.salida(0, self.ok)

        def test_remote_explicito_no_lee_remotos_no_utf8(self):
            self.engram(self.remoto)
            self.git("remote", "add", "local", os.fsdecode(b"/tmp/\xff-remoto"))
            self.salida(0, self.ok, args=("--remote", self.remoto))

        def test_remotos_no_utf8_no_abortan_sin_remote(self):
            self.engram("upstream/demo")
            self.git("remote", "add", "local", os.fsdecode(b"/tmp/\xff-remoto"))
            self.salida(0, self.ok)

        def test_comentario_en_codigo_en_linea_no_oculta_centro(self):
            self.engram("upstream/demo")
            (self.repo / "AGENTS.md").write_text("Usa `<!--` aqui\n## Centro\nSegundo Cerebro\n", encoding="utf-8")
            self.salida(0, self.ok)
            (self.repo / "AGENTS.md").write_text("Usa ``<!-- x`` aqui\n## Centro\nSegundo Cerebro\n", encoding="utf-8")
            self.salida(0, self.ok)
            (self.repo / "AGENTS.md").write_text("<!-- real\n## Centro\n-->\nSegundo Cerebro\n", encoding="utf-8")
            self.salida(1, "FALLA: AGENTS.md sin la sección '## Centro' que apunta al Segundo Cerebro; cantidad=1")

        # Tabla CommonMark (texto, ¿el «## Centro» cuenta?). §2.4 escapes, §4.4 código indentado,
        # §4.5 cercas, §6.1 código en línea, §4.6/§6.6 comentarios HTML.
        # Un comentario en línea (§6.6) nunca oculta un encabezado ATX (§4.2 lo interrumpe); solo un
        # bloque HTML tipo 2 (§4.6, línea que empieza con «<!--») oculta lo que sigue hasta «-->».
        CASOS_COMMONMARK = (
            ("escapado", "\\<!--\n## Centro\n", True),
            ("barra-escapada-y-apertura", "\\\\<!--\n## Centro\n-->\n", True),
            ("codigo-en-linea", "`<!--`\n## Centro\n", True),
            ("backtick-sin-par", "`<!--\n## Centro\n-->\n", True),
            ("backtick-escapado", "\\`<!--\n## Centro\n-->\n", True),
            ("codigo-indentado-no-abre", "    <!--\n## Centro\n", True),
            ("indentado-tras-parrafo-abre", "texto\n    <!--\n## Centro\n-->\n", True),
            ("encabezado-indentado-es-codigo", "    ## Centro\n", False),
            ("encabezado-con-tres-espacios", "   ## Centro\n", True),
            ("cierre-con-info-no-cierra", "```\n## Centro\n```js\n## Centro\n", False),
            ("cerca-con-info", "```js\n## Centro\n```\n", False),
            ("cerca-backtick-con-backtick-en-info", "``` `x`\n## Centro\n", True),
            ("comentario-multilinea", "<!-- a\n\nb\n## Centro\n-->\n", False),
            ("encabezado-tras-cierre", "<!-- a\nb -->\n## Centro\n", True),
            ("sin-espacio-no-es-encabezado", "##Centro\n", False),
            # Defectos del juez B (T16/S4).
            ("encabezado-con-comentario-final", "## Centro <!-- nota -->\n", True),
            ("cerca-con-comentario-en-info", "```markdown <!-- nota -->\n## Centro\n```\n", False),
            ("indentado-tras-cierre-de-bloque-es-codigo", "<!-- a\n-->\n    <!--\n## Centro\n", True),
            # Combinaciones adversariales (referencia CommonMark 0.31).
            ("cerca-tilde-con-apertura-en-info", "~~~ <!-- x\n## Centro\n~~~\n", False),
            ("backtick-en-info-con-apertura-en-codigo", "``` `<!--`\n## Centro\n", True),
            ("comentario-pegado-al-texto-del-encabezado", "## Centro<!-- nota -->\n", True),
            ("comentario-sin-cerrar-en-encabezado-es-texto", "## Centro <!-- nota\n", True),
            ("bloque-html-termina-en-su-linea", "<!-- a --> <!-- b\n## Centro\n-->\n", True),
            ("codigo-en-linea-con-backticks-anidados", "`` ` `` <!--\n## Centro\n-->\n", True),
            ("backtick-escapado-y-sin-par", "\\`a`<!--\n## Centro\n-->\n", True),
            ("encabezado-indentado-tras-bloque-html", "<!-- a -->\n    ## Centro\n", False),
            ("apertura-dentro-de-cerca", "```\n<!--\n```\n## Centro\n", True),
            ("cerca-tilde-mas-corta-no-cierra", "~~~~\n~~~\n## Centro\n~~~~\n", False),
            ("cerca-dentro-de-comentario-no-es-cerca", "<!-- a\n```\n-->\n## Centro\n", True),
            ("encabezado-tras-cierre-en-la-misma-linea", "<!--\n## Centro\n--> ## Centro\n", False),
            ("bloque-html-interrumpe-parrafo", "texto\n<!-- a\n## Centro\n-->\n", False),
            ("indentado-tras-linea-en-blanco-es-codigo", "<!-- a -->\n\n    <!--\n## Centro\n", True),
            ("cierre-de-cerca-con-espacios-finales", "```\nx\n``` \n## Centro\n", True),
            ("encabezado-de-tercer-nivel-con-comentario", "### Centro <!-- x -->\n", False),
            ("cierre-con-guion-espaciado-no-cierra", "<!-- a -- >\n## Centro\n-->\n", False),
            # §4.2/§6.6 vs §4.6: el comentario en línea no cruza un encabezado; el bloque HTML sí.
            ("comentario-en-linea-no-cruza-encabezado", "x <!-- a\n## Centro\n--> y\n", True),
            ("bloque-html-oculta-encabezado", "<!-- a\n## Centro\n-->\n", False),
            ("comentario-en-linea-cruza-lineas-del-parrafo", "x <!-- a\nb\n--> y\n## Centro\n", True),
            ("comentario-en-linea-muere-en-linea-en-blanco", "x <!-- a\n\n## Centro\n-->\n", True),
            ("cerca-interrumpe-comentario-en-linea", "x <!-- a\n```\nx\n```\n## Centro\n", True),
            ("indentado-continua-el-parrafo-del-comentario", "x <!-- a\n    ## Centro\n--> y\n", False),
            ("bloque-html-interrumpe-comentario-en-linea", "x <!-- a\n<!-- b\n## Centro\n-->\n", False),
        )

        def test_tabla_commonmark_de_comentarios_cercas_y_encabezados(self):
            self.engram("upstream/demo")
            sin_centro = "FALLA: AGENTS.md sin la sección '## Centro' que apunta al Segundo Cerebro; cantidad=1"
            for nombre, texto, cuenta in self.CASOS_COMMONMARK:
                with self.subTest(nombre):
                    (self.repo / "AGENTS.md").write_text(texto + "Segundo Cerebro\n", encoding="utf-8")
                    if cuenta:
                        self.salida(0, self.ok)
                    else:
                        self.salida(1, sin_centro)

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
