import assert from "node:assert/strict";
import test from "node:test";
import { createGoogleOAuthClient } from "./auth";
import { createYoutubeAnalyticsClient, createYoutubeClient } from "./youtube";
import { createYoutubeAnalyticsApi } from "./youtube-analytics-summary/adapters/youtube-analytics-api";
import { createBestPublishTimesApi } from "./youtube-best-publish-times/adapters/youtube-api";

// Deliberately loose view of the client internals the bypass attempts poke at.
type DeepAny = { [key: string]: DeepAny } & ((...args: unknown[]) => DeepAny);
type Recorded = { method: string; url: string };
const YOUTUBE_HOST = /(^|\.)(youtube|youtubeanalytics|youtubereporting)\.googleapis\.com$|^www\.googleapis\.com$/;
const READ_ONLY_ERROR = /read-only[\s\S]*TUBEMASTER_WRITE_SCOPES=1/i;

function withEnv<T>(value: string | undefined, fn: () => Promise<T>): Promise<T> {
  const previous = process.env.TUBEMASTER_WRITE_SCOPES;
  if (value === undefined) delete process.env.TUBEMASTER_WRITE_SCOPES;
  else process.env.TUBEMASTER_WRITE_SCOPES = value;
  return fn().finally(() => {
    if (previous === undefined) delete process.env.TUBEMASTER_WRITE_SCOPES;
    else process.env.TUBEMASTER_WRITE_SCOPES = previous;
  });
}

/** OAuth client whose lowest transport (gaxios) records requests instead of sending them. */
function fakeTransportOAuth() {
  const oauth = createGoogleOAuthClient();
  oauth.setCredentials({ access_token: "a", refresh_token: "r", expiry_date: Date.now() + 3_600_000 });
  const sent: Recorded[] = [];
  const transporter = oauth.transporter as unknown as { request: (opts: Record<string, unknown>) => Promise<unknown> };
  transporter.request = async (opts) => {
    const url = String(opts.url ?? "");
    sent.push({ method: String(opts.method ?? "GET").toUpperCase(), url });
    return { data: { items: [], rows: [], columnHeaders: [] }, status: 200, headers: {}, config: opts };
  };
  const youtubeWrites = () =>
    sent.filter((r) => r.method !== "GET" && YOUTUBE_HOST.test(new URL(r.url).hostname));
  return { oauth, sent, youtubeWrites };
}

const attempt = (fn: () => unknown) => Promise.resolve().then(fn).then(() => undefined, (e: unknown) => e);

test("JD-B-001: a 2nd options argument cannot turn an allowlisted read into a write", async () => {
  await withEnv(undefined, async () => {
    const { oauth, youtubeWrites } = fakeTransportOAuth();
    const yt = createYoutubeClient(oauth);
    const list = yt.videos.list as unknown as (p: object, o: object) => Promise<unknown>;
    await attempt(() => list.call(yt.videos, { part: ["id"], id: ["v"] }, { method: "POST", url: "https://youtube.googleapis.com/youtube/v3/videos/rate" }));
    const del = yt.playlistItems.list as unknown as (p: object, o: object) => Promise<unknown>;
    await attempt(() => del.call(yt.playlistItems, { part: ["id"], playlistId: "p" }, { method: "DELETE" }));
    const rating = yt.videos.getRating as unknown as (p: object, o: object) => Promise<unknown>;
    await attempt(() => rating.call(yt.videos, { id: ["v"] }, { method: "PUT", url: "https://youtube.googleapis.com/youtube/v3/videos" }));
    assert.deepEqual(youtubeWrites(), []);
  });
});

test("JD-B-002: .context escape hatches issue no writes", async () => {
  await withEnv(undefined, async () => {
    const { oauth, youtubeWrites } = fakeTransportOAuth();
    const yt = createYoutubeClient(oauth) as unknown as DeepAny;
    await attempt(() => yt.context.google.youtube({ version: "v3", auth: oauth }).videos.delete({ id: "x" }));
    await attempt(() => yt.videos.context.google.youtube({ version: "v3", auth: oauth }).videos.delete({ id: "x" }));
    await attempt(() =>
      yt.context._options.auth.request({ method: "DELETE", url: "https://youtube.googleapis.com/youtube/v3/videos?id=x" }),
    );
    assert.deepEqual(youtubeWrites(), []);
  });
});

test("JD-B-002: raw auth.request / requestAsync on the guarded auth reject non-GET YouTube requests with YoutubeReadOnlyError", async () => {
  await withEnv(undefined, async () => {
    const { oauth, youtubeWrites, sent } = fakeTransportOAuth();
    createYoutubeClient(oauth);
    for (const call of [
      () => oauth.request({ method: "DELETE", url: "https://youtube.googleapis.com/youtube/v3/videos?id=x" }),
      () => (oauth as unknown as { requestAsync: (o: object) => Promise<unknown> }).requestAsync({ method: "POST", url: "https://www.googleapis.com/youtube/v3/videos/rate" }),
      () => oauth.request({ method: "PUT", url: "https://youtubeanalytics.googleapis.com/v2/groups" }),
      () => oauth.request({ method: "POST", url: "https://www.googleapis.com/upload/youtube/v3/videos" }),
    ]) {
      const err = await attempt(call);
      assert.match(String((err as Error)?.message), READ_ONLY_ERROR);
      assert.equal((err as Error).name, "YoutubeReadOnlyError");
    }
    assert.deepEqual(youtubeWrites(), []);
    assert.equal(sent.length, 0);
  });
});

test("JD-B-002: OAuth token endpoints and GET reads keep working through the guarded auth", async () => {
  await withEnv(undefined, async () => {
    const { oauth, sent } = fakeTransportOAuth();
    createYoutubeClient(oauth);
    await oauth.request({ method: "POST", url: "https://oauth2.googleapis.com/token" });
    await oauth.request({ url: "https://youtube.googleapis.com/youtube/v3/videos" });
    assert.deepEqual(sent.map((r) => r.method), ["POST", "GET"]);
  });
});

test("JD-B-003: nested resources/objects are guarded at every depth", async () => {
  await withEnv(undefined, async () => {
    const { oauth, youtubeWrites } = fakeTransportOAuth();
    const yt = createYoutubeClient(oauth) as unknown as DeepAny;
    const probes = [
      () => yt.videos.context.google.youtube({ version: "v3", auth: oauth }).playlists.insert({ part: ["snippet"], requestBody: {} }),
      () => yt.videos.context._options.auth.request({ method: "POST", url: "https://youtube.googleapis.com/youtube/v3/playlists" }),
    ];
    for (const probe of probes) await attempt(probe);
    assert.deepEqual(youtubeWrites(), []);
  });
});

test("JD-B-004: analytics clients refuse writes (groups.insert/delete, groupItems.insert) and still allow reports.query", async () => {
  await withEnv(undefined, async () => {
    const { oauth, youtubeWrites, sent } = fakeTransportOAuth();
    const ya = createYoutubeAnalyticsClient(oauth);
    for (const call of [
      () => ya.groups.insert({ requestBody: {} }),
      () => ya.groups.delete({ id: "g" }),
      () => ya.groupItems.insert({ requestBody: {} }),
    ]) {
      assert.match(String(((await attempt(call)) as Error)?.message), READ_ONLY_ERROR);
    }
    assert.deepEqual(youtubeWrites(), []);
    await ya.reports.query({ ids: "channel==MINE", metrics: "views", startDate: "2026-01-01", endDate: "2026-01-02" });
    assert.equal(sent.length, 1);
    assert.equal(sent[0].method, "GET");
  });
});

test("JD-B-004: production analytics adapters build their clients through the guarded auth", async () => {
  await withEnv(undefined, async () => {
    // Both adapters must route through createYoutubeAnalyticsClient: a source-level contract.
    const { readFileSync } = await import("node:fs");
    for (const file of [
      "src/lib/youtube-analytics-summary/adapters/youtube-analytics-api.ts",
      "src/lib/youtube-best-publish-times/adapters/youtube-api.ts",
    ]) {
      const source = readFileSync(file, "utf8");
      assert.match(source, /createYoutubeAnalyticsClient/, file);
      assert.doesNotMatch(source, /google\.youtubeAnalytics\(/, file);
    }
    assert.equal(typeof createYoutubeAnalyticsApi, "function");
    assert.equal(typeof createBestPublishTimesApi, "function");
  });
});

test("JD-B-005: refused writes return a rejected promise (no synchronous throw); callback form gets the error", async () => {
  await withEnv(undefined, async () => {
    const { oauth, youtubeWrites } = fakeTransportOAuth();
    const yt = createYoutubeClient(oauth);
    let returned: unknown;
    assert.doesNotThrow(() => {
      returned = yt.videos.delete({ id: "x" });
    });
    await assert.rejects(returned as Promise<unknown>, READ_ONLY_ERROR);
    const viaCallback = await new Promise<unknown>((resolve) => {
      assert.doesNotThrow(() => {
        (yt.videos.delete as unknown as (p: object, cb: (e: unknown) => void) => void)({ id: "x" }, (e) => resolve(e));
      });
    });
    assert.match(String((viaCallback as Error)?.message), READ_ONLY_ERROR);
    assert.deepEqual(youtubeWrites(), []);
  });
});

test("reads still work (data API and analytics) in default mode", async () => {
  await withEnv(undefined, async () => {
    const { oauth, sent } = fakeTransportOAuth();
    const yt = createYoutubeClient(oauth);
    await yt.videos.list({ part: ["snippet"], id: ["v"] });
    await yt.playlistItems.list({ part: ["snippet"], playlistId: "p" });
    assert.deepEqual(sent.map((r) => r.method), ["GET", "GET"]);
  });
});

test("opt-in TUBEMASTER_WRITE_SCOPES=1: writes reach the transport (data API and analytics)", async () => {
  await withEnv("1", async () => {
    const { oauth, sent } = fakeTransportOAuth();
    const yt = createYoutubeClient(oauth);
    await yt.videos.update({ part: ["snippet"], requestBody: {} });
    await oauth.request({ method: "DELETE", url: "https://youtube.googleapis.com/youtube/v3/videos?id=x" });
    await createYoutubeAnalyticsClient(oauth).groups.insert({ requestBody: {} });
    assert.deepEqual(sent.map((r) => r.method), ["PUT", "DELETE", "POST"]);
  });
});
