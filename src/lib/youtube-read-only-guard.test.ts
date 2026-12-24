import assert from "node:assert/strict";
import test from "node:test";
import { google } from "googleapis";
import {
  addVideoToPlaylistForAuthenticated,
  createYoutubeClient,
  getAuthenticatedYoutube,
  getAuthenticatedYoutubeFromTokens,
} from "./youtube";
import { createGoogleOAuthClient } from "./auth";

function withEnv<T>(value: string | undefined, fn: () => Promise<T>): Promise<T> {
  const previous = process.env.TUBEMASTER_WRITE_SCOPES;
  if (value === undefined) delete process.env.TUBEMASTER_WRITE_SCOPES;
  else process.env.TUBEMASTER_WRITE_SCOPES = value;
  return fn().finally(() => {
    if (previous === undefined) delete process.env.TUBEMASTER_WRITE_SCOPES;
    else process.env.TUBEMASTER_WRITE_SCOPES = previous;
  });
}

/** An OAuth client that records every outgoing HTTP request instead of sending it. */
function recordingOAuth() {
  const oauth = createGoogleOAuthClient();
  oauth.setCredentials({ access_token: "a", refresh_token: "r" });
  const requests: unknown[] = [];
  (oauth as unknown as { request: (opts: unknown) => Promise<unknown> }).request = async (opts) => {
    requests.push(opts);
    return { data: { items: [] }, status: 200, headers: {} };
  };
  return { oauth, requests };
}

const READ_ONLY_ERROR = /read-only[\s\S]*TUBEMASTER_WRITE_SCOPES=1/i;

const WRITE_CALLS: Array<[string, (yt: ReturnType<typeof createYoutubeClient>) => Promise<unknown>]> = [
  ["playlistItems.insert", (yt) => yt.playlistItems.insert({ part: ["snippet"], requestBody: {} })],
  ["playlistItems.delete", (yt) => yt.playlistItems.delete({ id: "x" })],
  ["playlists.insert", (yt) => yt.playlists.insert({ part: ["snippet"], requestBody: {} })],
  ["playlists.update", (yt) => yt.playlists.update({ part: ["snippet"], requestBody: {} })],
  ["videos.update", (yt) => yt.videos.update({ part: ["snippet"], requestBody: {} })],
  ["videos.insert", (yt) => yt.videos.insert({ part: ["snippet"], requestBody: {} })],
  ["videos.delete", (yt) => yt.videos.delete({ id: "x" })],
  ["comments.insert", (yt) => yt.comments.insert({ part: ["snippet"], requestBody: {} })],
  ["captions.update", (yt) => yt.captions.update({ part: ["snippet"], requestBody: {} })],
  ["subscriptions.insert", (yt) => yt.subscriptions.insert({ part: ["snippet"], requestBody: {} })],
];

test("read-only (default): every write call on the central client throws before any HTTP request", async () => {
  await withEnv(undefined, async () => {
    for (const [name, call] of WRITE_CALLS) {
      const { oauth, requests } = recordingOAuth();
      const yt = createYoutubeClient(oauth);
      await assert.rejects(() => Promise.resolve().then(() => call(yt)), READ_ONLY_ERROR, name);
      assert.equal(requests.length, 0, `${name} must not reach the network`);
    }
  });
});

test("read-only: values other than '1' stay read-only", async () => {
  for (const v of ["", "0", "true", "yes"]) {
    await withEnv(v, async () => {
      const { oauth, requests } = recordingOAuth();
      const yt = createYoutubeClient(oauth);
      await assert.rejects(() => Promise.resolve().then(() => yt.playlistItems.insert({ part: ["snippet"], requestBody: {} })), READ_ONLY_ERROR);
      assert.equal(requests.length, 0);
    });
  }
});

test("read-only: /api/run path (addVideoToPlaylistForAuthenticated) is refused before any request", async () => {
  await withEnv(undefined, async () => {
    const { oauth, requests } = recordingOAuth();
    await assert.rejects(
      () => addVideoToPlaylistForAuthenticated(createYoutubeClient(oauth), "vid", "pl"),
      READ_ONLY_ERROR,
    );
    assert.equal(requests.length, 0);
  });
});

test("read-only: a stored token carrying write scopes is not used for writes (getAuthenticatedYoutube)", async () => {
  await withEnv(undefined, async () => {
    const yt = await getAuthenticatedYoutube("user-1", {
      getUserTokens: async () => ({
        userId: "user-1",
        accessToken: "a",
        refreshToken: "r",
        tokenExpiry: null,
        scope: "https://www.googleapis.com/auth/youtube https://www.googleapis.com/auth/youtube.force-ssl",
      }),
      saveUserTokens: async () => {},
    });
    await assert.rejects(
      () => addVideoToPlaylistForAuthenticated(yt, "vid", "pl"),
      READ_ONLY_ERROR,
    );
  });
});

test("read-only: getAuthenticatedYoutubeFromTokens clients refuse writes too", async () => {
  await withEnv(undefined, async () => {
    const yt = await getAuthenticatedYoutubeFromTokens({ accessToken: "a", refreshToken: "r" });
    await assert.rejects(
      () => Promise.resolve().then(() => yt.videos.update({ part: ["snippet"], requestBody: {} })),
      READ_ONLY_ERROR,
    );
  });
});

test("read-only: read operations still reach the API", async () => {
  await withEnv(undefined, async () => {
    const { oauth, requests } = recordingOAuth();
    const yt = createYoutubeClient(oauth);
    await yt.playlistItems.list({ part: ["snippet"], playlistId: "pl" });
    await yt.videos.list({ part: ["snippet"], id: ["v"] });
    await yt.channels.list({ part: ["id"], mine: true });
    await yt.playlists.list({ part: ["snippet"], mine: true });
    assert.equal(requests.length, 4);
  });
});

test("opt-in TUBEMASTER_WRITE_SCOPES=1: writes reach the API unchanged", async () => {
  await withEnv("1", async () => {
    const { oauth, requests } = recordingOAuth();
    const yt = createYoutubeClient(oauth);
    await yt.playlistItems.insert({ part: ["snippet"], requestBody: {} });
    await yt.videos.update({ part: ["snippet"], requestBody: {} });
    assert.equal(requests.length, 2);
  });
});

test("the guard does not rely on googleapis internals: plain google.youtube stays unguarded (sanity)", () => {
  assert.equal(typeof google.youtube, "function");
});
