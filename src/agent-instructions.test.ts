import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

// Always-loaded agent instructions must stay small (Allan, 2026-12-01).
const LIMITS: Record<string, number> = {
  "AGENTS.md": 8 * 1024,
  "CLAUDE.md": 2 * 1024,
};

for (const [file, limit] of Object.entries(LIMITS)) {
  test(`${file} stays within ${limit} bytes`, () => {
    const size = Buffer.byteLength(readFileSync(file, "utf8"), "utf8");
    assert.ok(size <= limit, `${file} is ${size} bytes; cap is ${limit}. Move detail to docs/ and link it.`);
  });
}

test("CLAUDE.md delegates to AGENTS.md", () => {
  assert.match(readFileSync("CLAUDE.md", "utf8"), /@AGENTS\.md/);
});

test("AGENTS.md points to the Segundo Cerebro as source of decisions", () => {
  assert.match(readFileSync("AGENTS.md", "utf8"), /Segundo-Cerebro/);
});
