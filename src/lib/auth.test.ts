import assert from "node:assert/strict";
import test from "node:test";
import {
  buildGoogleLoopbackAuthUrl,
  YOUTUBE_ANALYTICS_READ_SCOPE,
  YOUTUBE_FORCE_SSL_SCOPE,
  resolveYoutubeScopes,
  resetWriteScopesWarningForTests,
  startGoogleDeviceAuthorization,
  createAuthOptions,
  YOUTUBE_SCOPES,
  YOUTUBE_SCOPES_STRING,
} from "./auth";

// Every assertion below derives scopes from an explicit env object (or clears the
// ambient variable), so results never depend on the shell's TUBEMASTER_WRITE_SCOPES.
const DEFAULT_SCOPES = resolveYoutubeScopes({});

test("YOUTUBE_ANALYTICS_READ_SCOPE equals the analytics readonly scope", () => {
  assert.equal(
    YOUTUBE_ANALYTICS_READ_SCOPE,
    "https://www.googleapis.com/auth/yt-analytics.readonly",
  );
});

test("YOUTUBE_SCOPES includes the analytics readonly scope", () => {
  assert.equal(DEFAULT_SCOPES.includes(YOUTUBE_ANALYTICS_READ_SCOPE), true);
  assert.equal(DEFAULT_SCOPES.length, 5);
});

const READ_ONLY = [
  "openid",
  "email",
  "profile",
  "https://www.googleapis.com/auth/youtube.readonly",
  "https://www.googleapis.com/auth/yt-analytics.readonly",
];
const WRITE = [
  "https://www.googleapis.com/auth/youtube",
  "https://www.googleapis.com/auth/youtube.force-ssl",
  "https://www.googleapis.com/auth/youtube.upload",
];

test("default YouTube scopes are read-only (no write scopes)", () => {
  assert.deepEqual([...DEFAULT_SCOPES].sort(), [...READ_ONLY].sort());
  for (const w of WRITE) assert.equal(DEFAULT_SCOPES.includes(w), false);
  assert.equal(DEFAULT_SCOPES.includes(YOUTUBE_FORCE_SSL_SCOPE), false);
});

test("resolveYoutubeScopes is read-only unless TUBEMASTER_WRITE_SCOPES=1", () => {
  assert.deepEqual([...resolveYoutubeScopes({})].sort(), [...READ_ONLY].sort());
  for (const v of ["0", "", "true", "yes"]) {
    assert.deepEqual([...resolveYoutubeScopes({ TUBEMASTER_WRITE_SCOPES: v })].sort(), [...READ_ONLY].sort());
  }
});

test("resolveYoutubeScopes adds youtube and youtube.force-ssl only with opt-in", () => {
  const scopes = resolveYoutubeScopes({ TUBEMASTER_WRITE_SCOPES: "1" });
  for (const s of READ_ONLY) assert.equal(scopes.includes(s), true);
  assert.equal(scopes.includes("https://www.googleapis.com/auth/youtube"), true);
  assert.equal(scopes.includes(YOUTUBE_FORCE_SSL_SCOPE), true);
  assert.equal(scopes.length, 7);
});

test("buildGoogleLoopbackAuthUrl includes redirect_uri in generated URL", () => {
  process.env.GOOGLE_CLIENT_ID = "test-client-id";
  process.env.GOOGLE_CLIENT_SECRET = "test-client-secret";

  const redirectUri = "http://127.0.0.1:43123";
  const previous = process.env.TUBEMASTER_WRITE_SCOPES;
  delete process.env.TUBEMASTER_WRITE_SCOPES;
  let authUrl: string;
  try {
    authUrl = buildGoogleLoopbackAuthUrl({
      redirectUri,
      state: "test-state",
      codeChallenge: "test-challenge",
    });
  } finally {
    if (previous === undefined) delete process.env.TUBEMASTER_WRITE_SCOPES;
    else process.env.TUBEMASTER_WRITE_SCOPES = previous;
  }

  const url = new URL(authUrl);

  assert.equal(url.searchParams.get("redirect_uri"), redirectUri);
  assert.equal(url.searchParams.get("state"), "test-state");
  assert.equal(url.searchParams.get("code_challenge"), "test-challenge");
  assert.equal(url.searchParams.get("code_challenge_method"), "S256");
  const requested = (url.searchParams.get("scope") ?? "").split(" ");
  assert.equal(requested.includes(YOUTUBE_FORCE_SSL_SCOPE), false);
  assert.equal(requested.includes("https://www.googleapis.com/auth/youtube"), false);
  assert.equal(requested.includes("https://www.googleapis.com/auth/youtube.readonly"), true);
});

test("buildGoogleLoopbackAuthUrl resolves scopes at call time (opt-in adds write scopes)", () => {
  process.env.GOOGLE_CLIENT_ID = "test-client-id";
  process.env.GOOGLE_CLIENT_SECRET = "test-client-secret";
  const previous = process.env.TUBEMASTER_WRITE_SCOPES;
  process.env.TUBEMASTER_WRITE_SCOPES = "1";
  try {
    const url = new URL(buildGoogleLoopbackAuthUrl({ redirectUri: "http://127.0.0.1:43123", state: "s", codeChallenge: "c" }));
    assert.equal((url.searchParams.get("scope") ?? "").split(" ").includes(YOUTUBE_FORCE_SSL_SCOPE), true);
  } finally {
    if (previous === undefined) delete process.env.TUBEMASTER_WRITE_SCOPES;
    else process.env.TUBEMASTER_WRITE_SCOPES = previous;
  }
});

test("unrecognized TUBEMASTER_WRITE_SCOPES warns once and stays read-only; 1, 0, empty and unset do not warn", () => {
  resetWriteScopesWarningForTests();
  const warnings: string[] = [];
  const warn = (message: string) => warnings.push(message);
  for (const v of [undefined, "", "0", "1"]) resolveYoutubeScopes({ TUBEMASTER_WRITE_SCOPES: v }, warn);
  assert.equal(warnings.length, 0);
  assert.deepEqual([...resolveYoutubeScopes({ TUBEMASTER_WRITE_SCOPES: "true" }, warn)].sort(), [...READ_ONLY].sort());
  resolveYoutubeScopes({ TUBEMASTER_WRITE_SCOPES: "yes" }, warn);
  assert.equal(warnings.length, 1);
  assert.match(warnings[0], /TUBEMASTER_WRITE_SCOPES/);
  assert.match(warnings[0], /true/);
});

function withWriteScopes<T>(value: string | undefined, fn: () => Promise<T> | T): Promise<T> {
  const previous = process.env.TUBEMASTER_WRITE_SCOPES;
  if (value === undefined) delete process.env.TUBEMASTER_WRITE_SCOPES;
  else process.env.TUBEMASTER_WRITE_SCOPES = value;
  return Promise.resolve().then(fn).finally(() => {
    if (previous === undefined) delete process.env.TUBEMASTER_WRITE_SCOPES;
    else process.env.TUBEMASTER_WRITE_SCOPES = previous;
  });
}

const WRITE_SCOPES = ["https://www.googleapis.com/auth/youtube", YOUTUBE_FORCE_SSL_SCOPE];

test("exported YOUTUBE_SCOPES constants are the read-only defaults whatever the environment", async () => {
  for (const value of [undefined, "1"]) {
    await withWriteScopes(value, () => {
      assert.deepEqual([...YOUTUBE_SCOPES].sort(), [...READ_ONLY].sort());
      assert.equal(YOUTUBE_SCOPES_STRING, YOUTUBE_SCOPES.join(" "));
    });
  }
});

function nextAuthScopes(options: ReturnType<typeof createAuthOptions>) {
  const provider = options.providers[0] as unknown as { options?: { authorization?: { params?: { scope?: string } } } };
  return (provider.options?.authorization?.params?.scope ?? "").split(" ");
}

test("NextAuth options resolve scopes when built: read-only by default, write only with opt-in", () => {
  process.env.GOOGLE_CLIENT_ID = "id";
  process.env.GOOGLE_CLIENT_SECRET = "secret";
  const readOnly = nextAuthScopes(createAuthOptions({}));
  assert.deepEqual([...readOnly].sort(), [...READ_ONLY].sort());
  const optIn = nextAuthScopes(createAuthOptions({ TUBEMASTER_WRITE_SCOPES: "1" }));
  for (const w of WRITE_SCOPES) assert.equal(optIn.includes(w), true);
});

test("NextAuth options warn on an unrecognized TUBEMASTER_WRITE_SCOPES value and stay read-only", () => {
  process.env.GOOGLE_CLIENT_ID = "id";
  process.env.GOOGLE_CLIENT_SECRET = "secret";
  resetWriteScopesWarningForTests();
  const original = console.warn;
  const warnings: string[] = [];
  console.warn = (message: string) => { warnings.push(message); };
  try {
    const scopes = nextAuthScopes(createAuthOptions({ TUBEMASTER_WRITE_SCOPES: "true" }));
    assert.deepEqual([...scopes].sort(), [...READ_ONLY].sort());
  } finally {
    console.warn = original;
  }
  assert.equal(warnings.length, 1);
  assert.match(warnings[0], /TUBEMASTER_WRITE_SCOPES/);
});

async function deviceScopes(): Promise<string[]> {
  process.env.GOOGLE_CLIENT_ID = "id";
  const originalFetch = globalThis.fetch;
  let body = "";
  globalThis.fetch = (async (_url: unknown, init?: { body?: unknown }) => {
    body = String(init?.body ?? "");
    return new Response(JSON.stringify({
      device_code: "d", user_code: "u", verification_url: "https://example.test", expires_in: 60, interval: 5,
    }), { status: 200 });
  }) as typeof fetch;
  try {
    await startGoogleDeviceAuthorization();
  } finally {
    globalThis.fetch = originalFetch;
  }
  return (new URLSearchParams(body).get("scope") ?? "").split(" ");
}

test("device flow requests read-only scopes by default and write scopes only with opt-in, resolved per call", async () => {
  const readOnly = await withWriteScopes(undefined, deviceScopes);
  assert.deepEqual([...readOnly].sort(), [...READ_ONLY].sort());
  const optIn = await withWriteScopes("1", deviceScopes);
  for (const w of WRITE_SCOPES) assert.equal(optIn.includes(w), true);
});
