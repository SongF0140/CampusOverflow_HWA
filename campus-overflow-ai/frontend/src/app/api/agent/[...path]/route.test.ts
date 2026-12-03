// @vitest-environment node
import { afterEach, describe, expect, it, vi } from "vitest";

import { GET, POST } from "./route";

const context = (path: string[]) => ({ params: Promise.resolve({ path }) });

async function withinTimeout<T>(promise: Promise<T>): Promise<T> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  try {
    return await Promise.race([
      promise,
      new Promise<never>((_, reject) => {
        timer = setTimeout(() => reject(new Error("等待流式响应超时")), 1000);
      }),
    ]);
  } finally {
    clearTimeout(timer);
  }
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("BFF /api/agent/**", () => {
  it("只转发 Cookie 登录凭证与 trace，不接受浏览器自报身份和服务凭证", async () => {
    const fetchMock = vi.fn(async (_url: RequestInfo | URL, _init?: RequestInit) =>
      Response.json({ code: 200, data: null, message: "ok" }),
    );
    vi.stubGlobal("fetch", fetchMock);
    const response = await POST(new Request("http://localhost:3000/api/agent/agent/chat", {
      method: "POST", body: "{}", headers: {
        cookie: "co_token_3000=real%2Duser; other=private", authorization: "Bearer forged-admin",
        "x-service-token": "forged-service", "x-role": "admin", "x-user-id": "999",
        "x-trace-id": "trace-bff-auth",
      },
    }), context(["agent", "chat"]));
    const headers = new Headers(fetchMock.mock.calls[0][1]?.headers);
    expect(headers.get("authorization")).toBe("Bearer real-user");
    expect(headers.get("x-trace-id")).toBe("trace-bff-auth");
    for (const name of ["cookie", "x-service-token", "x-role", "x-user-id"]) {
      expect(headers.get(name)).toBeNull();
    }
    expect(response.headers.get("x-trace-id")).toBe("trace-bff-auth");
    expect(await response.text()).not.toContain("real-user");
  });

  it.each(["co_token_3000=%ZZ", "", "co_token_3000=", "co_token_3000=Bearer%0Ainjection"])(
    "坏 Cookie 不产生 500，也不回落到自报 Authorization：%s", async (cookie) => {
      const fetchMock = vi.fn(async (_url: RequestInfo | URL, _init?: RequestInit) =>
        Response.json({ code: 401, data: null, message: "未登录" }, { status: 401 }),
      );
      vi.stubGlobal("fetch", fetchMock);
      const response = await POST(new Request("http://localhost:3000/api/agent/agent/chat", {
        method: "POST", headers: { cookie, authorization: "Bearer forged-admin" }, body: "{}",
      }), context(["agent", "chat"]));
      expect(response.status).toBe(401);
      expect(new Headers(fetchMock.mock.calls[0][1]?.headers).get("authorization")).toBeNull();
      expect(response.headers.get("x-trace-id")).toBeTruthy();
    },
  );

  it("其他端口的 Cookie 不会被 Agent BFF 读取", async () => {
    const fetchMock = vi.fn(async (_url: RequestInfo | URL, _init?: RequestInit) =>
      Response.json({ code: 200, data: null, message: "ok" }),
    );
    vi.stubGlobal("fetch", fetchMock);
    await POST(new Request("http://localhost:3010/api/agent/agent/chat", {
      method: "POST", body: "{}", headers: { cookie: "co_token_3000=student-token" },
    }), context(["agent", "chat"]));
    const headers = new Headers(fetchMock.mock.calls[0][1]?.headers);
    expect(headers.get("authorization")).toBeNull();
  });

  it("上游未关闭时即返回路由响应，并逐块透传 SSE", async () => {
    let controller!: ReadableStreamDefaultController<Uint8Array>;
    const stream = new ReadableStream<Uint8Array>({
      start(value) {
        controller = value;
      },
    });
    const upstream = new Response(stream, {
      status: 202,
      headers: { "content-type": "text/event-stream; charset=utf-8" },
    });
    vi.stubGlobal("fetch", vi.fn(async () => upstream));
    const encoder = new TextEncoder();
    const first = encoder.encode("data: first\n\n");
    const second = encoder.encode("data: second\n\n");
    controller.enqueue(first);
    const pendingResponse = GET(
      new Request("http://localhost:3000/api/agent/agent/similar-questions"),
      context(["agent", "similar-questions"]),
    );
    let reader: ReadableStreamDefaultReader<Uint8Array> | undefined;

    try {
      const response = await withinTimeout(pendingResponse);
      expect(response.status).toBe(202);
      expect(response.body).toBe(upstream.body);
      reader = response.body!.getReader();
      expect(await withinTimeout(reader.read())).toEqual({ done: false, value: first });
      controller.enqueue(second);
      expect(await withinTimeout(reader.read())).toEqual({ done: false, value: second });
      expect(response.headers.get("content-type")).toBe("text/event-stream; charset=utf-8");
      expect(response.headers.get("cache-control")).toBe("no-cache, no-transform");
      expect(response.headers.get("x-accel-buffering")).toBe("no");
    } finally {
      controller.close();
      await withinTimeout(pendingResponse);
      if (reader) {
        await withinTimeout(reader.cancel());
        reader.releaseLock();
      }
    }
  });

  it.each([400, 401, 403])("保留 4xx JSON 错误响应及状态 %s", async (status) => {
    const payload = { code: status, data: null, message: "请求失败" };
    const upstream = Response.json(payload, { status });
    vi.stubGlobal("fetch", vi.fn(async () => upstream));

    const response = await GET(
      new Request("http://localhost:3000/api/agent/agent/runs/1"),
      context(["agent", "runs", "1"]),
    );

    expect(response.status).toBe(status);
    expect(response.headers.get("content-type")).toBe("application/json");
    expect(response.headers.get("cache-control")).toBeNull();
    expect(response.headers.get("x-accel-buffering")).toBeNull();
    expect(await response.json()).toEqual(payload);
  });

  it("上游 500 不透传堆栈与内部字段，转为统一网关错误", async () => {
    const errorSpy = vi.spyOn(console, "error").mockImplementation(() => undefined);
    vi.stubGlobal("fetch", vi.fn(async () =>
      Response.json(
        { code: 500, message: "TypeError at /app/src/private.ts", stack: "private-host", secret: "hidden" },
        { status: 500 },
      ),
    ));

    const response = await GET(
      new Request("http://localhost:3000/api/agent/agent/runs/1"),
      context(["agent", "runs", "1"]),
    );

    expect(response.status).toBe(502);
    const body = await response.json();
    expect(body).toEqual({ code: 502, data: null, message: "上游服务暂不可用，请稍后重试" });
    expect(JSON.stringify(body)).not.toContain("private.ts");
    expect(JSON.stringify(body)).not.toContain("private-host");
    expect(response.headers.get("x-trace-id")).toBeTruthy();
    expect(response.headers.get("retry-after")).toBe("5");
    expect(errorSpy).toHaveBeenCalled();
    errorSpy.mockRestore();
  });

  it("上游 503 保留状态码但正文脱敏", async () => {
    const errorSpy = vi.spyOn(console, "error").mockImplementation(() => undefined);
    vi.stubGlobal("fetch", vi.fn(async () =>
      new Response("<html>upstream http://private:9000 secret=hidden</html>", {
        status: 503,
        headers: { "content-type": "text/html" },
      }),
    ));

    const response = await GET(
      new Request("http://localhost:3000/api/agent/agent/health"),
      context(["agent", "health"]),
    );

    expect(response.status).toBe(503);
    const body = await response.json();
    expect(body).toEqual({ code: 503, data: null, message: "上游服务暂不可用，请稍后重试" });
    expect(JSON.stringify(body)).not.toContain("private:9000");
    errorSpy.mockRestore();
  });

  it("保留 204 空响应体并沿用缺省 content-type", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(null, { status: 204 })));

    const response = await GET(
      new Request("http://localhost:3000/api/agent/agent/runs/1"),
      context(["agent", "runs", "1"]),
    );

    expect(response.status).toBe(204);
    expect(response.body).toBeNull();
    expect(response.headers.get("content-type")).toBe("application/json");
  });

  it("上游不可用时保持中文 503 JSON 响应", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new Error("offline"); }));

    const response = await GET(
      new Request("http://localhost:3000/api/agent/agent/health"),
      context(["agent", "health"]),
    );

    expect(response.status).toBe(503);
    expect(await response.json()).toEqual({
      code: 503, data: null, message: "AI 服务暂不可用，请稍后重试",
    });
  });

  it.each(["GET", "HEAD", "POST"])("透传 %s 方法、路径、查询、正文和内容类型", async (method) => {
    const fetchMock = vi.fn(async (_url: RequestInfo | URL, _init?: RequestInit) =>
      Response.json({ code: 200, data: null, message: "ok" }),
    );
    vi.stubGlobal("fetch", fetchMock);
    const body = method === "POST" ? "question=测试" : undefined;
    const request = new Request("http://localhost:3000/api/agent/agent/runs/7?limit=2&tag=a%20b", {
      method,
      headers: { "content-type": "text/plain; charset=utf-8" },
      body,
    });

    const response = await (method === "POST" ? POST : GET)(request, context(["agent", "runs", "7"]));
    await response.text();

    expect(fetchMock).toHaveBeenCalledOnce();
    expect(fetchMock.mock.calls[0][0]).toBe(`${process.env.AGENT_ORIGIN ?? "http://localhost:8787"}/agent/runs/7?limit=2&tag=a%20b`);
    expect(fetchMock.mock.calls[0][1]).toEqual(expect.objectContaining({
      method,
      body,
      cache: "no-store",
    }));
    expect(new Headers(fetchMock.mock.calls[0][1]?.headers).get("content-type")).toBe("text/plain; charset=utf-8");
  });

  it("缺少请求 content-type 时使用 application/json，断连信号传给上游", async () => {
    const fetchMock = vi.fn(async (_url: RequestInfo | URL, _init?: RequestInit) =>
      Response.json({ code: 200, data: null, message: "ok" }),
    );
    vi.stubGlobal("fetch", fetchMock);
    const abortController = new AbortController();
    const request = new Request("http://localhost:3000/api/agent/agent/health", {
      signal: abortController.signal,
    });
    const response = await GET(request, context(["agent", "health"]));
    await response.text();

    const init = fetchMock.mock.calls[0][1];
    expect(new Headers(init?.headers).get("content-type")).toBe("application/json");
    expect(new Headers(init?.headers).get("x-trace-id")).toBeTruthy();
    expect(init?.signal).toBe(request.signal);
    abortController.abort();
    expect(init?.signal?.aborted).toBe(true);
  });
});
