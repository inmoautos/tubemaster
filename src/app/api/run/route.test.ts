import assert from "node:assert/strict";
import test from "node:test";
import { YoutubeReadOnlyError } from "../../../lib/youtube";
import { createRunPostHandler } from "./route";

const handlerWith = (addVideoToPlaylist: () => Promise<unknown>) =>
  createRunPostHandler({
    getSession: async () => ({ user: { id: "user-1" } }),
    getRules: async () => [
      {
        id: "r1", userId: "user-1", name: "rule", enabled: true,
        matchField: "title", matchType: "contains", matchValue: "video",
        playlistId: "p1", playlistTitle: "list",
      } as never,
    ],
    getRecentVideos: async () => [{ videoId: "v1", title: "A video", description: "" }],
    addVideoToPlaylist,
  });

test("run route surfaces a read-only refusal as an error", async () => {
  const error = new YoutubeReadOnlyError("playlistItems.insert");
  const response = await handlerWith(async () => { throw error; })();

  assert.equal(response.status, 403);
  assert.deepEqual(await response.json(), {
    error: error.message, code: "AUTH_SCOPE_INSUFFICIENT", matched: 0, message: error.message,
  });
});

test("run route still skips other insert failures", async () => {
  const response = await handlerWith(async () => { throw new Error("duplicate"); })();

  assert.equal(response.status, 200);
  assert.deepEqual(await response.json(), { matched: 0, results: [] });
});
