import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";

export default defineConfig({
  resolve: {
    alias: {
      // ESM 环境下无 __dirname，用 import.meta.url 解析项目根
      "@": fileURLToPath(new URL("./src", import.meta.url)),
    },
  },
  test: {
    environment: "jsdom",
    include: ["src/**/*.test.{ts,tsx}"],
    setupFiles: ["src/test/setup.ts"],
    // Windows 全量并行时单个用例可能超过默认 5s（实测 QuestionDetailView 分页用例 5.3s）；
    // 放宽到 15s，避免把机器负载误报为逻辑失败。
    testTimeout: 15000,
    // findBy/waitFor 默认 1s；全量并行时偶发渲染排队导致误报。
    asyncUtilTimeout: 5000,
  },
});
