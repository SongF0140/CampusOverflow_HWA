import { createGovernanceLoopState, transitionGovernanceLoop } from "./governance-loop-state.js";

export interface GovernanceAction { action: string; reason: string; duration_days: number | null }
export interface GovernanceObservation { observation_ref: string; [key: string]: unknown }
export interface GovernanceAssessment { decision: "continue" | "goal_reached" | "handoff"; progress: boolean; evidence_refs: string[] }
export class GovernanceRetryError extends Error {
  constructor(readonly code: "target_changed" | "action_invalid") { super(code); }
}
export interface GovernanceFailureFeedback {
  code: string; previous_round: number; attempted_action?: string; completed_actions: string[];
}
export interface GovernanceRoundDeps {
  observe(): Promise<GovernanceObservation>;
  plan(observation: GovernanceObservation, round: number, feedback?: GovernanceFailureFeedback): Promise<{ actions: GovernanceAction[] }>;
  propose(round: number, index: number, action: GovernanceAction, observation: GovernanceObservation): Promise<string>;
  approval(requestId: string): Promise<string>;
  cancelApproval?(requestId: string): Promise<void>;
  execute(requestId: string): Promise<"executed" | "unknown" | "target_changed" | "authorization_failed">;
  evaluate(observation: GovernanceObservation, round: number): Promise<GovernanceAssessment>;
  wait(): Promise<void>; finish(status: "completed" | "needs_human", reason: string): Promise<void>;
  activeMs(): number;
}

/** 运行于Workflow确定性上下文；所有副作用由持久step代理提供，sleep不消耗活动时间。 */
export const runGovernanceRounds = async (task: { task_id: string; trace_id: string }, deps: GovernanceRoundDeps) => {
  let state = createGovernanceLoopState({ task_id: task.task_id, trace_id: task.trace_id });
  let toolCalls = 0;
  let feedback: GovernanceFailureFeedback | undefined;
  const event = (input: Record<string, unknown>) => {
    state = transitionGovernanceLoop(state, { round: state.round, revision: state.revision, ...input });
  };
  const finish = async (reason: string) => {
    const status = reason === "goal_reached" ? "completed" : "needs_human";
    await deps.finish(status, reason);
    return { status, reason, checkpoint: state, tool_calls: toolCalls, active_ms: deps.activeMs() };
  };
  const checkBudget = () => {
    if (deps.activeMs() >= 120_000) throw new Error("active_time_budget");
    if (toolCalls >= 40) throw new Error("tool_call_budget");
  };
  const tool = async <T>(call: () => Promise<T>): Promise<T> => { checkBudget(); toolCalls++; return call(); };
  try {
    while (state.phase === "acting") {
      const completedActions: string[] = [];
      let attemptedAction: string | undefined;
      try {
      const before = await tool(deps.observe);
      if (before.content_complete !== true) return finish("observation_incomplete");
      const plan = await deps.plan(before, state.round, feedback);
      if (plan.actions.length > 3) throw new Error("invalid_plan");
      // 先全部建单，再并行等待各自审批；状态机仍是单待审动作，结果按顺序落账
      const requestIds: string[] = [];
      for (const [index, action] of plan.actions.entries()) {
        attemptedAction = action.action;
        requestIds.push(await tool(() => deps.propose(state.round, index, action, before)));
      }
      // 所有待审动作共享一个轮询节拍：每 tick 并行读一次，任一失效立即停止等待
      const approvals: string[] = requestIds.map(() => "pending");
      let unresolved = requestIds.map((_, index) => index);
      while (unresolved.length > 0) {
        const settled = await Promise.all(unresolved.map(async index => ({
          index, status: await deps.approval(requestIds[index]!),
        })));
        for (const item of settled) approvals[item.index] = item.status;
        unresolved = unresolved.filter(index => approvals[index] === "pending");
        if (unresolved.length === 0 || approvals.some(status => status === "invalidated")) break;
        checkBudget(); await deps.wait();
      }
      // 任一申请 invalidated 表示目标已变：先取消仍在 pending 的兄弟申请，
      // 再立即进入 target_changed 重规划，避免把 pending 误判为 cancelled 后结束任务。
      if (approvals.some(status => status === "invalidated")) {
        await Promise.all(requestIds.map((requestId, index) =>
          approvals[index] === "pending" && deps.cancelApproval
            ? deps.cancelApproval(requestId).catch(() => undefined)
            : Promise.resolve(),
        ));
        throw new GovernanceRetryError("target_changed");
      }
      for (const [index, action] of plan.actions.entries()) {
        attemptedAction = action.action;
        const requestId = requestIds[index]!;
        const approval = approvals[index]!;
        event({ type: "wait_approval", action_ref: requestId });
        const outcome = approval === "invalidated" ? "invalidated" : ["approved", "executed"].includes(approval) ? "approved"
          : approval === "rejected" ? "denied" : approval === "expired" ? "expired" : "cancelled";
        event({ type: "approval_resolved", action_ref: requestId, outcome });
        if (approval === "invalidated") throw new GovernanceRetryError("target_changed");
        if (state.stop_reason) return finish(state.stop_reason);
        let executed = await tool(() => deps.execute(requestId));
        if (executed === "unknown") {
          event({ type: "result_unknown", action_ref: requestId });
          // 只核对/重试同一execution，绝不换request或参数重新执行。
          for (let attempt = 0; attempt < 3 && executed === "unknown"; attempt++) {
            checkBudget(); await deps.wait(); executed = await tool(() => deps.execute(requestId));
          }
          if (executed === "unknown") return finish("result_unknown");
          event({ type: "result_verified", action_ref: requestId, outcome: executed === "executed" ? "executed" : "not_executed" });
        }
        if (executed === "target_changed") throw new GovernanceRetryError("target_changed");
        if (executed === "authorization_failed") return finish("authorization_failed");
        completedActions.push(action.action);
      }
      const after = await tool(deps.observe);
      if (after.content_complete !== true) return finish("observation_incomplete");
      if (deps.activeMs() >= 120_000) throw new Error("active_time_budget");
      const assessment = await deps.evaluate(after, state.round);
      event({ type: "evaluate", observation_refs: [after.observation_ref], assessment });
      feedback = undefined;
      } catch (error) {
        if (!(error instanceof GovernanceRetryError)) throw error;
        feedback = { code: error.code, previous_round: state.round,
          attempted_action: attemptedAction, completed_actions: completedActions };
        const current = await tool(deps.observe);
        event({ type: "replan", observation_refs: [current.observation_ref] });
      }
    }
    return finish(state.stop_reason ?? "model_handoff");
  } catch (error) {
    const reason = error instanceof Error && ["active_time_budget", "tool_call_budget"].includes(error.message)
      ? error.message : "workflow_error";
    return finish(reason);
  }
};
