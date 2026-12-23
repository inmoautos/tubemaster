import assert from "node:assert/strict";
import test from "node:test";
import {
  buildGoogleLoopbackAuthUrl,
  YOUTUBE_ANALYTICS_READ_SCOPE,
  YOUTUBE_FORCE_SSL_SCOPE,
  YOUTUBE_SCOPES,
  resolveYoutubeScopes,
} from "./auth";

test("YOUTUBE_ANALYTICS_READ_SCOPE equals the analytics readonly scope", () => {
  assert.equal(
    YOUTUBE_ANALYTICS_READ_SCOPE,
    "https://www.googleapis.com/auth/yt-analytics.readonly",
  );
});

test("YOUTUBE_SCOPES includes the analytics readonly scope", () => {
  assert.equal(
    (YOUTUBE_SCOPES as readonly string[]).includes(
      YOUTUBE_ANALYTICS_READ_SCOPE,
    ),
    true,
  );
  assert.equal(YOUTUBE_SCOPES.length, 5);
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
  assert.deepEqual([...YOUTUBE_SCOPES].sort(), [...READ_ONLY].sort());
  for (const w of WRITE) assert.equal((YOUTUBE_SCOPES as readonly string[]).includes(w), false);
  assert.equal((YOUTUBE_SCOPES as readonly string[]).includes(YOUTUBE_FORCE_SSL_SCOPE), false);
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
  const authUrl = buildGoogleLoopbackAuthUrl({
    redirectUri,
    state: "test-state",
    codeChallenge: "test-challenge",
  });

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
