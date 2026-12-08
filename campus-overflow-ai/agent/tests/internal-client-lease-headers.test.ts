// 审查 P0-1 / P0-2：内部客户端按方法选择读写凭证，并把槽位租约随请求下发。
// 后端在写路径复核租约（fencing 真正生效），因此头缺失或错误都必须能在本层被发现。
import { describe, expect, it, vi } from "vitest";

import { createInternalClient, type SlotLeaseRef } from "../src/internal-client.js";

const runAck = {
  id: 1, user_id: 7, agent_run_id: "run-1", trace_id: "trace-1", status: "running",
};

const envelope = (data: unknown) =>
  new Response(JSON.stringify({ code: 200, data, message: "ok" }), {
    status: 200,
    headers: { "content-type": "application/json" },
  });

const headersOf = (call: unknown[]): Headers =>
  new Headers((call[1] as RequestInit).headers as HeadersInit);

const baseConfig = () => ({
  baseUrl: "http://backend",
  token: "WRITE-TOKEN",
  readToken: "READ-TOKEN",
  authorization: "Bearer user-jwt",
});

describe("内部客户端读写凭证与租约头", () => {
  it("GET 用读凭证，POST 用写凭证", async () => {
    const fetchImpl = vi.fn()
      .mockResolvedValueOnce(envelope({ items: [] }))
      .mockResolvedValueOnce(envelope(runAck));
    const client = createInternalClient({ ...baseConfig(), fetchImpl } as never);

    await client.fetchCatalogTags("t0" as never);
    await client.audit.createRun(
      { agent_run_id: "run-1", task_type: "moderation_scan", input_summary: "x" } as never,
      "t0" as never,
    );

    const get = headersOf(fetchImpl.mock.calls[0]);
    const post = headersOf(fetchImpl.mock.calls[1]);
    expect(get.get("x-service-token")).toBe("READ-TOKEN");
    expect(post.get("x-service-token")).toBe("WRITE-TOKEN");
  });

  it("绑定租约后每个请求都带 X-Lease-* 三头", async () => {
    const fetchImpl = vi.fn().mockResolvedValue(envelope({ items: [] }));
    const client = createInternalClient({ ...baseConfig(), fetchImpl } as never);
    const lease: SlotLeaseRef = { kind: "governance", slotNo: 2, fencingToken: "fence-1" };

    await client.withLease(lease).fetchCatalogTags("t0" as never);

    const headers = headersOf(fetchImpl.mock.calls[0]);
    expect(headers.get("x-lease-kind")).toBe("governance");
    expect(headers.get("x-lease-no")).toBe("2");
    expect(headers.get("x-lease-token")).toBe("fence-1");
  });

  it("未绑定租约时不带租约头（未启用全局准入的部署保持原行为）", async () => {
    const fetchImpl = vi.fn().mockResolvedValue(envelope({ items: [] }));
    const client = createInternalClient({ ...baseConfig(), fetchImpl } as never);

    await client.fetchCatalogTags("t0" as never);

    const headers = headersOf(fetchImpl.mock.calls[0]);
    expect(headers.get("x-lease-kind")).toBeNull();
    expect(headers.get("x-lease-token")).toBeNull();
  });

  it("withLease 派生客户端不改动原客户端的后续请求", async () => {
    // 每个请求需要独立的 Response，复用同一个对象会因 body 已消费而解析失败
    const fetchImpl = vi.fn().mockImplementation(async () => envelope({ items: [] }));
    const client = createInternalClient({ ...baseConfig(), fetchImpl } as never);

    await client.withLease({ kind: "qa", slotNo: 1, fencingToken: "fence-9" })
      .fetchCatalogTags("t0" as never);
    await client.fetchCatalogTags("t0" as never);

    expect(headersOf(fetchImpl.mock.calls[0]).get("x-lease-token")).toBe("fence-9");
    expect(headersOf(fetchImpl.mock.calls[1]).get("x-lease-token")).toBeNull();
  });
});
