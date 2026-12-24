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
type Dependencies = {
  command?: string;
  languages?: string[];
  timeoutMs?: number;
  /** Overall budget for every yt-dlp run of one transcript request. */
  totalTimeoutMs?: number;
  now?: () => number;
  run?: Runner;
};

export const DEFAULT_TOTAL_TIMEOUT_MS = 45_000;

// yt-dlp matches --sub-langs entries with re.fullmatch. A bare "es" would miss
// regional manual tracks, so a language also matches an uppercase region
// (es-MX, en-GB) or a UN M.49 numeric region (es-419). Lowercase suffixes such as
// en-es / es-en are machine translations and must not match; neither must -orig.
const REGION = "(?:-[A-Z]{2}|-[0-9]{3})?";
const escapeRegex = (value: string) => value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
export function manualLangPattern(language: string) { return `${escapeRegex(language)}${REGION}`; }
export function originalLangPattern(language: string) { return `${escapeRegex(language)}${REGION}-orig`; }

function languageOfFile(name: string, languages: string[]) {
  const code = name.replace(/^subtitle\./i, "").replace(/\.(?:vtt|srt)$/i, "");
  return languages.find((language) => new RegExp(`^${manualLangPattern(language)}(?:-orig)?$`).test(code));
}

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
      // Order: manual captions (all languages in one run, regional variants
      // included), then original-language auto captions (`xx-orig`), and only then
      // plain auto captions (which YouTube may serve as machine translations).
      // Worst case is 3 runs, also bounded by one overall time budget.
      const attempts = [
        { automatic: false, code: languages.map(manualLangPattern).join(",") },
        { automatic: true, code: languages.map(originalLangPattern).join(",") },
        { automatic: true, code: languages.map(escapeRegex).join(",") },
      ];
      const now = deps.now ?? Date.now;
      const deadline = now() + (deps.totalTimeoutMs ?? DEFAULT_TOTAL_TIMEOUT_MS);
      for (const { automatic, code } of attempts) {
        const remaining = deadline - now();
        if (remaining <= 0) return failure("timeout", true);
        let directory: string | undefined;
        try {
          directory = await mkdtemp(join(tmpdir(), "tubemaster-subs-"));
          const result = await run([
            "--skip-download", "--no-warnings", automatic ? "--write-auto-subs" : "--write-subs",
            "--sub-langs", code, "--sub-format", "vtt/srt", "--output", join(directory, "subtitle"),
            `https://www.youtube.com/watch?v=${videoId}`,
          ], Math.min(deps.timeoutMs ?? 15_000, remaining));
          if (result.exitCode !== 0) {
            absent ||= ABSENT_STDERR_PATTERN.test(result.stderr);
            continue;
          }
          const files = (await readdir(directory)).filter((name) => SUBTITLE_FILE_PATTERN.test(name));
          // Prefer the configured language order, then vtt over srt.
          const vttFirst = [...files].sort((a, b) => Number(b.endsWith(".vtt")) - Number(a.endsWith(".vtt")));
          const ranked = languages.flatMap((language) => vttFirst.filter((name) => languageOfFile(name, languages) === language));
          const selected = ranked[0] ?? vttFirst[0];
          let text = "";
          let language = languages[0];
          if (selected) {
            text = normalizeCaptions(await readFile(join(directory, selected), "utf8"));
            language = languageOfFile(selected, languages) ?? language;
          }
          if (!text) text = normalizeCaptions(result.stdout);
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
