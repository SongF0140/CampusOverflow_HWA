import { describe, expect, it } from "vitest";

import { tokenCookieName } from "./token-cookie";

describe("tokenCookieName", () => {
  it("按端口生成独立 Cookie 名", () => {
    expect(tokenCookieName("http://localhost:3000/")).toBe("co_token_3000");
    expect(tokenCookieName("http://localhost:3010/teacher")).toBe("co_token_3010");
    expect(tokenCookieName("http://localhost:3020/admin")).toBe("co_token_3020");
  });

  it("缺省端口按协议补 80/443", () => {
    expect(tokenCookieName("http://example.com/")).toBe("co_token_80");
    expect(tokenCookieName("https://example.com/")).toBe("co_token_443");
  });

  it("URL 无法解析时退回基础名", () => {
    expect(tokenCookieName("not a url")).toBe("co_token");
  });
});
