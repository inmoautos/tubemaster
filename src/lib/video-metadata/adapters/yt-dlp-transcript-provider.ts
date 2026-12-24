import { spawn } from "node:child_process";
import { mkdtemp, readFile, readdir, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import type { TranscriptResult } from "../contracts";

const VIDEO_ID_PATTERN = /^[A-Za-z0-9_-]{11}$/;
const ABSENT_STDERR_PATTERN = /no subtitles|subtitles? (are )?not available|requested format is not available/i;
const NO_SUBTITLES_PATTERN = /no subtitles (?:for the requested languages|available)|there are no subtitles/i;
const SUBTITLE_FILE_PATTERN = /^subtitle(?:\..+)?\.(?:vtt|srt)$/i;

type RunResult = { exitCode: number | null; stdout: string; stderr: string };
type Runner = (args: string[], timeoutMs: number) => Promise<RunResult>;
type Dependencies = { command?: string; languages?: string[]; timeoutMs?: number; run?: Runner };

function runCommand(command: string): Runner {
  return (args, timeoutMs) => new Promise((resolve, reject) => {
    const child = spawn(command, args, { shell: false, stdio: ["ignore", "pipe", "pipe"] });
    let stdout = "";
    let stderr = "";
    let settled = false;
    const timer = setTimeout(() => {
      if (settled) return;
      settled = true;
      child.kill("SIGKILL");
      reject(Object.assign(new Error("timeout"), { code: "ETIMEDOUT" }));
    }, timeoutMs);
    child.stdout.setEncoding("utf8").on("data", (chunk: string) => { stdout += chunk; });
    child.stderr.setEncoding("utf8").on("data", (chunk: string) => { stderr += chunk; });
    child.on("error", (error) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      reject(error);
    });
    child.on("close", (exitCode) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      resolve({ exitCode, stdout, stderr });
    });
  });
}

function normalizeCaptions(payload: string) {
  const lines: string[] = [];
  for (const block of payload.replace(/\r\n?/g, "\n").split(/\n{2,}/)) {
    const parts = block.split("\n").map((line) => line.trim());
    const timestamp = parts.findIndex((line) => /^\d{1,2}:\d{2}:\d{2}[,.]\d{3}\s+-->/.test(line));
    if (timestamp < 0) continue;
    for (const line of parts.slice(timestamp + 1)) {
      const cleaned = line.replace(/<\d{1,2}:\d{2}:\d{2}[,.]\d{3}>/g, "")
        .replace(/<\/?(?:b|i|u|c(?:\.[^ >]+)?|v(?:\s+[^>]*)?|lang(?:\s+[^>]*)?)>/gi, "")
        .replace(/\s+/g, " ").trim();
      if (cleaned && lines[lines.length - 1] !== cleaned) lines.push(cleaned);
    }
  }
  return lines.join("\n");
}

function failure(errorCode: "timeout" | "process-error" | "non-zero-exit" | "malformed-output", retriable = false): TranscriptResult {
  return { status: "unavailable", reason: "unknown", diagnostic: { stage: "public-video", errorCode, retriable } };
}

export function createYtDlpTranscriptProvider(deps: Dependencies = {}) {
  const run = deps.run ?? runCommand(deps.command ?? "yt-dlp");
  const languages = [...new Set((deps.languages ?? ["en", "es"]).map((value) => value.trim()).filter(Boolean))];
  return {
    async getTranscript({ videoId }: { videoId: string }): Promise<TranscriptResult> {
      if (!VIDEO_ID_PATTERN.test(videoId) || languages.length === 0) {
        return { status: "unavailable", reason: "no-captions" };
      }
      let absent = false;
      let malformed = false;
      // Order: manual captions for every language, then original-language auto
      // captions (`xx-orig`) for every language, and only then plain auto captions
      // (which YouTube may serve as machine translations). Worst case is
      // 3 x languages runs (6 with the default en,es).
      const attempts = [
        ...languages.map((language) => ({ language, automatic: false, code: language })),
        ...languages.map((language) => ({ language, automatic: true, code: `${language}-orig` })),
        ...languages.map((language) => ({ language, automatic: true, code: language })),
      ];
      for (const { language, automatic, code } of attempts) {
        let directory: string | undefined;
        try {
          directory = await mkdtemp(join(tmpdir(), "tubemaster-subs-"));
          const result = await run([
            "--skip-download", "--no-warnings", automatic ? "--write-auto-subs" : "--write-subs",
            "--sub-langs", code, "--sub-format", "vtt/srt", "--output", join(directory, "subtitle"),
            `https://www.youtube.com/watch?v=${videoId}`,
          ], deps.timeoutMs ?? 15_000);
          if (result.exitCode !== 0) {
            absent ||= ABSENT_STDERR_PATTERN.test(result.stderr);
            continue;
          }
          let payload = result.stdout;
          if (!normalizeCaptions(payload)) {
            const files = (await readdir(directory)).filter((name) => SUBTITLE_FILE_PATTERN.test(name));
            const selected = files.find((name) => name.endsWith(".vtt")) ?? files[0];
            if (selected) payload = await readFile(join(directory, selected), "utf8");
          }
          const text = normalizeCaptions(payload);
          if (text) return { status: "available", text, language };
          // yt-dlp exits 0 and writes no file when the requested language does not exist.
          if (NO_SUBTITLES_PATTERN.test(result.stdout) || NO_SUBTITLES_PATTERN.test(result.stderr)) absent = true;
          else malformed = true;
        } catch (error) {
          return failure(error instanceof Error && (error as Error & { code?: string }).code === "ETIMEDOUT" ? "timeout" : "process-error", true);
        } finally {
          if (directory) {
            try { await rm(directory, { recursive: true, force: true }); }
            catch { return failure("process-error", true); }
          }
        }
      }
      // Precedence: an explicit "no subtitles" signal from any attempt wins over
      // malformed output, which wins over a plain non-zero exit.
      if (absent) return { status: "unavailable", reason: "no-captions" };
      return failure(malformed ? "malformed-output" : "non-zero-exit");
    },
  };
}
