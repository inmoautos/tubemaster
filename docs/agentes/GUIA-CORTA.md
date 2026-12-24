# Guía corta — tubemaster

> Se lee junto con [`AGENTS.md`](../../AGENTS.md), que manda: arranque, Centro y límites (secretos, dinero, borrar, publicar, cuentas) están allí y no se repiten.
> «Segundo-Cerebro: ruta» apunta al repo de referencia `inmoautos/segundo-cerebro-brain`; léelo allí, no lo copies.
> Corte: 24-dic-2026. Rama por defecto del fork: `feature-2`.

## Para qué sirve

- TubeMaster es un gestor de operaciones de un canal de YouTube con cuatro caras: web, CLI, servidor MCP y API (Segundo-Cerebro: WIKI/proyectos/evolucion/tubemaster.md:18).
- El código base es de un tercero (`Gentleman-Programming/tubemaster`). Aquí se trabaja en el fork `inmoautos/tubemaster`, una copia de trabajo (Segundo-Cerebro: WIKI/proyectos/evolucion/tubemaster.md:19,74).
- Se usa para leer el canal: listas, transcripciones y estadísticas. En la práctica es de solo lectura; la escritura nunca se conectó (Segundo-Cerebro: WIKI/tecnico/youtube-manual-de-no-romper.md:46-47).
- Es una herramienta que se quiere mantener activa y bien cuidada (Segundo-Cerebro: WIKI/proyectos/evolucion/tubemaster.md:43).

## Lecciones que aplican aquí

- **Escribir exige canal explícito y confirmación.** Nada publica solo; toda escritura lleva `expectedChannelId` y vista previa. Qué hacer: no añadas ningún camino que escriba sin esa regla (Segundo-Cerebro: WIKI/proyectos/evolucion/tubemaster.md:18; [`docs/roadmap.md`](../roadmap.md)).
- **El permiso de solo lectura se aplica en un punto central, no en cada ruta.** El PR #5 sigue abierto porque `/api/run` llegaba al cliente de YouTube sin pasar por la regla. En `feature-2` esa guarda aún no existe: `getAuthenticatedYoutube` está en [`src/lib/youtube.ts`](../../src/lib/youtube.ts) (L13), que es donde debe ir (PR #5 pendiente). Qué hacer: ponla en la fábrica del cliente y pruébala por HTTP, no solo por la CLI (Segundo-Cerebro: WIKI/proyectos/evolucion/tubemaster.md:58,97).
- **Subir, editar o borrar videos del canal es publicar.** Qué hacer: detente y pregunta antes; los límites están en [`AGENTS.md`](../../AGENTS.md) §Límites.
- **Si falta un identificador de cliente de Google, no preguntes primero.** Esto es distinto de crear un OAuth nuevo (ver YT-001), que sí es una acción de cuentas y la decide el dueño. Qué hacer: audita la CLI, las tools y los repos y usa lo que ya existe antes de pedir nada (Segundo-Cerebro: WIKI/proyectos/evolucion/tubemaster.md:54,80).
- **Un fallo de `whoami` no siempre es de autenticación.** Dos fallos de nov-2026 fueron el tiempo agotado de un hook del arnés. Qué hacer: separa el fallo del arnés del fallo de OAuth antes de tocar credenciales (Segundo-Cerebro: WIKI/proyectos/evolucion/tubemaster.md:46,69).
- **Si faltan `node_modules`, repónlos con `npm ci`.** Qué hacer: no uses `npm install`, que cambia el `package-lock.json` (Segundo-Cerebro: WIKI/proyectos/evolucion/tubemaster.md:46,70).
- **El MCP va solo en sesiones de video.** Con él en el arranque general hubo decenas de procesos y el swap casi lleno. Qué hacer: no lo dejes en el arranque general (Segundo-Cerebro: WIKI/proyectos/evolucion/tubemaster.md:52,76).
- **Un secreto visto se cita solo por ruta y línea.** Para saber su formato, mide longitud o prefijo; nunca imprimas parte del valor (Segundo-Cerebro: memorias/reglas-y-lecciones/aprendizajes.md:152).
- **Fusionar un PR lo decide el dueño del repo.** El fork no lleva ruleset de jueces; la regla de «CI verde y 2 jueces» valió solo para los PR de aligerado de instrucciones (Segundo-Cerebro: WIKI/proyectos/evolucion/tubemaster.md:75). Qué hacer: no la generalices; pide la decisión (Segundo-Cerebro: WIKI/proyectos/evolucion/tubemaster.md:75,78).
- **Un «cerrado» propuesto por un modelo se comprueba.** Cuenta las casillas abiertas y lee el final del plan antes de darlo por cerrado (Segundo-Cerebro: memorias/reglas-y-lecciones/aprendizajes.md:182).

## Errores que ya no repetimos

- **`YT-001` — las tools de escritura fallan con `AUTH_USER_NOT_FOUND`.** El arranque inicial solo conectó las de lectura (listar, transcripción, vista previa). No lo «arregles» a mano: crear el OAuth es una acción de cuentas que decide el dueño, en el mismo proyecto de Google Cloud donde está habilitada YouTube Data API v3 (si no, da `accessNotConfigured`). Nunca se reprodujo el error exacto: el catálogo lo deduce (Segundo-Cerebro: _meta/boveda/youtube/error-catalog.md:7-15,55; WIKI/tecnico/youtube-manual-de-no-romper.md:42).
- **`YT-003` — `quotaExceeded`.** La cuota por defecto es de 10.000 unidades al día y una subida cuesta 1.600; Pasó con la CLI en nov-2026. Qué hacer: espera el reinicio, prioriza lo necesario y no reintentes en bucle (Segundo-Cerebro: _meta/boveda/youtube/error-catalog.md:41-49; la reposición a las 00:00 hora del Pacífico, en WIKI/tecnico/youtube-manual-de-no-romper.md:44; WIKI/proyectos/evolucion/tubemaster.md:46).
- **Defecto conocido de la guía:** `AGENTS.md:9` manda `git remote get-url fork`, pero un clon puede tener solo `origin` y `upstream`. Qué hacer: si el comando falla, usa el nombre `tubemaster` de [`engram.json`](../../engram.json) y avisa; no cambies remotos por tu cuenta (Segundo-Cerebro: WIKI/proyectos/evolucion/tubemaster.md:105).
- **Superado, no lo uses:** el VPS con Postiz es material histórico; hoy lo cubre Blotato (Segundo-Cerebro: WIKI/proyectos/evolucion/tubemaster.md:43).
- **Escritura no conectada (YT-002):** la escritura de TubeMaster no está conectada. n8n fue retirado el 10-nov-2026 (Segundo-Cerebro: _meta/decisiones/DECISION-ALLAN-20261110-0135-N8N-SIN-VPS-Y-2841.md:2), así que la ruta de escritura de hoy no está determinada. No presentes n8n como vigente: la nota de evolución (WIKI/proyectos/evolucion/tubemaster.md:71) está desactualizada en ese punto.

## Memoria del proyecto

- Línea de tiempo y decisiones: Segundo-Cerebro: WIKI/proyectos/evolucion/tubemaster.md (§3 y §4).
- Ficha de inventario: Segundo-Cerebro: WIKI/proyectos/tubemaster.md.
- Cicatrices de YouTube: Segundo-Cerebro: WIKI/tecnico/youtube-manual-de-no-romper.md y _meta/boveda/youtube/.

Hitos con fecha (Segundo-Cerebro: WIKI/proyectos/evolucion/tubemaster.md:37-58):

- 2026-04-06 — primer commit del upstream; 25-abr, versión 0.1.1.
- 2026-10-25 — se decide conservar y cuidar la herramienta.
- 2026-11-23 — se crea el fork `inmoautos/tubemaster`.
- 2026-12-03 — MCP fuera del arranque general; el PR cruzado `Gentleman-Programming/tubemaster#199` queda cerrado sin fusionar.
- 2026-12-13/15 — PR #2, #3 y #4 fusionados (Centro, `engram.json`, verificador del esqueleto, canon endurecido).
- 2026-12-24 — PR #5 (solo lectura) abierto y estacionado, sin veredicto final de jueces.

## Dónde mirar primero en este repo

- [`AGENTS.md`](../../AGENTS.md) y [`engram.json`](../../engram.json): arranque, límites y clave de proyecto.
- [`docs/roadmap.md`](../roadmap.md) y [`docs/progress-report.md`](../progress-report.md): fases y estado del producto.
- [`docs/troubleshooting.md`](../troubleshooting.md), [`docs/getting-started.md`](../getting-started.md) y [`docs/transcripts.md`](../transcripts.md): problemas comunes, puesta en marcha y transcripciones.
- [`src/lib/youtube.ts`](../../src/lib/youtube.ts): cliente de YouTube y lugar donde debe ir la guarda de solo lectura (PR #5 pendiente); también [`src/mcp`](../../src/mcp) y [`src/cli`](../../src/cli).
- [`scripts/run-tests-serially.mjs`](../../scripts/run-tests-serially.mjs): lo que ejecuta `npm test`.
- [`.github/workflows/ci.yml`](../../.github/workflows/ci.yml) y [`skeleton.yml`](../../.github/workflows/skeleton.yml): herencia; GitHub Actions no se usa (S17), la puerta es el CI local con estados `ci-local` sobre el SHA exacto (Segundo-Cerebro: _meta/canon/replicar-ci-costo.md:5). En el fork no hay ruleset de jueces.
- [`odd/tasks/_plantilla.md`](../../odd/tasks/_plantilla.md): cada unidad de trabajo lleva su ODD aquí. Los `tubemaster-issue-N-*.md` son historia del upstream.
- Antes de dar algo por listo, corre `npm test` (ver arriba) y revisa el estado `ci-local` del SHA exacto del PR.
- Si algo no cuadra con el centro, manda el centro: devuélvele el hallazgo, no lo copies aquí.
