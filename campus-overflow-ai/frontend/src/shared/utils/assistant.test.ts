import { describe, expect, it } from "vitest";

import { canAssistCourse, isGraduateAssistant } from "./assistant";

// 用例逐条对应 R-005：学生 + 研究生 + 至少一门课程 approved
describe("isGraduateAssistant（与后端判定一致）", () => {
  it("学生 + 研究生 + 有获批课程 → 是助教", () => {
    expect(
      isGraduateAssistant({ role: "student", identity_type: "postgraduate" }, [3]),
    ).toBe(true);
  });

  it("本科生永不放行", () => {
    expect(
      isGraduateAssistant({ role: "student", identity_type: "undergraduate" }, [3]),
    ).toBe(false);
  });

  it("没有任何获批课程不放行", () => {
    expect(
      isGraduateAssistant({ role: "student", identity_type: "postgraduate" }, []),
    ).toBe(false);
  });

  it("教师 / 管理员即使研究生且有获批关系，也不具备助教能力位", () => {
    for (const role of ["teacher", "admin"] as const) {
      expect(
        isGraduateAssistant({ role, identity_type: "postgraduate" }, [3]),
      ).toBe(false);
    }
  });
});

describe("canAssistCourse（按课程入口）", () => {
  it("只对已获批课程返回 true", () => {
    expect(canAssistCourse([3, 5], 3)).toBe(true);
    expect(canAssistCourse([3, 5], 7)).toBe(false);
    expect(canAssistCourse([], 3)).toBe(false);
  });
});
