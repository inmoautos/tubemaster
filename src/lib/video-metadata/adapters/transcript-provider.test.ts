import assert from "node:assert/strict";
import test from "node:test";
import type { ResolvedCredentials } from "../contracts";
import { createTranscriptProvider } from "./transcript-provider";

test("explicit public provider bypasses OAuth and unknown providers fail closed", async () => {
  let calls = 0;
  const provider = createTranscriptProvider({
    createOAuthClient: () => { throw new Error("OAuth must not run"); },
    createYtDlpProvider: () => ({ getTranscript: async () => { calls += 1; return { status: "available", text: "Public" }; } }),
  });
  assert.deepEqual(await provider.getTranscript({ videoId: "abcdefghijk", provider: "yt-dlp" }), { status: "available", text: "Public" });
  assert.deepEqual(await provider.getTranscript({ videoId: "abcdefghijk", provider: "invalid" }), { status: "unsupported", reason: "provider-missing" });
  assert.equal(calls, 1);
});

function makeCredentials(): ResolvedCredentials {
  return {
    credentialRef: { userId: "user-1" },
    accessToken: "access-token",
    refreshToken: "refresh-token",
    tokenExpiry: 111,
    scopeSet: new Set([
      "https://www.googleapis.com/auth/youtube.readonly",
      "https://www.googleapis.com/auth/youtube.force-ssl",
    ]),
  };
}

type TranscriptProviderStubs = {
  list: () => Promise<{ data: { items?: Array<{ id?: string; snippet?: { language?: string } }> } }>;
  download: (args: { id: string; tfmt: "srt" }) => Promise<{ data: ArrayBuffer | Buffer | string }>;
};

function makeProvider(stubs: TranscriptProviderStubs) {
  return createTranscriptProvider({
    provider: "youtube-captions",
    createOAuthClient: () => ({
      setCredentials: () => undefined,
    }),
    createYoutubeClient: () => ({
      captions: {
        list: async () => stubs.list(),
        download: async (args) => stubs.download(args),
      },
    }),
  });
}

test("transcript provider skips missing ids and downloads only the first valid track", async () => {
  const downloadedIds: string[] = [];
  const provider = makeProvider({
    list: async () => ({ data: { items: [
      { snippet: { language: "fr" } },
      { id: "", snippet: { language: "it" } },
      { id: "first", snippet: { language: "de" } },
      { id: "second", snippet: { language: "en" } },
    ] } }),
    download: async ({ id }) => {
      downloadedIds.push(id);
      return { data: "Transcript" };
    },
  });

  const result = await provider.getTranscript({ credentials: makeCredentials(), videoId: "video-1" });
  assert.deepEqual(result, { status: "available", text: "Transcript", language: "de" });
  assert.deepEqual(downloadedIds, ["first"]);
});

test("transcript provider omits language when selected track has none", async () => {
  const provider = makeProvider({
    list: async () => ({ data: { items: [{ id: "first" }, { id: "second", snippet: { language: "en" } }] } }),
    download: async () => ({ data: "Transcript" }),
  });
  assert.deepEqual(
    await provider.getTranscript({ credentials: makeCredentials(), videoId: "video-1" }),
    { status: "available", text: "Transcript" }
  );
});

test("transcript provider returns no-captions without downloading when all ids are absent", async () => {
  let downloads = 0;
  const provider = makeProvider({
    list: async () => ({ data: { items: [{}, { id: "" }] } }),
    download: async () => { downloads += 1; return { data: "unused" }; },
  });
  assert.deepEqual(
    await provider.getTranscript({ credentials: makeCredentials(), videoId: "video-1" }),
    { status: "unavailable", reason: "no-captions" }
  );
  assert.equal(downloads, 0);
});

test("transcript provider maps empty captions list to no-captions", async () => {
  const provider = makeProvider({
    list: async () => ({ data: { items: [] } }),
    download: async () => ({ data: Buffer.from("unused") }),
  });

  const result = await provider.getTranscript({
    credentials: makeCredentials(),
    videoId: "video-1",
  });

  assert.deepEqual(result, {
    status: "unavailable",
    reason: "no-captions",
  });
});

test("transcript provider maps captions.list quota errors as rate-limited retriable", async () => {
  const provider = makeProvider({
    list: async () => {
      throw {
        response: {
          status: 403,
          data: {
            error: {
              errors: [{ reason: "quotaExceeded" }],
            },
          },
          headers: { authorization: "Bearer should-never-leak" },
          config: { url: "https://www.googleapis.com/youtube/v3/captions" },
        },
      };
    },
    download: async () => ({ data: Buffer.from("unused") }),
  });

  const result = await provider.getTranscript({
    credentials: makeCredentials(),
    videoId: "video-1",
  });

  assert.deepEqual(result, {
    status: "unavailable",
    reason: "rate-limited",
    diagnostic: {
      stage: "captions-list",
      httpStatus: 403,
      apiReason: "quotaexceeded",
      retriable: true,
    },
  });
});

test("transcript provider maps captions.download forbidden as captions-not-downloadable", async () => {
  const provider = makeProvider({
    list: async () => ({
      data: {
        items: [{ id: "caption-1", snippet: { language: "es" } }],
      },
    }),
    download: async () => {
      throw {
        response: {
          status: 403,
          data: {
            error: {
              errors: [{ reason: "forbidden" }],
            },
          },
        },
      };
    },
  });

  const result = await provider.getTranscript({
    credentials: makeCredentials(),
    videoId: "video-1",
  });

  assert.deepEqual(result, {
    status: "unavailable",
    reason: "captions-not-downloadable",
    diagnostic: {
      stage: "captions-download",
      httpStatus: 403,
      apiReason: "forbidden",
      retriable: false,
    },
  });
});

test("transcript provider maps list auth errors as permissions-insufficient", async () => {
  const provider = makeProvider({
    list: async () => {
      throw {
        response: {
          status: 403,
          data: {
            error: {
              errors: [{ reason: "insufficientPermissions" }],
            },
          },
        },
      };
    },
    download: async () => ({ data: Buffer.from("unused") }),
  });

  const result = await provider.getTranscript({
    credentials: makeCredentials(),
    videoId: "video-1",
  });

  assert.deepEqual(result, {
    status: "unavailable",
    reason: "permissions-insufficient",
    diagnostic: {
      stage: "captions-list",
      httpStatus: 403,
      apiReason: "insufficientpermissions",
      retriable: false,
    },
  });
});

test("transcript provider maps 5xx errors as retriable api-error", async () => {
  const provider = makeProvider({
    list: async () => {
      throw {
        response: {
          status: 503,
          data: {
            error: {
              errors: [{ reason: "backendError" }],
            },
          },
        },
      };
    },
    download: async () => ({ data: Buffer.from("unused") }),
  });

  const result = await provider.getTranscript({
    credentials: makeCredentials(),
    videoId: "video-1",
  });

  assert.deepEqual(result, {
    status: "unavailable",
    reason: "api-error",
    diagnostic: {
      stage: "captions-list",
      httpStatus: 503,
      apiReason: "backenderror",
      retriable: true,
    },
  });
});

test("transcript provider keeps unknown as safe fallback and sanitizes apiReason", async () => {
  const provider = makeProvider({
    list: async () => {
      throw {
        response: {
          status: 418,
          data: {
            error: {
              errors: [{ reason: "token=SECRET&scope=*" }],
            },
          },
        },
        config: {
          headers: { authorization: "Bearer SECRET" },
          url: "https://private.example/internal",
        },
      };
    },
    download: async () => ({ data: Buffer.from("unused") }),
  });

  const result = await provider.getTranscript({
    credentials: makeCredentials(),
    videoId: "video-1",
  });

  assert.deepEqual(result, {
    status: "unavailable",
    reason: "unknown",
    diagnostic: {
      stage: "captions-list",
      httpStatus: 418,
      apiReason: "tokensecretscope",
      retriable: false,
    },
  });
});

test("transcript provider maps empty normalized SRT to no-captions", async () => {
  const provider = makeProvider({
    list: async () => ({
      data: {
        items: [{ id: "caption-1", snippet: { language: "es" } }],
      },
    }),
    download: async () => ({
      data: Buffer.from("1\n00:00:00,100 --> 00:00:01,000\n\n", "utf8"),
    }),
  });

  const result = await provider.getTranscript({
    credentials: makeCredentials(),
    videoId: "video-1",
  });

  assert.deepEqual(result, {
    status: "unavailable",
    reason: "no-captions",
  });
});

test("transcript provider returns unsupported when provider is not youtube-captions", async () => {
  const provider = createTranscriptProvider({ provider: "disabled" });
  const result = await provider.getTranscript({
    credentials: makeCredentials(),
    videoId: "video-1",
  });

  assert.deepEqual(result, {
    status: "unsupported",
    reason: "provider-missing",
  });
});

test("read-only session (no force-ssl) routes youtube-captions to yt-dlp without calling the captions API", async () => {
  let ytDlpCalls = 0;
  const provider = createTranscriptProvider({
    provider: "youtube-captions",
    createOAuthClient: () => { throw new Error("OAuth must not run"); },
    createYoutubeClient: () => { throw new Error("captions API must not run"); },
    createYtDlpProvider: () => ({ getTranscript: async () => { ytDlpCalls += 1; return { status: "available", text: "Public", language: "es" }; } }),
  });
  const readOnly: ResolvedCredentials = {
    ...makeCredentials(),
    scopeSet: new Set(["https://www.googleapis.com/auth/youtube.readonly"]),
  };
  assert.deepEqual(await provider.getTranscript({ credentials: readOnly, videoId: "abcdefghijk" }), { status: "available", text: "Public", language: "es" });
  assert.equal(ytDlpCalls, 1);
});

test("session with force-ssl keeps using the captions API and never calls yt-dlp", async () => {
  const provider = createTranscriptProvider({
    provider: "youtube-captions",
    createOAuthClient: () => ({ setCredentials: () => undefined }),
    createYoutubeClient: () => ({ captions: {
      list: async () => ({ data: { items: [{ id: "c1" }] } }),
      download: async () => ({ data: "1\n00:00:00,000 --> 00:00:01,000\nFrom API\n" }),
    } }),
    createYtDlpProvider: () => ({ getTranscript: async () => { throw new Error("yt-dlp must not run"); } }),
  });
  const result = await provider.getTranscript({ credentials: makeCredentials(), videoId: "abcdefghijk" });
  assert.equal(result.status, "available");
});

test("YOUTUBE_TRANSCRIPT_LANGUAGES is plumbed into the default yt-dlp provider (es first by default)", async () => {
  const seen: Array<string[] | undefined> = [];
  const original = process.env.YOUTUBE_TRANSCRIPT_LANGUAGES;
  try {
    for (const value of [undefined, "pt,en"]) {
      if (value === undefined) delete process.env.YOUTUBE_TRANSCRIPT_LANGUAGES; else process.env.YOUTUBE_TRANSCRIPT_LANGUAGES = value;
      createTranscriptProvider({ createYtDlpProvider: (options) => { seen.push(options?.languages); return { getTranscript: async () => ({ status: "unavailable", reason: "no-captions" }) }; } });
    }
  } finally {
    if (original === undefined) delete process.env.YOUTUBE_TRANSCRIPT_LANGUAGES; else process.env.YOUTUBE_TRANSCRIPT_LANGUAGES = original;
  }
  assert.deepEqual(seen, [["es", "en"], ["pt", "en"]]);
});

test("allowPublicFallback=false skips the yt-dlp fallback without scopes; default keeps it", async () => {
  let calls = 0;
  const provider = createTranscriptProvider({
    createYtDlpProvider: () => ({ getTranscript: async () => { calls += 1; return { status: "available", text: "Public" }; } }),
  });
  const credentials = { ...makeCredentials(), scopeSet: new Set(["https://www.googleapis.com/auth/youtube.readonly"]) };
  assert.deepEqual(await provider.getTranscript({ credentials, videoId: "abcdefghijk", allowPublicFallback: false }), { status: "unsupported", reason: "provider-missing" });
  assert.equal(calls, 0);
  assert.deepEqual(await provider.getTranscript({ credentials, videoId: "abcdefghijk" }), { status: "available", text: "Public" });
  assert.equal(calls, 1);
});
