import { NextResponse } from "next/server";
import { withAuditRoute } from "@/lib/audit/request";
import { getServerSession } from "next-auth";
import { authOptions } from "@/lib/auth";
import { createPlaylistManagementCore } from "@/lib/playlist-management";
import { isDomainError } from "@/lib/video-metadata/contracts";

type CreatePlaylistRouteDeps = {
  getSession: () => Promise<{ user?: { id?: string | null } } | null>;
  core: Pick<ReturnType<typeof createPlaylistManagementCore>, "createPlaylist">;
};

export function createCreatePlaylistPostHandler(
  deps: CreatePlaylistRouteDeps = {
    getSession: () => getServerSession(authOptions),
    core: createPlaylistManagementCore(),
  }
) {
  return async function POST(request: Request) {
    const session = await deps.getSession();
    if (!session?.user?.id) {
      return NextResponse.json({ error: "Unauthorized" }, { status: 401 });
    }

    const { title, description, privacyStatus } = await request.json();
    if (!title?.trim()) {
      return NextResponse.json({ error: "Title is required" }, { status: 400 });
    }

    try {
      const result = await deps.core.createPlaylist({
        credentialRef: { userId: session.user.id },
        title: title.trim(),
        description,
        privacyStatus,
      });

      return NextResponse.json(result.playlist, { status: 201 });
    } catch (error) {
      if (isDomainError(error) && error.code === "AUTH_SCOPE_INSUFFICIENT") {
        return NextResponse.json({ error: error.code }, { status: 403 });
      }
      throw error;
    }
  };
}

export const POST = withAuditRoute("youtube.playlists.create", createCreatePlaylistPostHandler());
