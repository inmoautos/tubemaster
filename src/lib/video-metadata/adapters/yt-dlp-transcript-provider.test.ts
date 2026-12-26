import assert from "node:assert/strict";
import test from "node:test";
import { access, writeFile } from "node:fs/promises";
import { dirname } from "node:path";
import { createYtDlpTranscriptProvider, parseTranscriptLanguages } from "./yt-dlp-transcript-provider";

const videoId = "abcdefghijk";
const R = "(?:-[A-Z]{2}|-[0-9]{3})?";
const MANUAL_EN_ES = `es${R},en${R}`;
const ORIG_EN_ES = `es${R}-orig,en${R}-orig`;
const AUTO_EN_ES = "es,en";
// yt-dlp --sub-langs entries are matched with re.fullmatch.
const matches = (pattern: string, code: string) => pattern.split(",").some((entry) => new RegExp(`^(?:${entry})$`).test(code));

test("manual captions precede auto captions and normalize VTT", async () => {
  const calls: string[][] = [];
  const provider = createYtDlpTranscriptProvider({ run: async (args) => {
    calls.push(args);
    return args.includes("--write-subs")
      ? { exitCode: 1, stdout: "", stderr: "no subtitles" }
      : { exitCode: 0, stdout: "WEBVTT\n\ncue-id\n00:00:00.000 --> 00:00:01.000\n<b>Hello</b>\n", stderr: "" };
  } });
  assert.deepEqual(await provider.getTranscript({ videoId }), { status: "available", text: "Hello", language: "es" });
  assert.equal(calls.length, 2);
  for (const call of calls) assert.equal(call[0], "--ignore-config");
  assert.equal(calls[0]?.[calls[0].indexOf("--sub-langs") + 1], MANUAL_EN_ES);
  assert.equal(calls[0]?.at(-1), `https://www.youtube.com/watch?v=${videoId}`);
});

test("reads yt-dlp subtitle files and removes the temporary directory", async () => {
  let directory = "";
  const provider = createYtDlpTranscriptProvider({ run: async (args) => {
    const output = args[args.indexOf("--output") + 1];
    directory = dirname(output);
    await writeFile(`${output}.en.vtt`, "WEBVTT\n\n00:00:00.000 --> 00:00:01.000\nFrom file\n");
    return { exitCode: 0, stdout: "", stderr: "" };
  } });
  assert.deepEqual(await provider.getTranscript({ videoId }), { status: "available", text: "From file", language: "en" });
  await assert.rejects(access(directory));
});

test("reads SRT and cleans output after non-zero exits", async () => {
  const directories: string[] = [];
  const provider = createYtDlpTranscriptProvider({ run: async (args) => {
    const output = args[args.indexOf("--output") + 1];
    directories.push(dirname(output));
    if (args.includes("--write-subs")) return { exitCode: 1, stdout: "", stderr: "no subtitles" };
    await writeFile(`${output}.en.srt`, "1\n00:00:00,000 --> 00:00:01,000\nSRT caption\n");
    return { exitCode: 0, stdout: "", stderr: "" };
  } });
  assert.deepEqual(await provider.getTranscript({ videoId }), { status: "available", text: "SRT caption", language: "en" });
  assert.notEqual(directories[0], directories[1]);
  for (const directory of directories) await assert.rejects(access(directory));
});

test("cleans temporary output on command errors and preserves timeout mapping", async () => {
  let directory = "";
  const provider = createYtDlpTranscriptProvider({ run: async (args) => {
    directory = dirname(args[args.indexOf("--output") + 1]);
    throw Object.assign(new Error("private"), { code: "ETIMEDOUT" });
  } });
  assert.deepEqual(await provider.getTranscript({ videoId }), {
    status: "unavailable", reason: "unknown",
    diagnostic: { stage: "public-video", errorCode: "timeout", retriable: true },
  });
  await assert.rejects(access(directory));
});

test("process failures are sanitized and never fall back", async () => {
  const provider = createYtDlpTranscriptProvider({ run: async () => { throw new Error("secret token"); } });
  const result = await provider.getTranscript({ videoId });
  assert.deepEqual(result, { status: "unavailable", reason: "unknown", diagnostic: { stage: "public-video", errorCode: "process-error", retriable: true } });
  assert.doesNotMatch(JSON.stringify(result), /secret/);
});

test("rejects non-video inputs without running a command", async () => {
  const provider = createYtDlpTranscriptProvider({ run: async () => { throw new Error("must not run"); } });
  assert.deepEqual(await provider.getTranscript({ videoId: "https://example.com" }), { status: "unavailable", reason: "no-captions" });
});

const noSubsStdout = "[youtube] abcdefghijk: Downloading webpage\n[info] There are no subtitles for the requested languages\n";
const realVtt = "WEBVTT\nKind: captions\nLanguage: es\n\n00:00:01.000 --> 00:00:03.090 align:start position:0%\n \nEstás<00:00:01.400><c> pensando</c><00:00:01.900><c> en</c><00:00:02.000><c> vender</c>\n\n00:00:03.090 --> 00:00:03.100 align:start position:0%\nEstás pensando en vender\n \n";

test("Spanish-only video: exit 0 without files for en falls through to es auto captions (original language)", async () => {
  const requested: string[] = [];
  const provider = createYtDlpTranscriptProvider({ run: async (args) => {
    const langs = args[args.indexOf("--sub-langs") + 1];
    requested.push(`${args.includes("--write-auto-subs") ? "auto" : "manual"}:${langs}`);
    if (langs === ORIG_EN_ES && args.includes("--write-auto-subs")) {
      const output = args[args.indexOf("--output") + 1];
      await writeFile(`${output}.es-orig.vtt`, realVtt);
      return { exitCode: 0, stdout: "[info] Writing video subtitles\n", stderr: "" };
    }
    return { exitCode: 0, stdout: noSubsStdout, stderr: "" };
  } });
  assert.deepEqual(await provider.getTranscript({ videoId }), { status: "available", text: "Estás pensando en vender", language: "es" });
  assert.deepEqual(requested, [`manual:${MANUAL_EN_ES}`, `auto:${ORIG_EN_ES}`]);
});

test("exit 0 reporting no subtitles for every language is no-captions, not malformed output", async () => {
  const provider = createYtDlpTranscriptProvider({ run: async () => ({ exitCode: 0, stdout: noSubsStdout, stderr: "" }) });
  assert.deepEqual(await provider.getTranscript({ videoId }), { status: "unavailable", reason: "no-captions" });
});

function recorder(respond: (kind: string, langs: string, output: string) => Promise<{ exitCode: number; stdout: string; stderr: string }>) {
  const requested: string[] = [];
  const run = async (args: string[]) => {
    const langs = args[args.indexOf("--sub-langs") + 1];
    const kind = args.includes("--write-auto-subs") ? "auto" : "manual";
    requested.push(`${kind}:${langs}`);
    return respond(kind, langs, args[args.indexOf("--output") + 1]);
  };
  return { requested, run };
}

test("no captions anywhere: bounded sequence is 2 runs (manual, then -orig), never plain auto", async () => {
  const { requested, run } = recorder(async () => ({ exitCode: 0, stdout: noSubsStdout, stderr: "" }));
  const provider = createYtDlpTranscriptProvider({ run });
  assert.deepEqual(await provider.getTranscript({ videoId }), { status: "unavailable", reason: "no-captions" });
  assert.deepEqual(requested, [`manual:${MANUAL_EN_ES}`, `auto:${ORIG_EN_ES}`]);
});

test("only plain en/es auto captions exist (possible machine translation): no-captions and no third run", async () => {
  const { requested, run } = recorder(async (kind, langs, output) => {
    if (kind === "auto" && langs === AUTO_EN_ES) {
      await writeFile(`${output}.en.vtt`, "WEBVTT\n\n00:00:00.000 --> 00:00:01.000\nMachine translated\n");
      return { exitCode: 0, stdout: "", stderr: "" };
    }
    return { exitCode: 0, stdout: noSubsStdout, stderr: "" };
  });
  const provider = createYtDlpTranscriptProvider({ run });
  assert.deepEqual(await provider.getTranscript({ videoId }), { status: "unavailable", reason: "no-captions" });
  assert.equal(requested.length, 2);
  assert.ok(!requested.includes(`auto:${AUTO_EN_ES}`));
});

test("deps.languages override replaces the defaults and bounds runs to 2", async () => {
  const { requested, run } = recorder(async () => ({ exitCode: 0, stdout: noSubsStdout, stderr: "" }));
  const provider = createYtDlpTranscriptProvider({ run, languages: [" fr ", "fr", "de", ""] });
  assert.deepEqual(await provider.getTranscript({ videoId }), { status: "unavailable", reason: "no-captions" });
  assert.deepEqual(requested, [`manual:fr${R},de${R}`, `auto:fr${R}-orig,de${R}-orig`]);
});

test("default language preference is Spanish first; YOUTUBE_TRANSCRIPT_LANGUAGES parsing validates", () => {
  assert.deepEqual(parseTranscriptLanguages(undefined), ["es", "en"]);
  assert.deepEqual(parseTranscriptLanguages(""), ["es", "en"]);
  assert.deepEqual(parseTranscriptLanguages("pt, en,pt"), ["pt", "en"]);
  const warnings: string[] = [];
  assert.deepEqual(parseTranscriptLanguages("es,../x", (m) => warnings.push(m)), ["es", "en"]);
  assert.equal(warnings.length, 1);
});

test("a Spanish video with manual es and en returns Spanish by default", async () => {
  const { run } = recorder(async (_kind, _langs, output) => {
    await writeFile(`${output}.en.vtt`, "WEBVTT\n\n00:00:00.000 --> 00:00:01.000\nEnglish\n");
    await writeFile(`${output}.es.vtt`, realVtt);
    return { exitCode: 0, stdout: "", stderr: "" };
  });
  assert.deepEqual(await createYtDlpTranscriptProvider({ run }).getTranscript({ videoId }), { status: "available", text: "Estás pensando en vender", language: "es" });
});

test("empty best-ranked file falls through to the next downloaded file", async () => {
  const { run } = recorder(async (_kind, _langs, output) => {
    await writeFile(`${output}.es.vtt`, "WEBVTT\n\n");
    await writeFile(`${output}.en.vtt`, "WEBVTT\n\n00:00:00.000 --> 00:00:01.000\nEnglish\n");
    return { exitCode: 0, stdout: "", stderr: "" };
  });
  assert.deepEqual(await createYtDlpTranscriptProvider({ run }).getTranscript({ videoId }), { status: "available", text: "English", language: "en" });
});

test("an earlier transient failure (429) is not masked by a later 'no subtitles'", async () => {
  let n = 0;
  const provider = createYtDlpTranscriptProvider({ run: async () => {
    n += 1;
    return n === 1
      ? { exitCode: 1, stdout: "", stderr: "ERROR: HTTP Error 429: Too Many Requests" }
      : { exitCode: 0, stdout: noSubsStdout, stderr: "" };
  } });
  assert.deepEqual(await provider.getTranscript({ videoId }), {
    status: "unavailable", reason: "unknown",
    diagnostic: { stage: "public-video", errorCode: "non-zero-exit", retriable: true },
  });
});

test("manual pattern matches regional manual tracks but not machine translations or -orig", () => {
  const manual = MANUAL_EN_ES;
  for (const code of ["es", "en", "es-419", "es-MX", "es-ES", "en-US", "en-GB"]) assert.equal(matches(manual, code), true, code);
  for (const code of ["en-es", "es-en", "es-orig", "en-orig", "es-419-orig", "fr", "esp"]) assert.equal(matches(manual, code), false, code);
});

test("original pattern matches xx-orig (regional too) but not plain or translated tracks", () => {
  for (const code of ["es-orig", "en-orig", "es-419-orig", "en-US-orig"]) assert.equal(matches(ORIG_EN_ES, code), true, code);
  for (const code of ["es", "en-es", "es-en", "en-es-orig"]) assert.equal(matches(ORIG_EN_ES, code), false, code);
  for (const code of ["es", "en"]) assert.equal(matches(AUTO_EN_ES, code), true, code);
  for (const code of ["en-es", "es-419", "es-orig"]) assert.equal(matches(AUTO_EN_ES, code), false, code);
});

test("a regional manual track (es-419) is returned with the base language", async () => {
  const { run } = recorder(async (kind, _langs, output) => {
    await writeFile(`${output}.es-419.vtt`, realVtt);
    return { exitCode: 0, stdout: "[info] Writing video subtitles\n", stderr: "" };
  });
  const provider = createYtDlpTranscriptProvider({ run });
  assert.deepEqual(await provider.getTranscript({ videoId }), { status: "available", text: "Estás pensando en vender", language: "es" });
});

test("when several languages are downloaded the configured order wins", async () => {
  const { run } = recorder(async (_kind, _langs, output) => {
    await writeFile(`${output}.es-MX.vtt`, realVtt);
    await writeFile(`${output}.en-US.vtt`, "WEBVTT\n\n00:00:00.000 --> 00:00:01.000\nHi there\n");
    return { exitCode: 0, stdout: "", stderr: "" };
  });
  const provider = createYtDlpTranscriptProvider({ run, languages: ["en", "es"] });
  assert.deepEqual(await provider.getTranscript({ videoId }), { status: "available", text: "Hi there", language: "en" });
});

test("overall time budget bounds the attempts and caps each run's timeout", async () => {
  let clock = 0;
  const timeouts: number[] = [];
  const provider = createYtDlpTranscriptProvider({
    totalTimeoutMs: 10_000, timeoutMs: 15_000, now: () => clock,
    run: async (_args, timeoutMs) => { timeouts.push(timeoutMs); clock += timeoutMs; return { exitCode: 0, stdout: noSubsStdout, stderr: "" }; },
  });
  assert.deepEqual(await provider.getTranscript({ videoId }), {
    status: "unavailable", reason: "unknown",
    diagnostic: { stage: "public-video", errorCode: "timeout", retriable: true },
  });
  assert.deepEqual(timeouts, [10_000]);
});

test("real yt-dlp 'no subtitles' stdout/stderr text is no-captions", async () => {
  const stdout = "[youtube] Extracting URL: https://www.youtube.com/watch?v=abcdefghijk\n[youtube] abcdefghijk: Downloading webpage\n[info] abcdefghijk: There are no subtitles for the requested languages\n[info] There are no subtitles for the requested languages\n";
  const provider = createYtDlpTranscriptProvider({ run: async () => ({ exitCode: 0, stdout, stderr: "" }) });
  assert.deepEqual(await provider.getTranscript({ videoId }), { status: "unavailable", reason: "no-captions" });
});

test("JD-B-007: a temp-dir cleanup failure does not discard a transcript that was already read", async () => {
  const { chmod, mkdir } = await import("node:fs/promises");
  let locked = "";
  const provider = createYtDlpTranscriptProvider({ run: async (args) => {
    const output = args[args.indexOf("--output") + 1];
    await writeFile(`${output}.en.vtt`, "WEBVTT\n\n00:00:00.000 --> 00:00:01.000\nKept\n");
    locked = `${dirname(output)}/locked`;
    await mkdir(locked);
    await writeFile(`${locked}/x`, "x");
    await chmod(locked, 0o500); // rm cannot unlink inside it
    return { exitCode: 0, stdout: "", stderr: "" };
  } });
  try {
    assert.deepEqual(await provider.getTranscript({ videoId }), { status: "available", text: "Kept", language: "en" });
  } finally {
    if (locked) {
      await chmod(locked, 0o700);
      const { rm } = await import("node:fs/promises");
      await rm(dirname(locked), { recursive: true, force: true });
    }
  }
});
