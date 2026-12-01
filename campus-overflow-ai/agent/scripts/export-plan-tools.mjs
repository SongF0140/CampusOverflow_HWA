// 计划工具契约生成：Agent 侧清单是唯一人工维护源，后端审计读取生成的 JSON。
import { mkdirSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { PLAN_TOOL_NAMES } from "../src/auth/role-capabilities.ts";

const here = dirname(fileURLToPath(import.meta.url));
const target = resolve(here, "../../backend/app/modules/governance/plan_tools.json");

mkdirSync(dirname(target), { recursive: true });
writeFileSync(target, `${JSON.stringify(PLAN_TOOL_NAMES, null, 2)}\n`, "utf8");
console.log(`wrote ${PLAN_TOOL_NAMES.length} plan tools -> ${target}`);
