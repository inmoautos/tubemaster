<!-- BEGIN:nextjs-agent-rules -->
# This is NOT the Next.js you know

This version has breaking changes — APIs, conventions, and file structure may all differ from your training data. Read the relevant guide in `node_modules/next/dist/docs/` before writing any code. Heed deprecation notices.
<!-- END:nextjs-agent-rules -->

# Agent instructions for this repo

Keep this file short: it is loaded into every agent session. Hard caps, enforced by `src/agent-instructions.test.ts` in CI: `AGENTS.md` ≤ 8 KiB, `CLAUDE.md` ≤ 2 KiB (it only imports this file). Put long guides in `docs/` and link them here so agents read them on demand.

## Source of decisions and memory

This repo belongs to Allan Guerrero's Segundo Cerebro (`/Users/allanguerrero/Segundo-Cerebro`, repo `inmoautos/segundo-cerebro-brain`). It is the source of decisions, rules and memory; this file does not redefine them.

- Before substantive work, recover context: Engram project `tubemaster` (`mem_context`, then `mem_search` on the topic), then the brain's decisions with `python3 -I _meta/rutinas/ya-decidido.py "<topic>"` run from the brain root.
- Record durable decisions and results back in the brain (ODD task + Engram), not only here.
- Contribution workflow and checks: `CONTRIBUTING.md`. Product docs: `docs/getting-started.md`, `docs/interfaces.md`, `docs/troubleshooting.md`.
- Never read or print credential files. Merges to the default branch need Allan's explicit approval.
