import { DomainError } from "@/lib/video-metadata/contracts";
import assert from "node:assert/strict";
import { test } from "node:test";
import { createRecoveryBatchReconcilePostHandler } from "./route";

test("multi reconciliation preserves ordered item results", async () => {
  let received: unknown;
  const handler = createRecoveryBatchReconcilePostHandler({
    getSession: async () => ({ user: { id: "owner" } }),
    reconcileMany: async (_user, body) => { received = body; return { status: "completed", channelId: "channel", items: [{ index: 0, status: "absent", operationId: "first", channelId: "channel" }] }; },
  });
  const response = await handler(new Request("http://localhost/api/youtube/recovery/reconcile/multi", { method: "POST", body: JSON.stringify({ expectedChannelId: "channel", items: [{ operationId: "first" }] }) }));
  assert.deepEqual(await response.json(), { status: "completed", channelId: "channel", items: [{ index: 0, status: "absent", operationId: "first", channelId: "channel" }] });
  assert.deepEqual(received, { expectedChannelId: "channel", items: [{ operationId: "first" }], credentialRef: { userId: "owner" } });
});

test("recovery/reconcile/multi maps AUTH_SCOPE_INSUFFICIENT to 403", async () => {
  const fail = async (): Promise<never> => { throw new DomainError({ code: "AUTH_SCOPE_INSUFFICIENT", message: "missing scope" }); };
  const handler = createRecoveryBatchReconcilePostHandler({ getSession: async () => ({ user: { id: "user-1" } }), reconcileMany: fail });
  const response = await handler(new Request("http://localhost/api/youtube/recovery/reconcile/multi", { method: "POST", body: JSON.stringify({}) }));
  assert.equal(response.status, 403);
  assert.deepEqual(await response.json(), { error: "AUTH_SCOPE_INSUFFICIENT" });
});
