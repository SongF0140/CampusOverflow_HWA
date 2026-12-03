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
import { clearServerMeCache, invalidateServerMe } from "./server-me-cache";

const fetchMock = vi.fn();

beforeEach(() => {
  mocks.cookieList = [];
  mocks.requestHeaders = new Map([["host", "localhost:3000"]]);
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
  clearServerMeCache();
});

afterEach(() => {
  vi.useRealTimers();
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

describe("getServerMe 短 TTL 缓存", () => {
  it("同一 Token 在 TTL 内只请求一次后端", async () => {
    mocks.cookieList = [{ name: "co_token_3000", value: "same-token" }];
    fetchMock.mockResolvedValue(okUser({ id: 7, role: "student" }));

    const first = await getServerMe();
    const second = await getServerMe();

    expect(second).toEqual(first);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("不同 Token 分别校验，不会串号", async () => {
    fetchMock.mockResolvedValue(okUser({ id: 7, role: "student" }));
    mocks.cookieList = [{ name: "co_token_3000", value: "token-a" }];
    await getServerMe();

    fetchMock.mockResolvedValue(okUser({ id: 9, role: "teacher" }));
    mocks.cookieList = [{ name: "co_token_3000", value: "token-b" }];
    const second = await getServerMe();

    expect(second).toEqual({ id: 9, role: "teacher" });
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("TTL 到期后重新向后端校验", async () => {
    vi.useFakeTimers();
    mocks.cookieList = [{ name: "co_token_3000", value: "token" }];
    fetchMock.mockResolvedValue(okUser({ id: 7, role: "student" }));

    await getServerMe();
    await getServerMe();
    expect(fetchMock).toHaveBeenCalledTimes(1);

    vi.advanceTimersByTime(10_001);
    await getServerMe();
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("后端拒绝的凭证不写缓存，下次仍重新校验", async () => {
    mocks.cookieList = [{ name: "co_token_3000", value: "token" }];
    fetchMock.mockResolvedValueOnce(new Response("{}", { status: 401 }));
    await expect(getServerMe()).resolves.toBeNull();

    fetchMock.mockResolvedValueOnce(okUser({ id: 7, role: "student" }));
    await expect(getServerMe()).resolves.toEqual({ id: 7, role: "student" });
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("并发未命中只发一次请求", async () => {
    mocks.cookieList = [{ name: "co_token_3000", value: "token" }];
    fetchMock.mockResolvedValue(okUser({ id: 7, role: "student" }));

    const [first, second] = await Promise.all([getServerMe(), getServerMe()]);

    expect(first).toEqual(second);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});

describe("端口兜底与显式失效", () => {
  it("当前端口 Cookie 缺失且存在多个端口的 Token 时不兜底，按未登录处理", async () => {
    mocks.cookieList = [
      { name: "co_token_3010", value: "teacher-token" },
      { name: "co_token_3020", value: "admin-token" },
    ];

    await expect(getServerMe()).resolves.toBeNull();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("仅有唯一 Token 候选时允许兜底（生产单端）", async () => {
    mocks.cookieList = [{ name: "co_token_8443", value: "only-token" }];
    fetchMock.mockResolvedValue(okUser({ id: 1, role: "admin" }));

    await expect(getServerMe()).resolves.toEqual({ id: 1, role: "admin" });
    expect(fetchMock).toHaveBeenCalledWith(
      "http://localhost:8000/api/users/me",
      expect.objectContaining({
        headers: expect.objectContaining({ authorization: "Bearer only-token" }),
      }),
    );
  });

  it("invalidateServerMe 按 Token 失效，下次重新校验", async () => {
    mocks.cookieList = [{ name: "co_token_3000", value: "token" }];
    fetchMock.mockResolvedValue(okUser({ id: 7, role: "student" }));

    await getServerMe();
    invalidateServerMe("token");
    await getServerMe();

    expect(fetchMock).toHaveBeenCalledTimes(2);
  });
});
