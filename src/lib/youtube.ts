import { google } from "googleapis";
import type { youtube_v3, youtubeAnalytics_v2 } from "googleapis";
import { createGoogleOAuthClient } from "./auth";
import { getUserOAuthTokens, saveUserOAuthTokens } from "./db";
import type { QuotaAccountant } from "./quota/accountant";

/**
 * Methods that only read from the YouTube Data API. Anything else is treated as
 * a write (insert, update, delete, rate, set, ...) and is refused in read-only mode.
 * Deny-by-default: a new write method added by googleapis is blocked automatically.
 */
const READ_ONLY_METHODS = new Set(["list", "get", "getRating", "download"]);

export class YoutubeReadOnlyError extends Error {
  readonly code = "AUTH_SCOPE_INSUFFICIENT";
  constructor(operation: string) {
    super(
      `YouTube write operation "${operation}" refused: TubeMaster is read-only unless TUBEMASTER_WRITE_SCOPES=1 is set (then log in again).`,
    );
    this.name = "YoutubeReadOnlyError";
  }
}

export function isYoutubeWriteEnabled(
  env: Record<string, string | undefined> = process.env,
) {
  return env.TUBEMASTER_WRITE_SCOPES === "1";
}

/** Property names that expose the client internals (and through them the auth client and `google`). */
const HIDDEN_PROPERTIES = new Set(["context", "_options", "google", "auth"]);

/** Analytics reads: `reports.query` is a GET in the YouTube Analytics API. */
const ANALYTICS_READ_ONLY_METHODS = new Set([...READ_ONLY_METHODS, "query"]);

function refusal(operation: string, args: unknown[]): Promise<never> | undefined {
  const error = new YoutubeReadOnlyError(operation);
  const callback = args.find((arg) => typeof arg === "function") as ((e: unknown) => void) | undefined;
  if (callback) {
    // Callback style: report through the callback, never throw synchronously.
    queueMicrotask(() => callback(error));
    return undefined;
  }
  return Promise.reject(error);
}

function guardReadOnly<T extends object>(obj: T, path: string, readMethods: ReadonlySet<string> = READ_ONLY_METHODS): T {
  // The proxy target is an empty shadow object: googleapis defines non-configurable
  // properties on the real client, and proxy invariants forbid replacing those.
  return new Proxy({} as T, {
    get(_shadow, property) {
      if (typeof property === "string" && HIDDEN_PROPERTIES.has(property)) return undefined;
      const value = Reflect.get(obj, property, obj);
      if (typeof property !== "string") return value;
      const operation = path ? `${path}.${property}` : property;
      if (typeof value === "function") {
        // Only API resource methods (resource.method) are guarded; the client itself has none.
        if (!path) return (...args: unknown[]) => value.apply(obj, args);
        return (...args: unknown[]) => {
          if (isYoutubeWriteEnabled()) return value.apply(obj, args);
          if (!readMethods.has(property)) return refusal(operation, args);
          // A read must stay a read: drop a per-call options object (method/url/... overrides).
          const [params, second, ...rest] = args;
          const safe =
            second !== undefined && typeof second !== "function"
              ? [params, ...rest.filter((arg) => typeof arg === "function")]
              : args;
          return value.apply(obj, safe);
        };
      }
      if (
        value !== null &&
        typeof value === "object" &&
        Object.getPrototypeOf(value) !== Object.prototype
      ) {
        return guardReadOnly(value as object, operation, readMethods);
      }
      return value;
    },
  });
}

const WRITE_PROTECTED_HOSTS = [
  /^(?:[a-z0-9-]+\.)?youtube\.googleapis\.com$/i,
  /^(?:[a-z0-9-]+\.)?youtubeanalytics\.googleapis\.com$/i,
  /^(?:[a-z0-9-]+\.)?youtubereporting\.googleapis\.com$/i,
  /^(?:[a-z0-9-]+\.)?youtube\.com$/i,
];
const SAFE_METHODS = new Set(["GET", "HEAD"]);
const GUARDED = Symbol.for("tubemaster.youtubeReadOnlyTransport");

type HttpOptions = { url?: string | URL; baseURL?: string; baseUrl?: string; method?: string; headers?: unknown };

/** True when this request would write to a YouTube host and read-only mode is on. */
function isBlockedHttpRequest(input: unknown): string | undefined {
  if (isYoutubeWriteEnabled()) return undefined;
  const options: HttpOptions = typeof input === "string" || input instanceof URL ? { url: input } : ((input ?? {}) as HttpOptions);
  const method = String(options.method ?? "GET").toUpperCase();
  const headers = options.headers as Record<string, unknown> | Headers | undefined;
  const override =
    headers instanceof Headers
      ? headers.has("x-http-method-override")
      : Object.keys((headers as object) ?? {}).some((k) => k.toLowerCase() === "x-http-method-override");
  if (SAFE_METHODS.has(method) && !override) return undefined;
  let parsed: URL;
  try {
    parsed = new URL(String(options.url ?? ""), options.baseURL ?? options.baseUrl);
  } catch {
    // Fail closed: an unparsable target with a write method is refused.
    return `${method} <unparseable url>`;
  }
  const youtube =
    WRITE_PROTECTED_HOSTS.some((re) => re.test(parsed.hostname)) ||
    (parsed.hostname.toLowerCase() === "www.googleapis.com" && /(^|\/)youtube(\/|$)/.test(parsed.pathname));
  return youtube ? `${method} ${parsed.host}${parsed.pathname}` : undefined;
}

type Transport = { request: (options: unknown, callback?: (...a: unknown[]) => void) => unknown };

function wrapRequest<F extends (...args: never[]) => unknown>(original: F): F {
  return function guarded(this: unknown, options: unknown, ...rest: unknown[]) {
    const blocked = isBlockedHttpRequest(options);
    if (blocked) {
      const error = new YoutubeReadOnlyError(blocked);
      const callback = rest.find((arg) => typeof arg === "function") as ((e: unknown) => void) | undefined;
      if (callback) {
        queueMicrotask(() => callback(error));
        return undefined;
      }
      return Promise.reject(error);
    }
    return (original as unknown as (...a: unknown[]) => unknown).call(this, options, ...rest);
  } as unknown as F;
}

/**
 * HTTP-layer guard: wraps the auth client's request/requestAsync and its gaxios
 * transporter so that, in read-only mode, no non-GET request to a YouTube host
 * (data, analytics, reporting, upload) can leave the process whatever code built it.
 * OAuth token endpoints (oauth2.googleapis.com) are not YouTube hosts and keep working.
 * Idempotent; evaluated per request so TUBEMASTER_WRITE_SCOPES=1 still opts in.
 */
export function guardYoutubeAuth<T>(auth: T): T {
  if (!auth || typeof auth !== "object") return auth;
  const target = auth as unknown as Record<string | symbol, unknown>;
  if (target[GUARDED]) return auth;
  for (const name of ["request", "requestAsync"]) {
    if (typeof target[name] === "function") {
      target[name] = wrapRequest((target[name] as (...a: unknown[]) => unknown).bind(auth));
    }
  }
  const transporter = target.transporter as Transport | undefined;
  if (transporter && typeof transporter.request === "function" && !(transporter as unknown as Record<symbol, unknown>)[GUARDED]) {
    transporter.request = wrapRequest(transporter.request.bind(transporter));
    (transporter as unknown as Record<symbol, unknown>)[GUARDED] = true;
  }
  target[GUARDED] = true;
  return auth;
}

/**
 * Central YouTube client factory: every caller (stored-token routes, CLI/MCP
 * adapters, upload, scheduling, recovery, playlists, metadata) builds its
 * client here, so the read-only guard is enforced once. Two layers: the auth
 * client's HTTP layer refuses non-GET YouTube requests, and the client's
 * methods refuse writes before a request is built (all depths, no `context`).
 */
export function createYoutubeClient(
  auth: youtube_v3.Options["auth"]
): youtube_v3.Youtube {
  return guardReadOnly(google.youtube({ version: "v3", auth: guardYoutubeAuth(auth) }), "");
}

/** Guarded YouTube Analytics client (the API has groups/groupItems writes). */
export function createYoutubeAnalyticsClient(
  auth: youtubeAnalytics_v2.Options["auth"]
): youtubeAnalytics_v2.Youtubeanalytics {
  return guardReadOnly(
    google.youtubeAnalytics({ version: "v2", auth: guardYoutubeAuth(auth) }),
    "",
    ANALYTICS_READ_ONLY_METHODS,
  );
}

export async function getAuthenticatedYoutube(
  userId: string,
  deps: {
    getUserTokens?: typeof getUserOAuthTokens;
    saveUserTokens?: typeof saveUserOAuthTokens;
  } = {}
) {
  const user = await (deps.getUserTokens ?? getUserOAuthTokens)(userId);

  if (!user?.accessToken) throw new Error("User not authenticated");

  const oauth2 = createGoogleOAuthClient();
  oauth2.setCredentials({
    access_token: user.accessToken,
    refresh_token: user.refreshToken,
  });

  oauth2.on("tokens", async (tokens) => {
    await (deps.saveUserTokens ?? saveUserOAuthTokens)(userId, {
      accessToken: tokens.access_token ?? user.accessToken,
      refreshToken: tokens.refresh_token ?? user.refreshToken,
      tokenExpiry: tokens.expiry_date
        ? Math.floor(tokens.expiry_date / 1000)
        : user.tokenExpiry,
    });
  });

  return createYoutubeClient(oauth2);
}

export async function getAuthenticatedYoutubeFromTokens(credentials: {
  accessToken: string;
  refreshToken?: string;
}) {
  const oauth2 = createGoogleOAuthClient();
  oauth2.setCredentials({
    access_token: credentials.accessToken,
    refresh_token: credentials.refreshToken,
  });
  return createYoutubeClient(oauth2);
}

export type QuotaRequestContext = {
  operationId?: string;
  quotaAccountant?: QuotaAccountant;
  channelId?: string;
};

function accountQuota(context: QuotaRequestContext | undefined, operation: "channels.list" | "videos.list" | "playlists.list" | "playlistItems.list") {
  try {
    if (context?.operationId) context.quotaAccountant?.record({
      operationId: context.operationId,
      operation,
      ...(context.channelId ? { channelId: context.channelId } : {}),
    });
  } catch {
    // Accounting is observational and cannot affect YouTube requests.
  }
}

export async function getMyChannelId(youtube: youtube_v3.Youtube, context?: QuotaRequestContext) {
  accountQuota(context, "channels.list");
  const res = await youtube.channels.list({
    part: ["id"],
    mine: true,
  });
  return res.data.items?.[0]?.id;
}

export async function listVideosByChannel(args: {
  youtube: youtube_v3.Youtube;
  channelId: string;
  maxResults?: number;
  operationId?: string;
  quotaAccountant?: QuotaAccountant;
}) {
  accountQuota(args, "channels.list");
  const uploadsPlaylistRes = await args.youtube.channels.list({
    part: ["contentDetails"],
    id: [args.channelId],
  });

  const uploadsPlaylistId =
    uploadsPlaylistRes.data.items?.[0]?.contentDetails?.relatedPlaylists?.uploads;

  if (!uploadsPlaylistId) {
    return [] as {
      videoId: string;
      title: string;
      description: string;
      publishedAt: string;
    }[];
  }

  const seen = new Set<string>();
  const videos: {
    videoId: string;
    title: string;
    description: string;
    publishedAt: string;
  }[] = [];
  let pageToken: string | undefined;

  do {
    accountQuota(args, "playlistItems.list");
    const res = await args.youtube.playlistItems.list({
      part: ["snippet"],
      playlistId: uploadsPlaylistId,
      maxResults: 50,
      pageToken,
    });

    for (const item of res.data.items ?? []) {
      const videoId = item.snippet?.resourceId?.videoId;
      if (!videoId || seen.has(videoId)) continue;

      seen.add(videoId);
      videos.push({
        videoId,
        title: item.snippet?.title ?? "",
        description: item.snippet?.description ?? "",
        publishedAt: item.snippet?.publishedAt ?? "",
      });

      if (args.maxResults && videos.length >= args.maxResults) {
        return videos;
      }
    }

    pageToken = res.data.nextPageToken ?? undefined;
  } while (pageToken);

  return videos;
}

export async function getVideoById(
  youtube: youtube_v3.Youtube,
  videoId: string,
  context?: QuotaRequestContext,
) {
  accountQuota(context, "videos.list");
  const res = await youtube.videos.list({
    part: ["snippet"],
    id: [videoId],
  });

  const video = res.data.items?.[0];
  if (!video?.id || !video.snippet) return null;

  return {
    videoId: video.id,
    title: video.snippet.title ?? "",
    description: video.snippet.description ?? "",
    publishedAt: video.snippet.publishedAt ?? "",
  };
}

export async function getVideoSnippet(
  youtube: youtube_v3.Youtube,
  videoId: string,
  context?: QuotaRequestContext,
) {
  accountQuota(context, "videos.list");
  const res = await youtube.videos.list({
    part: ["snippet"],
    id: [videoId],
  });

  const snippet = res.data.items?.[0]?.snippet;
  if (!snippet) return null;

  return snippet;
}

type LocaleMetadata = {
  title: string;
  description: string;
};

function toLocaleMetadataMap(
  localizations: youtube_v3.Schema$VideoLocalization[] | Record<string, youtube_v3.Schema$VideoLocalization> | null | undefined
) {
  const input = localizations ?? {};
  const entries = Array.isArray(input) ? [] : Object.entries(input);

  const normalized: Record<string, LocaleMetadata> = {};
  for (const [locale, value] of entries) {
    normalized[locale] = {
      title: value?.title ?? "",
      description: value?.description ?? "",
    };
  }

  return normalized;
}

function removeReadOnlySnippetFields(snippet: youtube_v3.Schema$VideoSnippet) {
  const sanitized = { ...snippet } as youtube_v3.Schema$VideoSnippet & {
    localized?: youtube_v3.Schema$VideoLocalization;
  };
  delete sanitized.localized;
  return sanitized;
}

export async function getVideoMetadataContext(
  youtube: youtube_v3.Youtube,
  videoId: string,
  context?: QuotaRequestContext,
) {
  accountQuota(context, "videos.list");
  const res = await youtube.videos.list({
    part: ["snippet", "localizations"],
    id: [videoId],
  });

  const item = res.data.items?.[0];
  const snippet = item?.snippet;
  if (!snippet) return null;

  return {
    snippet,
    localizations: toLocaleMetadataMap(item.localizations),
  };
}

export async function updateVideoMetadataSafe(args: {
  youtube: youtube_v3.Youtube;
  videoId: string;
  targetLanguage: string;
  title: string;
  description: string;
}) {
  const currentContext = await getVideoMetadataContext(args.youtube, args.videoId);
  if (!currentContext) {
    throw new Error(`Metadata context not found for video ${args.videoId}`);
  }

  const currentSnippet = currentContext.snippet;
  const currentLocalizations = currentContext.localizations;

  const mergedSnippet = removeReadOnlySnippetFields({
    ...currentSnippet,
    title: args.title,
    description: args.description,
    defaultLanguage: args.targetLanguage,
  });

  const mergedLocalizations = {
    ...currentLocalizations,
    [args.targetLanguage]: {
      ...currentLocalizations[args.targetLanguage],
      title: args.title,
      description: args.description,
    },
  };

  await args.youtube.videos.update({
    part: ["snippet", "localizations"],
    requestBody: {
      id: args.videoId,
      snippet: mergedSnippet,
      localizations: mergedLocalizations,
    },
  });

  return {
    before: currentSnippet,
    proposed: mergedSnippet,
    localizationsBefore: currentLocalizations,
    localizationsProposed: mergedLocalizations,
  };
}

export async function applyVideoMetadataUpdate(args: {
  youtube: youtube_v3.Youtube;
  update: {
    videoId: string;
    snippet: Record<string, unknown>;
    localizations: Record<string, LocaleMetadata>;
  };
}) {
  await args.youtube.videos.update({
    part: ["snippet", "localizations"],
    requestBody: {
      id: args.update.videoId,
      snippet: args.update.snippet as youtube_v3.Schema$VideoSnippet,
      localizations: args.update.localizations,
    },
  });
}

type PlaylistPrivacyStatus = "private" | "public" | "unlisted";

type PlaylistMetadata = {
  id: string;
  title: string;
  description: string;
  privacyStatus: PlaylistPrivacyStatus;
};

type PlaylistMetadataWithChannel = PlaylistMetadata & {
  channelId: string;
};

function normalizePlaylistPrivacyStatus(value: string | null | undefined): PlaylistPrivacyStatus {
  if (value === "public" || value === "unlisted") {
    return value;
  }

  return "private";
}

function mapPlaylistMetadata(
  playlist: youtube_v3.Schema$Playlist,
  fallback?: {
    title?: string;
    description?: string;
    privacyStatus?: PlaylistPrivacyStatus;
  }
): PlaylistMetadata | null {
  if (!playlist.id) return null;

  return {
    id: playlist.id,
    title: playlist.snippet?.title ?? fallback?.title ?? "Untitled",
    description: playlist.snippet?.description ?? fallback?.description ?? "",
    privacyStatus: normalizePlaylistPrivacyStatus(
      playlist.status?.privacyStatus ?? fallback?.privacyStatus
    ),
  };
}

export async function listPlaylistsForAuthenticated(youtube: youtube_v3.Youtube, context?: QuotaRequestContext) {
  const channelId = await getMyChannelId(youtube, context);
  if (!channelId) return [] as PlaylistMetadata[];

  const playlists: PlaylistMetadata[] = [];
  let pageToken: string | undefined;

  do {
    accountQuota({ ...context, channelId }, "playlists.list");
    const res = await youtube.playlists.list({
      part: ["snippet", "status"],
      channelId,
      maxResults: 50,
      pageToken,
    });

    for (const item of res.data.items ?? []) {
      const mapped = mapPlaylistMetadata(item);
      if (!mapped) continue;
      playlists.push(mapped);
    }

    pageToken = res.data.nextPageToken ?? undefined;
  } while (pageToken);

  return playlists;
}

export async function createPlaylistForAuthenticated(
  youtube: youtube_v3.Youtube,
  title: string,
  privacyStatus: PlaylistPrivacyStatus = "private",
  description = ""
) {
  const res = await youtube.playlists.insert({
    part: ["snippet", "status"],
    requestBody: {
      snippet: { title, description },
      status: { privacyStatus },
    },
  });

  if (!res.data.id) {
    throw new Error("YouTube create playlist response did not include playlist id");
  }

  return mapPlaylistMetadata(res.data, { title, description, privacyStatus })!;
}

export async function getPlaylistForUpdate(
  youtube: youtube_v3.Youtube,
  playlistId: string,
  context?: QuotaRequestContext,
): Promise<PlaylistMetadataWithChannel | null> {
  accountQuota(context, "playlists.list");
  const response = await youtube.playlists.list({
    part: ["id", "snippet", "status"],
    id: [playlistId],
    maxResults: 1,
  });

  const playlist = response.data.items?.[0];
  const mapped = playlist ? mapPlaylistMetadata(playlist) : null;
  const channelId = playlist?.snippet?.channelId;

  if (!mapped || !channelId) {
    return null;
  }

  return {
    ...mapped,
    channelId,
  };
}

export async function updatePlaylistForAuthenticated(args: {
  youtube: youtube_v3.Youtube;
  playlistId: string;
  title: string;
  description: string;
  privacyStatus: PlaylistPrivacyStatus;
}) {
  const response = await args.youtube.playlists.update({
    part: ["snippet", "status"],
    requestBody: {
      id: args.playlistId,
      snippet: {
        title: args.title,
        description: args.description,
      },
      status: {
        privacyStatus: args.privacyStatus,
      },
    },
  });

  return mapPlaylistMetadata(response.data, {
    title: args.title,
    description: args.description,
    privacyStatus: args.privacyStatus,
  })!;
}

export async function addVideoToPlaylistForAuthenticated(
  youtube: youtube_v3.Youtube,
  videoId: string,
  playlistId: string
) {
  await youtube.playlistItems.insert({
    part: ["snippet"],
    requestBody: {
      snippet: {
        playlistId,
        resourceId: {
          kind: "youtube#video",
          videoId,
        },
      },
    },
  });
}

export async function listPlaylistItemIdsByVideo(
  youtube: youtube_v3.Youtube,
  playlistId: string,
  context?: QuotaRequestContext,
) {
  const idsByVideo = new Map<string, string[]>();
  let pageToken: string | undefined;

  do {
    accountQuota(context, "playlistItems.list");
    const res = await youtube.playlistItems.list({
      part: ["snippet"],
      playlistId,
      maxResults: 50,
      pageToken,
    });

    for (const item of res.data.items ?? []) {
      const videoId = item.snippet?.resourceId?.videoId;
      if (!videoId || !item.id) continue;

      const current = idsByVideo.get(videoId) ?? [];
      current.push(item.id);
      idsByVideo.set(videoId, current);
    }

    pageToken = res.data.nextPageToken ?? undefined;
  } while (pageToken);

  return idsByVideo;
}

export async function deletePlaylistItemById(
  youtube: youtube_v3.Youtube,
  playlistItemId: string
) {
  await youtube.playlistItems.delete({ id: playlistItemId });
}

export async function getUserPlaylists(userId: string) {
  const youtube = await getAuthenticatedYoutube(userId);
  return listPlaylistsForAuthenticated(youtube);
}

export async function getRecentVideos(userId: string) {
  const youtube = await getAuthenticatedYoutube(userId);
  const channelId = await getMyChannelId(youtube);
  if (!channelId) return [];

  return listVideosByChannel({ youtube, channelId });
}

export async function createPlaylist(
  userId: string,
  title: string,
  privacyStatus: "private" | "public" | "unlisted" = "private"
) {
  const youtube = await getAuthenticatedYoutube(userId);
  return createPlaylistForAuthenticated(youtube, title, privacyStatus);
}

export async function addVideoToPlaylist(
  userId: string,
  videoId: string,
  playlistId: string
) {
  const youtube = await getAuthenticatedYoutube(userId);
  await addVideoToPlaylistForAuthenticated(youtube, videoId, playlistId);
}

export async function removeVideosFromPlaylist(
  userId: string,
  videoIds: string[],
  playlistId: string
) {
  const youtube = await getAuthenticatedYoutube(userId);
  const idsByVideo = await listPlaylistItemIdsByVideo(youtube, playlistId);
  const toDelete: string[] = [];

  for (const videoId of videoIds) {
    const ids = idsByVideo.get(videoId);
    const candidate = ids?.shift();
    if (candidate) {
      toDelete.push(candidate);
    }
  }

  let removed = 0;
  for (const id of toDelete) {
    try {
      await deletePlaylistItemById(youtube, id);
      removed++;
    } catch {
      // Skip failures
    }
  }

  return removed;
}
