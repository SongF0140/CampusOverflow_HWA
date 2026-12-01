// 跨服务契约：后端审计清单必须与 Agent 计划工具清单逐项一致，任一侧漂移即失败。
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import { PLAN_TOOL_NAMES } from "../src/auth/role-capabilities";

const contractPath = fileURLToPath(
  new URL("../../backend/app/modules/governance/plan_tools.json", import.meta.url),
);

describe("计划工具审计契约", () => {
  it("后端审计清单与 Agent 计划工具清单逐项一致", () => {
    const backendTools = JSON.parse(readFileSync(contractPath, "utf8")) as string[];
    expect([...backendTools].sort()).toEqual([...PLAN_TOOL_NAMES].sort());
  });
});
