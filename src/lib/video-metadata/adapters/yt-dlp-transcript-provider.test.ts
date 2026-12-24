import assert from "node:assert/strict";
import test from "node:test";
import { access, writeFile } from "node:fs/promises";
import { dirname } from "node:path";
import { createYtDlpTranscriptProvider } from "./yt-dlp-transcript-provider";

const videoId = "abcdefghijk";

test("manual captions precede auto captions and normalize VTT", async () => {
  const calls: string[][] = [];
  const provider = createYtDlpTranscriptProvider({ run: async (args) => {
    calls.push(args);
    return args.includes("--write-subs")
      ? { exitCode: 1, stdout: "", stderr: "no subtitles" }
      : { exitCode: 0, stdout: "WEBVTT\n\ncue-id\n00:00:00.000 --> 00:00:01.000\n<b>Hello</b>\n", stderr: "" };
  } });
  assert.deepEqual(await provider.getTranscript({ videoId }), { status: "available", text: "Hello", language: "en" });
  assert.equal(calls.length, 3);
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
    if (langs === "es-orig" && args.includes("--write-auto-subs")) {
      const output = args[args.indexOf("--output") + 1];
      await writeFile(`${output}.es-orig.vtt`, realVtt);
      return { exitCode: 0, stdout: "[info] Writing video subtitles\n", stderr: "" };
    }
    return { exitCode: 0, stdout: noSubsStdout, stderr: "" };
  } });
  assert.deepEqual(await provider.getTranscript({ videoId }), { status: "available", text: "Estás pensando en vender", language: "es" });
  assert.deepEqual(requested, ["manual:en", "manual:es", "auto:en-orig", "auto:es-orig"]);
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

test("no captions anywhere: full bounded sequence is 3 x languages runs (6 for en,es), originals before plain auto", async () => {
  const { requested, run } = recorder(async () => ({ exitCode: 0, stdout: noSubsStdout, stderr: "" }));
  const provider = createYtDlpTranscriptProvider({ run });
  assert.deepEqual(await provider.getTranscript({ videoId }), { status: "unavailable", reason: "no-captions" });
  assert.deepEqual(requested, ["manual:en", "manual:es", "auto:en-orig", "auto:es-orig", "auto:en", "auto:es"]);
});

test("plain auto tier is reached last and reports the language that matched", async () => {
  const { requested, run } = recorder(async (kind, langs, output) => {
    if (kind === "auto" && langs === "es") {
      await writeFile(`${output}.es.vtt`, realVtt);
      return { exitCode: 0, stdout: "", stderr: "" };
    }
    return { exitCode: 0, stdout: noSubsStdout, stderr: "" };
  });
  const provider = createYtDlpTranscriptProvider({ run });
  assert.deepEqual(await provider.getTranscript({ videoId }), { status: "available", text: "Estás pensando en vender", language: "es" });
  assert.deepEqual(requested, ["manual:en", "manual:es", "auto:en-orig", "auto:es-orig", "auto:en", "auto:es"]);
});

test("deps.languages override replaces the defaults and bounds runs to 3 x languages", async () => {
  const { requested, run } = recorder(async () => ({ exitCode: 0, stdout: noSubsStdout, stderr: "" }));
  const provider = createYtDlpTranscriptProvider({ run, languages: [" fr ", "fr", "de", ""] });
  assert.deepEqual(await provider.getTranscript({ videoId }), { status: "unavailable", reason: "no-captions" });
  assert.deepEqual(requested, ["manual:fr", "manual:de", "auto:fr-orig", "auto:de-orig", "auto:fr", "auto:de"]);
});
