import assert from "node:assert/strict";
import test from "node:test";
import {
  buildGoogleLoopbackAuthUrl,
  YOUTUBE_ANALYTICS_READ_SCOPE,
  YOUTUBE_FORCE_SSL_SCOPE,
  resolveYoutubeScopes,
  resetWriteScopesWarningForTests,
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
