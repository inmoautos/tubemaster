import assert from "node:assert/strict";
import test from "node:test";
import * as authModule from "@/lib/auth";
import { DomainError } from "../contracts";
import { createGoogleCredentialResolver } from "./google-auth";

type OAuthClientStub = {
  setCredentials: (value: unknown) => void;
  getTokenInfo: (token: string) => Promise<{ scopes?: string[] }>;
  refreshAccessToken: () => Promise<{
    credentials: {
      access_token?: string;
      refresh_token?: string;
      expiry_date?: number;
    };
  }>;
};

function makeOAuthClientStub(overrides?: Partial<OAuthClientStub>): OAuthClientStub {
  return {
    setCredentials: () => undefined,
    getTokenInfo: async () => ({ scopes: [authModule.YOUTUBE_READ_SCOPE] }),
    refreshAccessToken: async () => ({ credentials: {} }),
    ...overrides,
  };
}

test("resolveGoogleCredentials returns usable auth context for non-web adapters", async () => {
  const resolveGoogleCredentials = createGoogleCredentialResolver({
    createOAuthClient:
      () => makeOAuthClientStub() as unknown as ReturnType<typeof authModule.createGoogleOAuthClient>,
    getUserTokens: async () => null,
    saveUserTokens: async () => undefined,
  });

  const result = await resolveGoogleCredentials({
    credentialRef: {
      accessToken: "access-token",
      refreshToken: "refresh-token",
      tokenExpiry: Math.floor(Date.now() / 1000) + 3600,
      scope: authModule.YOUTUBE_READ_SCOPE,
    },
    requiredScopes: [authModule.YOUTUBE_READ_SCOPE],
  });

  assert.equal(result.accessToken, "access-token");
  assert.equal(result.scopeSet.has(authModule.YOUTUBE_READ_SCOPE), true);
});

test("resolveGoogleCredentials rejects credentials with insufficient scopes", async () => {
  const resolveGoogleCredentials = createGoogleCredentialResolver({
    createOAuthClient: () =>
      makeOAuthClientStub({
        getTokenInfo: async () => ({ scopes: [authModule.YOUTUBE_READ_SCOPE] }),
      }) as unknown as ReturnType<typeof authModule.createGoogleOAuthClient>,
    getUserTokens: async () => null,
    saveUserTokens: async () => undefined,
  });

  await assert.rejects(
    () =>
      resolveGoogleCredentials({
        credentialRef: {
          accessToken: "access-token",
          tokenExpiry: Math.floor(Date.now() / 1000) + 3600,
          scope: authModule.YOUTUBE_READ_SCOPE,
        },
        requiredScopes: [authModule.YOUTUBE_WRITE_SCOPE],
      }),
    (error: unknown) => {
      if (!(error instanceof DomainError)) return false;
      if (error.code !== "AUTH_SCOPE_INSUFFICIENT") return false;

      const details = error.details as { missingScopes?: string[] };
      return details.missingScopes?.includes(authModule.YOUTUBE_WRITE_SCOPE) === true;
    }
  );
});

test("resolveGoogleCredentials fails consistently when token is expired and cannot refresh", async () => {
  const resolveGoogleCredentials = createGoogleCredentialResolver({
    createOAuthClient:
      () => makeOAuthClientStub() as unknown as ReturnType<typeof authModule.createGoogleOAuthClient>,
    getUserTokens: async () => ({
      userId: "user-1",
      accessToken: "expired-token",
      refreshToken: null,
      tokenExpiry: Math.floor(Date.now() / 1000) - 30,
      scope: authModule.YOUTUBE_READ_SCOPE,
    }),
    saveUserTokens: async () => undefined,
  });

  await assert.rejects(
    () =>
      resolveGoogleCredentials({
        credentialRef: { userId: "user-1" },
        requiredScopes: [authModule.YOUTUBE_READ_SCOPE],
      }),
    (error: unknown) =>
      error instanceof DomainError &&
      error.code === "AUTH_REFRESH_TOKEN_MISSING"
  );
});

test("resolveGoogleCredentials fails with AUTH_USER_NOT_FOUND for missing persisted user", async () => {
  const resolveGoogleCredentials = createGoogleCredentialResolver({
    createOAuthClient:
      () => makeOAuthClientStub() as unknown as ReturnType<typeof authModule.createGoogleOAuthClient>,
    getUserTokens: async () => null,
    saveUserTokens: async () => undefined,
  });

  await assert.rejects(
    () =>
      resolveGoogleCredentials({
        credentialRef: { userId: "missing-user" },
        requiredScopes: [authModule.YOUTUBE_READ_SCOPE],
      }),
    (error: unknown) =>
      error instanceof DomainError &&
      error.code === "AUTH_USER_NOT_FOUND" &&
      error.message === "User not found for credential resolution"
  );
});

test("resolveGoogleCredentials refreshes and persists fetched scopes before scope assertion", async () => {
  const savedPatches: Array<Record<string, unknown>> = [];
  let tokenInfoCalls = 0;

  const resolveGoogleCredentials = createGoogleCredentialResolver({
    createOAuthClient: () =>
      makeOAuthClientStub({
        getTokenInfo: async (token: string) => {
          tokenInfoCalls += 1;

          if (token === "expired-token") {
            throw new Error("legacy scope missing");
          }

          return { scopes: [authModule.YOUTUBE_READ_SCOPE, authModule.YOUTUBE_WRITE_SCOPE] };
        },
        refreshAccessToken: async () => ({
          credentials: {
            access_token: "fresh-token",
            refresh_token: "fresh-refresh",
            expiry_date: (Math.floor(Date.now() / 1000) + 3600) * 1000,
          },
        }),
      }) as unknown as ReturnType<typeof authModule.createGoogleOAuthClient>,
    getUserTokens: async () => ({
      userId: "user-1",
      accessToken: "expired-token",
      refreshToken: "refresh-token",
      tokenExpiry: Math.floor(Date.now() / 1000) - 30,
      scope: null,
    }),
    saveUserTokens: async (_userId, patch) => {
      savedPatches.push(patch as Record<string, unknown>);
    },
    env: { TUBEMASTER_WRITE_SCOPES: "1" },
  });

  const result = await resolveGoogleCredentials({
    credentialRef: { userId: "user-1" },
    requiredScopes: [authModule.YOUTUBE_WRITE_SCOPE],
  });

  assert.equal(result.accessToken, "fresh-token");
  assert.equal(result.scopeSet.has(authModule.YOUTUBE_WRITE_SCOPE), true);
  assert.equal(tokenInfoCalls, 2);
  assert.equal(savedPatches.length, 1);
  assert.equal(savedPatches[0]?.scope, `${authModule.YOUTUBE_READ_SCOPE} ${authModule.YOUTUBE_WRITE_SCOPE}`);
});

function writeGrantResolver(warn: (message: string) => void, env: Record<string, string | undefined>) {
  return createGoogleCredentialResolver({
    createOAuthClient: () => makeOAuthClientStub({
      getTokenInfo: async () => ({ scopes: [authModule.YOUTUBE_READ_SCOPE, authModule.YOUTUBE_FORCE_SSL_SCOPE] }),
    }) as unknown as ReturnType<typeof authModule.createGoogleOAuthClient>,
    getUserTokens: async () => null,
    saveUserTokens: async () => undefined,
    warn,
    env,
  });
}

const writeRef = {
  accessToken: "a", refreshToken: "r", tokenExpiry: Math.floor(Date.now() / 1000) + 3600,
  scope: `${authModule.YOUTUBE_READ_SCOPE} ${authModule.YOUTUBE_FORCE_SSL_SCOPE}`,
};

test("stored credentials with write scopes warn once when TUBEMASTER_WRITE_SCOPES is not 1", async () => {
  const warnings: string[] = [];
  const resolve = writeGrantResolver((m) => warnings.push(m), {});
  await resolve({ credentialRef: writeRef, requiredScopes: [authModule.YOUTUBE_READ_SCOPE] });
  await resolve({ credentialRef: writeRef, requiredScopes: [authModule.YOUTUBE_READ_SCOPE] });
  assert.equal(warnings.length, 1);
  assert.match(warnings[0], /write/i);
  assert.match(warnings[0], /revoke/i);
});

test("no write-scope warning when opted in or when the grant is read-only", async () => {
  const warnings: string[] = [];
  const optedIn = writeGrantResolver((m) => warnings.push(m), { TUBEMASTER_WRITE_SCOPES: "1" });
  await optedIn({ credentialRef: writeRef, requiredScopes: [authModule.YOUTUBE_READ_SCOPE] });
  const readOnly = createGoogleCredentialResolver({
    createOAuthClient: () => makeOAuthClientStub() as unknown as ReturnType<typeof authModule.createGoogleOAuthClient>,
    getUserTokens: async () => null,
    saveUserTokens: async () => undefined,
    warn: (m) => warnings.push(m),
    env: {},
  });
  await readOnly({ credentialRef: { ...writeRef, scope: authModule.YOUTUBE_READ_SCOPE }, requiredScopes: [authModule.YOUTUBE_READ_SCOPE] });
  assert.equal(warnings.length, 0);
});

const WRITE_SCOPE_URL = "https://www.googleapis.com/auth/youtube";
const FORCE_SSL_URL = "https://www.googleapis.com/auth/youtube.force-ssl";

function resolverWithWriteGrant(env: Record<string, string | undefined>) {
  return createGoogleCredentialResolver({
    createOAuthClient: () => makeOAuthClientStub({
      getTokenInfo: async () => ({ scopes: [authModule.YOUTUBE_READ_SCOPE, WRITE_SCOPE_URL, FORCE_SSL_URL] }),
    }) as unknown as ReturnType<typeof authModule.createGoogleOAuthClient>,
    getUserTokens: async () => null,
    saveUserTokens: async () => undefined,
    warn: () => undefined,
    env,
  });
}
const oldTokenRef = { accessToken: "t", tokenExpiry: Math.floor(Date.now() / 1000) + 3600, scope: `${authModule.YOUTUBE_READ_SCOPE} ${WRITE_SCOPE_URL}` };

test("stored write scopes are treated as absent unless TUBEMASTER_WRITE_SCOPES=1", async () => {
  for (const value of [undefined, "", "0", "true"]) {
    await assert.rejects(
      () => resolverWithWriteGrant({ TUBEMASTER_WRITE_SCOPES: value })({ credentialRef: oldTokenRef, requiredScopes: [WRITE_SCOPE_URL] }),
      (error: unknown) => error instanceof DomainError && error.code === "AUTH_SCOPE_INSUFFICIENT" && /TUBEMASTER_WRITE_SCOPES=1/.test(error.message),
      String(value),
    );
  }
  const readOnly = await resolverWithWriteGrant({})({ credentialRef: oldTokenRef, requiredScopes: [authModule.YOUTUBE_READ_SCOPE] });
  assert.equal(readOnly.scopeSet.has(WRITE_SCOPE_URL), false);
  assert.equal(readOnly.scopeSet.has(FORCE_SSL_URL), false);
  assert.equal(readOnly.scopeSet.has(authModule.YOUTUBE_READ_SCOPE), true);
});

test("stored write scopes are honored with TUBEMASTER_WRITE_SCOPES=1", async () => {
  const result = await resolverWithWriteGrant({ TUBEMASTER_WRITE_SCOPES: "1" })({ credentialRef: oldTokenRef, requiredScopes: [WRITE_SCOPE_URL] });
  assert.equal(result.scopeSet.has(WRITE_SCOPE_URL), true);
});
