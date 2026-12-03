import { expect, it, vi } from "vitest";
import { runGovernanceRounds, GovernanceRetryError, type GovernanceObservation, type GovernanceRoundDeps } from "../src/loop/governance-workflow-loop.js";

const task = { task_id: "00000000-0000-4000-8000-000000000001", trace_id: "trace" };
const deps = (): GovernanceRoundDeps => {
  let obs = 0;
  return { observe: vi.fn(async () => ({ observation_ref: `obs-${++obs}`, content_complete: true })),
    plan: vi.fn(async () => ({ actions: Array.from({ length: 3 }, () => ({ action: "hide", reason: "复核", duration_days: null })) })),
    propose: vi.fn(async (_r, index) => `request-${index}`),
    approval: vi.fn(async () => "approved"), execute: vi.fn(async () => "executed" as const),
    evaluate: vi.fn(async (observation: GovernanceObservation) => ({
      decision: "continue" as const, progress: true, evidence_refs: [observation.observation_ref],
    })),
    wait: vi.fn(async () => undefined), finish: vi.fn(async () => undefined), activeMs: () => 0 };
};
it("5轮每轮3动作只增加5轮，预算跨轮累计", async () => {
  const d = deps(); const result = await runGovernanceRounds(task, d);
  expect(result.reason).toBe("round_limit"); expect(result.checkpoint.round).toBe(5);
  expect(d.propose).toHaveBeenCalledTimes(15); expect(result.tool_calls).toBe(40);
});
it("已知未执行冲突反馈模型并进入下一轮，不越过五轮", async () => {
  const d = deps();
  d.propose = vi.fn(async () => { throw new GovernanceRetryError("target_changed"); });
  const result = await runGovernanceRounds(task, d);
  expect(result.reason).toBe("round_limit"); expect(result.checkpoint.round).toBe(5);
  expect(d.plan).toHaveBeenCalledTimes(5); expect(d.execute).not.toHaveBeenCalled();
  expect(vi.mocked(d.plan).mock.calls[1]?.[2]?.code).toBe("target_changed");
});
it("申请使用本轮模型观察，观察不完整不调用模型", async () => {
  const d = deps(); d.evaluate = async o => ({ decision: "goal_reached", progress: true, evidence_refs: [o.observation_ref] });
  await runGovernanceRounds(task, d);
  expect(vi.mocked(d.propose).mock.calls[0]?.[3]).toEqual(vi.mocked(d.observe).mock.results[0]?.value && await vi.mocked(d.observe).mock.results[0]!.value);
  const e = deps(); e.observe = async () => ({ observation_ref: "obs-incomplete", content_complete: false });
  expect((await runGovernanceRounds(task, e)).reason).toBe("observation_incomplete");
  expect(e.plan).not.toHaveBeenCalled();
});
it("失败反馈保留本轮已经执行的动作，避免模型盲目重复", async () => {
  const d = deps();
  d.propose = vi.fn(async (_round, index) => {
    if (index === 1) throw new GovernanceRetryError("target_changed");
    return "request-one";
  });
  await runGovernanceRounds(task, d);
  expect(vi.mocked(d.plan).mock.calls[1]?.[2]).toMatchObject({
    code: "target_changed", previous_round: 1, completed_actions: [], attempted_action: "hide",
  });
});
it("一轮动作先全部建单，再并行等待各自审批", async () => {
  const d = deps();
  let inFlight = 0; let maxInFlight = 0;
  d.approval = vi.fn(async () => {
    inFlight += 1; maxInFlight = Math.max(maxInFlight, inFlight);
    await new Promise(resolve => setTimeout(resolve, 0));
    inFlight -= 1; return "approved";
  });
  d.evaluate = async o => ({ decision: "goal_reached", progress: true, evidence_refs: [o.observation_ref] });
  await runGovernanceRounds(task, d);
  expect(d.propose).toHaveBeenCalledTimes(3);
  expect(d.execute).toHaveBeenCalledTimes(3);
  expect(maxInFlight).toBe(3);
});
it("后序 invalidated 立即进入 target_changed，并取消仍在 pending 的兄弟申请", async () => {
  const d = deps();
  const statuses = new Map([
    ["request-0", "pending"], ["request-1", "invalidated"], ["request-2", "pending"],
  ]);
  d.approval = vi.fn(async id => statuses.get(id)!);
  d.cancelApproval = vi.fn(async () => undefined);
  d.plan = vi.fn(async (_observation, round) => round === 1
    ? { actions: Array.from({ length: 3 }, () => ({ action: "hide", reason: "复核", duration_days: null })) }
    : { actions: [] });
  d.evaluate = async o => ({ decision: "goal_reached", progress: true, evidence_refs: [o.observation_ref] });
  const result = await runGovernanceRounds(task, d);
  expect(result.reason).toBe("goal_reached");
  expect(d.cancelApproval).toHaveBeenCalledTimes(2);
  expect(vi.mocked(d.cancelApproval).mock.calls.map(call => call[0]))
    .toEqual(["request-0", "request-2"]);
  expect(vi.mocked(d.plan).mock.calls[1]?.[2]?.code).toBe("target_changed");
  expect(d.execute).not.toHaveBeenCalled();
});
it("多个待审动作共享同一轮询节拍，而不是各自每秒轮询", async () => {
  const d = deps();
  let calls = 0;
  d.approval = vi.fn(async () => { calls += 1; return calls <= 6 ? "pending" : "approved"; });
  d.evaluate = async o => ({ decision: "goal_reached", progress: true, evidence_refs: [o.observation_ref] });
  await runGovernanceRounds(task, d);
  // 并发实现：首轮 3 读 + 1 等，次轮 3 读再等，第三轮通过 → 共 2 次等待
  expect(d.wait).toHaveBeenCalledTimes(2);
});
it("后端根任务元数据不能混入严格检查点", async () => {
  const root = { ...task, status: "active", workflow_run_id: "wrun_test" };
  const d = deps(); d.plan = async () => ({ actions: [] });
  d.evaluate = async o => ({ decision: "goal_reached", progress: true, evidence_refs: [o.observation_ref] });
  expect((await runGovernanceRounds(root, d)).reason).toBe("goal_reached");
});
it("等待审批和核对未知结果仍属于原轮，不新增申请", async () => {
  const d = deps(); d.plan = vi.fn(async () => ({ actions: [{ action: "hide", reason: "复核", duration_days: null }] }));
  d.approval = vi.fn().mockResolvedValueOnce("pending").mockResolvedValue("approved");
  d.execute = vi.fn().mockResolvedValueOnce("unknown").mockResolvedValue("executed");
  d.evaluate = async o => ({ decision: "goal_reached", progress: true, evidence_refs: [o.observation_ref] });
  const result = await runGovernanceRounds(task, d);
  expect(result.checkpoint.round).toBe(1); expect(d.propose).toHaveBeenCalledTimes(1);
  expect(d.execute).toHaveBeenCalledTimes(2); expect(d.wait).toHaveBeenCalledTimes(2);
});
it("连续两轮无进展转人工，活动时间耗尽不再执行", async () => {
  const d = deps(); d.evaluate = async o => ({ decision: "continue", progress: false, evidence_refs: [o.observation_ref] });
  expect((await runGovernanceRounds(task, d)).reason).toBe("no_progress");
  const e = deps(); e.activeMs = () => 120_001;
  expect((await runGovernanceRounds(task, e)).reason).toBe("active_time_budget");
  expect(e.execute).not.toHaveBeenCalled();
});
