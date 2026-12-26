# AGENTS.md — tubemaster

## Centro
Este repositorio es un mini cerebro conectado al Segundo Cerebro, que es el centro
(repo `inmoautos/segundo-cerebro-brain`; en la Mac, `$SEGUNDO_CEREBRO`, por defecto `~/Segundo-Cerebro`).
Las decisiones, reglas, WIKI y RAW se leen en el centro; aquí no se copian.

## Arranque obligatorio (antes de trabajar)
1. Proyecto = nombre del remoto (`git remote get-url fork`), igual a `project` de `engram.json`.
   El remoto `fork` es `inmoautos/tubemaster`; `origin` apunta al upstream `Gentleman-Programming/tubemaster`.
2. Engram: `mem_current_project`, después `mem_context` y `mem_search` del tema con ese `project`;
   repetí `mem_search` con `project: "segundo-cerebro-brain"` para lo transversal.
3. En el centro: `python3 -I _meta/rutinas/ya-decidido.py "<tema>"` y `bash _meta/bin/ya-existe.sh "<tema>" 3`.
4. `/protocolo` → RECUPERAR y el ODD vigente de `odd/tasks/`.

## Trabajo y memoria
- ODD: `odd/tasks/<feature>.md` (plantilla `odd/tasks/_plantilla.md`), espejo en Engram `odd/<feature>/tasks`.
- Cada unidad: prueba, ODD + Engram, commit. Hecho = en producción y comprobado en vivo.
- Revisión GGA en cada commit: instalar una vez con `bash scripts/gga/instalar-hook.sh` (reglas en
  `scripts/gga/REGLAS.md`, prueba `bash scripts/gga/test-pre-commit-gga.sh`; el proveedor vive en el centro).
- Al centro se devuelven hallazgos, entregables y estado de CI y deploy.

## Límites
- Nunca leer, imprimir ni copiar secretos o credenciales.
- Dinero, borrar, publicar, mensajes a terceros, cuentas y llaves: solo con clic de Allan.
- Lo de Briana y sus proyectos no se conecta a este centro.

<!-- BEGIN:nextjs-agent-rules -->
# This is NOT the Next.js you know

This version has breaking changes — APIs, conventions, and file structure may all differ from your training data. Read the relevant guide in `node_modules/next/dist/docs/` before writing any code. Heed deprecation notices.
<!-- END:nextjs-agent-rules -->
