import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({ me: null as unknown }));

vi.mock("@/shared/stores/session-store", () => ({
  useSessionStore: (selector: (state: { me: unknown }) => unknown) => selector({ me: mocks.me }),
}));

import type { UserMe } from "@/shared/types/auth";

import { TeacherBackLink } from "./TeacherBackLink";

function user(patch: Partial<UserMe>): UserMe {
  return {
    id: 7,
    username: "someone",
    email: "someone@campus.edu",
    role: "teacher",
    status: "active",
    ban_reason: null,
    identity_type: "undergraduate",
    assistant_cert_status: "none",
    reputation_score: 0,
    bio: null,
    avatar_url: null,
    created_at: "2026-09-01T10:00:00+08:00",
    ...patch,
  };
}

beforeEach(() => {
  mocks.me = user({ role: "teacher" });
});

afterEach(() => {
  cleanup();
});

describe("TeacherBackLink", () => {
  it("教师不显示返回学生端", () => {
    render(<TeacherBackLink />);

    expect(screen.queryByRole("link", { name: "← 返回学生端" })).toBeNull();
  });

  it("管理员不显示返回学生端", () => {
    mocks.me = user({ role: "admin" });
    render(<TeacherBackLink />);

    expect(screen.queryByRole("link", { name: "← 返回学生端" })).toBeNull();
  });

  it("认证研究生助教显示返回学生端", () => {
    mocks.me = user({
      role: "student",
      identity_type: "postgraduate",
      assistant_cert_status: "approved",
    });
    render(<TeacherBackLink />);

    expect(screen.getByRole("link", { name: "← 返回学生端" }).getAttribute("href")).toBe("/");
  });

  it("未认证研究生不显示返回学生端", () => {
    mocks.me = user({
      role: "student",
      identity_type: "postgraduate",
      assistant_cert_status: "pending",
    });
    render(<TeacherBackLink />);

    expect(screen.queryByRole("link", { name: "← 返回学生端" })).toBeNull();
  });
});
