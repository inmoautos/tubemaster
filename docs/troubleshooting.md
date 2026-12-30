# TubeMaster Troubleshooting

<- [Back to README](../README.md)

This page maps common errors to concrete fixes.

## OAuth / login errors

### `AUTH_CALLBACK_INVALID`

Typical causes:

- Loopback callback timeout in CLI login
- Redirect URI mismatch in Google Cloud
- Invalid callback state/code

Checks:

1. Verify OAuth redirect URIs in Google Cloud:
   - `http://localhost:3102/api/auth/callback/google`
   - `http://127.0.0.1:8787` (or your configured callback port)
2. Retry CLI login:
   - `npm run cli:video-metadata -- auth login`
3. The Web UI always uses port `3102`; keep `NEXTAUTH_URL=http://localhost:3102` in `.env.local`.
4. If the CLI callback port is custom, set `CLI_OAUTH_CALLBACK_PORT` and update its redirect URI.

### `AUTH_USER_NOT_FOUND`

Meaning: no active local auth context was resolved.

Fix:

1. Login again:
   - `npm run cli:video-metadata -- auth login`
2. Verify:
   - `npm run cli:video-metadata -- auth whoami`

### `AUTH_REFRESH_TOKEN_MISSING`

Meaning: stored credentials cannot refresh access token.

Fix:

1. Re-authenticate with consent prompt (CLI login does this by default).
2. Ensure OAuth consent flow can issue offline access.

### YouTube Analytics API disabled (`403 accessNotConfigured` / `SERVICE_DISABLED`)

Meaning: the OAuth grant is valid, but the Google Cloud project has not enabled `youtubeanalytics.googleapis.com`.

Fix:

1. Open **Google Cloud Console → APIs & Services → Library** for the project used by `GOOGLE_CLIENT_ID`.
2. Enable **YouTube Analytics API**.
3. Wait a few minutes for Google to propagate the change.
4. Reload `http://localhost:3102/dashboard` and retry the selected period. No code or OAuth-secret change is required.

### `AUTH_SCOPE_INSUFFICIENT`

Meaning: token exists but lacks required scope(s).

Fix:

1. For read-only workflows, confirm the OAuth consent screen includes:
   - `https://www.googleapis.com/auth/youtube.readonly`
   - `https://www.googleapis.com/auth/yt-analytics.readonly`
2. Write operations (upload, scheduling, metadata and playlist edits) return this error by default. Only if you want them: set `TUBEMASTER_WRITE_SCOPES=1`, add `https://www.googleapis.com/auth/youtube` and `https://www.googleapis.com/auth/youtube.force-ssl` to the consent screen, and log in again.
3. Old tokens that still carry write scopes are ignored at runtime unless `TUBEMASTER_WRITE_SCOPES=1` (TubeMaster logs a one-time warning), so write operations fail with this error even though Google still holds the grant. The dashboard upload/schedule UI stays visible but fails by default.
4. To remove the old grant at Google, revoke TubeMaster in Google Account → Security → Third-party access, then log in again. `auth logout` only clears the local token; it does not revoke anything at Google.

### Transcript unavailable: `permissions-insufficient`

Meaning: the captions API was reached with a token that lacks `youtube.force-ssl`. With the read-only default this should not happen: sessions without `force-ssl` use the `yt-dlp` provider automatically.

Fix:

1. Install `yt-dlp` and make sure it is on `PATH` (see [transcripts](transcripts.md)), or pass `--provider yt-dlp` explicitly.
2. Retry:
   - `npm run cli:video-metadata -- transcript --videoId <VIDEO_ID>`
3. The automatic fallback cannot reach private or unlisted own videos (anonymous access only), sends the server IP and video ID to YouTube, and runs yt-dlp up to 2 times (45 s total budget); see [transcripts](transcripts.md#limits-of-the-automatic-yt-dlp-fallback).
4. Only if you need the YouTube captions API (your own videos, write access granted): set `TUBEMASTER_WRITE_SCOPES=1`, add `youtube` and `youtube.force-ssl` to the consent screen, revoke prior authorization, and run `npm run cli:video-metadata -- auth login`.

---

## Write guardrail errors

TubeMaster protects sensitive writes with expected channel checks.

### `WRITE_CHANNEL_REQUIRED`

Meaning: write operation needs expected channel, but none was provided/resolved.

Fix:

- Pass `--expectedChannelId <UC...>` on CLI mutation commands.
- Or persist channel selection first:
  - `npm run cli:video-metadata -- auth list-channels`
  - `npm run cli:video-metadata -- auth select-channel --channelId <UC...>`

### `WRITE_CHANNEL_MISMATCH`

Meaning: expected channel does not match active OAuth channel.

Fix:

1. Re-auth with the intended account/channel.
2. Or select the currently active channel as expected.

### `WRITE_CHANNEL_UNRESOLVED`

Meaning: expected channel exists, but active OAuth channel could not be resolved.

Fix:

1. Re-authenticate.
2. Re-check context with `auth whoami`.

---

## Metadata/API errors

### `target_language_unresolvable`

Meaning: app could not infer target language for metadata apply.

Fix the YouTube video metadata state so one of these is true:

- `snippet.defaultLanguage` is set, or
- exactly one localization locale exists.

### `validation_failed`

Common reasons:

- Missing required CLI flags (`--videoId`, `--expectedChannelId`, etc.)
- Invalid JSON payload in API routes
- Invalid tool input in MCP

Fix: check command/JSON payload against [docs/interfaces.md](./interfaces.md).

### `unauthorized` / HTTP `401`

Meaning: no authenticated session/token for current interface.

Fix:

- Web UI: sign in again from `/`
- CLI/MCP: run CLI `auth login`

---

## Environment issues

### App starts but auth fails immediately

Check required env vars exist in `.env.local`:

- `GOOGLE_CLIENT_ID`
- `GOOGLE_CLIENT_SECRET`
- `NEXTAUTH_URL`
- `NEXTAUTH_SECRET`

Next.js reads `.env.local` from the **current project/worktree root**. Git worktrees do not share ignored environment files, so a worktree can start normally while OAuth fails with `client_id is required`. Before testing a worktree, verify the file exists there and contains the required keys:

```bash
test -f .env.local
awk -F= '/^[A-Za-z_][A-Za-z0-9_]*=/{print $1}' .env.local | sort
```

If the file is missing, copy it from your local private environment source into that worktree's root; never commit `.env.local` or print its values.

### Wrong callback host/port

The development server uses port `3102`, not the default Next.js port `3000`:

```bash
npm run dev
# open http://localhost:3102
```

A browser error at `http://localhost:3102` with `ERR_CONNECTION_REFUSED` means no development server is running there. This is separate from an OAuth credential error.

- Web callback uses `NEXTAUTH_URL` + `/api/auth/callback/google`
- CLI callback uses `http://127.0.0.1:<CLI_OAUTH_CALLBACK_PORT|8787>`

Make sure Google OAuth redirect URIs match these exactly.

-> Next: [docs/getting-started.md](./getting-started.md)

<- [Back to README](../README.md)
