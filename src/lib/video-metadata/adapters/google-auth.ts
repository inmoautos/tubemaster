import { createGoogleOAuthClient } from "@/lib/auth";
import {
  getUserOAuthTokens,
  saveUserOAuthTokens,
  type StoredOAuthToken,
} from "@/lib/db";
import {
  DomainError,
  type CredentialRef,
  type ResolvedCredentials,
} from "../contracts";
import {
  authRefreshTokenMissing,
  authScopeInsufficient,
  authUserNotFound,
} from "@/lib/cli-auth/errors";

type ResolveCredentialDependencies = {
  createOAuthClient: typeof createGoogleOAuthClient;
  getUserTokens: typeof getUserOAuthTokens;
  saveUserTokens: typeof saveUserOAuthTokens;
  warn?: (message: string) => void;
  env?: Record<string, string | undefined>;
};

const WRITE_GRANT_SCOPES = [
  "https://www.googleapis.com/auth/youtube",
  "https://www.googleapis.com/auth/youtube.force-ssl",
  "https://www.googleapis.com/auth/youtube.upload",
];

function parseScopeSet(scope?: string | null) {
  if (!scope) return new Set<string>();
  return new Set(scope.split(/\s+/).map((entry) => entry.trim()).filter(Boolean));
}

function assertRequiredScopes(
  scopeSet: Set<string>,
  requiredScopes: readonly string[]
) {
  if (requiredScopes.length === 0) return;

  const missing = requiredScopes.filter((scope) => !scopeSet.has(scope));
  if (missing.length > 0) {
    throw authScopeInsufficient(missing);
  }
}

async function refreshScopeSet(
  oauth2: ReturnType<typeof createGoogleOAuthClient>,
  accessToken: string,
  fallbackScopeSet: Set<string>
) {
  try {
    const tokenInfo = await oauth2.getTokenInfo(accessToken);
    return parseScopeSet(tokenInfo.scopes?.join(" "));
  } catch {
    return fallbackScopeSet;
  }
}

function buildFromStoredUser(
  user: StoredOAuthToken,
  fallbackScopeSet: Set<string>
): ResolvedCredentials {
  if (!user.accessToken) {
    throw new DomainError({
      code: "unauthorized",
      message: "User has no access token stored",
      details: { userId: user.userId },
    });
  }

  return {
    credentialRef: { userId: user.userId },
    accessToken: user.accessToken,
    refreshToken: user.refreshToken ?? undefined,
    tokenExpiry: user.tokenExpiry ?? undefined,
    scopeSet: fallbackScopeSet,
  };
}

export function createGoogleCredentialResolver(
  deps: ResolveCredentialDependencies = {
    createOAuthClient: createGoogleOAuthClient,
    getUserTokens: getUserOAuthTokens,
    saveUserTokens: saveUserOAuthTokens,
  }
) {
  let writeGrantWarned = false;
  return async function resolveGoogleCredentials(args: {
    credentialRef: CredentialRef;
    requiredScopes: readonly string[];
  }): Promise<ResolvedCredentials> {
    const oauth2 = deps.createOAuthClient();

  let resolved: ResolvedCredentials;

    if ("userId" in args.credentialRef) {
      const user = await deps.getUserTokens(args.credentialRef.userId);
      if (!user) {
        throw authUserNotFound("User not found for credential resolution", {
          userId: args.credentialRef.userId,
        });
      }

      resolved = buildFromStoredUser(user, parseScopeSet(user.scope));
    } else {
      resolved = {
        credentialRef: args.credentialRef,
        accessToken: args.credentialRef.accessToken,
        refreshToken: args.credentialRef.refreshToken,
        tokenExpiry: args.credentialRef.tokenExpiry,
        scopeSet: parseScopeSet(args.credentialRef.scope),
      };
    }

    oauth2.setCredentials({
      access_token: resolved.accessToken,
      refresh_token: resolved.refreshToken,
      expiry_date: resolved.tokenExpiry ? resolved.tokenExpiry * 1000 : undefined,
    });

    resolved.scopeSet = await refreshScopeSet(oauth2, resolved.accessToken, resolved.scopeSet);

  const now = Math.floor(Date.now() / 1000);
  const isExpired = typeof resolved.tokenExpiry === "number" && resolved.tokenExpiry <= now;

    if (isExpired) {
      if (!resolved.refreshToken) {
        throw authRefreshTokenMissing({
          message: "Access token expired and refresh token is missing",
          credentialRef: args.credentialRef,
        });
      }

      try {
        const refreshed = await oauth2.refreshAccessToken();
        const credentials = refreshed.credentials;

        resolved.accessToken = credentials.access_token ?? resolved.accessToken;
        resolved.refreshToken = credentials.refresh_token ?? resolved.refreshToken;
        resolved.tokenExpiry = credentials.expiry_date
          ? Math.floor(credentials.expiry_date / 1000)
          : resolved.tokenExpiry;
        resolved.scopeSet = await refreshScopeSet(oauth2, resolved.accessToken, resolved.scopeSet);

        if ("userId" in args.credentialRef) {
          await deps.saveUserTokens(args.credentialRef.userId, {
            accessToken: resolved.accessToken,
            refreshToken: resolved.refreshToken,
            tokenExpiry: resolved.tokenExpiry,
            scope: [...resolved.scopeSet].join(" "),
          });
        }
      } catch {
        throw new DomainError({
          code: "unauthorized",
          message: "Access token refresh failed",
        });
      }
    }

    const env = deps.env ?? process.env;
    if (env.TUBEMASTER_WRITE_SCOPES !== "1" && WRITE_GRANT_SCOPES.some((scope) => resolved.scopeSet.has(scope))) {
      if (!writeGrantWarned) {
        writeGrantWarned = true;
        (deps.warn ?? ((message: string) => console.warn(message)))(
          "Stored credentials still carry a YouTube write grant at Google, but TUBEMASTER_WRITE_SCOPES is not \"1\": TubeMaster ignores it and stays read-only. Revoke TubeMaster in Google Account > Security > Third-party access to remove the grant at Google.",
        );
      }
      // Runtime guard: without the explicit opt-in, stored write scopes count as absent.
      resolved.scopeSet = new Set([...resolved.scopeSet].filter((scope) => !WRITE_GRANT_SCOPES.includes(scope)));
      const missingWrite = args.requiredScopes.filter((scope) => WRITE_GRANT_SCOPES.includes(scope));
      if (missingWrite.length > 0) {
        throw new DomainError({
          code: "AUTH_SCOPE_INSUFFICIENT",
          message: "Credentials are missing required OAuth scopes: write operations are disabled unless TUBEMASTER_WRITE_SCOPES=1 is set (then log in again).",
          details: { missingScopes: missingWrite },
        });
      }
    }

    assertRequiredScopes(resolved.scopeSet, args.requiredScopes);
    return resolved;
  };
}

export const resolveGoogleCredentials = createGoogleCredentialResolver();
