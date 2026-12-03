import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  cookieList: [] as Array<{ name: string; value: string }>,
  requestHeaders: new Map<string, string>(),
}));

vi.mock("next/headers", () => ({
  cookies: async () => ({
    getAll: () => mocks.cookieList,
    get: (name: string) => mocks.cookieList.find((item) => item.name === name),
  }),
  headers: async () => ({
    get: (name: string) => mocks.requestHeaders.get(name.toLowerCase()) ?? null,
  }),
}));

import { getServerMe } from "./server-auth";

const fetchMock = vi.fn();

beforeEach(() => {
  mocks.cookieList = [];
  mocks.requestHeaders = new Map([["host", "localhost:3000"]]);
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

function okUser(user: Record<string, unknown>): Response {
  return new Response(JSON.stringify({ code: 200, data: user, message: "ok" }), {
    status: 200,
    headers: { "content-type": "application/json" },
  });
}

describe("getServerMe", () => {
  it("无登录 Cookie 时不请求后端，直接视为未登录", async () => {
    await expect(getServerMe()).resolves.toBeNull();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("用当前端口的 Cookie 调后端 /api/users/me 验签，并返回服务端身份", async () => {
    mocks.cookieList = [
      { name: "co_token_3010", value: "teacher-port-token" },
      { name: "co_token_3000", value: "student-port-token" },
    ];
    fetchMock.mockResolvedValue(okUser({ id: 7, role: "student", username: "s" }));

    const user = await getServerMe();

    expect(user).toEqual({ id: 7, role: "student", username: "s" });
    expect(fetchMock).toHaveBeenCalledWith(
      "http://localhost:8000/api/users/me",
      expect.objectContaining({
        headers: expect.objectContaining({ authorization: "Bearer student-port-token" }),
      }),
    );
  });

  it("伪造或过期 Cookie 被后端拒绝（401）时返回 null", async () => {
    mocks.cookieList = [{ name: "co_token_3000", value: "forged-admin-token" }];
    fetchMock.mockResolvedValue(new Response("{}", { status: 401 }));

    await expect(getServerMe()).resolves.toBeNull();
  });

  it("后端不可达时按未登录处理，不抛出到页面", async () => {
    mocks.cookieList = [{ name: "co_token_3000", value: "token" }];
    fetchMock.mockRejectedValue(new DOMException("timeout", "TimeoutError"));

    await expect(getServerMe()).resolves.toBeNull();
  });
});
