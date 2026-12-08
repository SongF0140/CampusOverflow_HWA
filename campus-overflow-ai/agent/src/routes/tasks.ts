import { randomUUID } from "node:crypto";
import type { LanguageModel } from "ai";

import { dispatchTask } from "../tasks/index.js";
import { runReviewed } from "../loop/reviewed-run.js";
import { createRunControlGateIfSupported, isRunControlEnabled } from "../loop/run-control-gate.js";
import { RunStoppedError, withUpstreamDeadline } from "../loop/abort.js";
import { PersistentRunAudit } from "../observability/persistent-audit.js";
import type { RunContext } from "../observability/run-context.js";
import { PoolBusyError } from "../orchestrator/scheduler.js";
import { slotKindForTask } from "../runtime/agent-pool.js";
import { buildSkillProposal } from "../skills/proposals.js";
import { TaskTypeSchema } from "../types/index.js";
import { resolveModel, toErrorResponse, type AgentApp, type AppDependencies } from "./support.js";

const BUSY_MESSAGE = "Agent 服务繁忙，请稍后重试";

const courseIdOf = (input: unknown): number | undefined => {
  if (!input || typeof input !== "object" || !("courseId" in input)) return undefined;
  const value = (input as { courseId?: unknown }).courseId;
  return typeof value === "number" && Number.isInteger(value) && value > 0 ? value : undefined;
};

type TaskOutcome =
  | { data: unknown }
  | { failure: ReturnType<typeof toErrorResponse>; run: RunContext };

export const registerTaskRoutes = (app: AgentApp, deps: AppDependencies): void => {
  app.post("/agent/tasks/:type", async (c) => {
    const typeParse = TaskTypeSchema.safeParse(c.req.param("type"));
    if (!typeParse.success) return c.json({ code: 400, data: null, message: "不支持的任务类型" }, 400);
    let model: LanguageModel;
    try {
      model = resolveModel(deps);
    } catch (error) {
      const mapped = toErrorResponse(error);
      return c.json({ code: mapped.status, data: null, message: mapped.message }, mapped.status);
    }
    const pool = deps.pool;
    if (!pool) return c.json({ code: 503, data: null, message: BUSY_MESSAGE }, 503);
    const rawBody: unknown = await c.req.json().catch(() => undefined);
    const kind = slotKindForTask(typeParse.data);
    // trace id 可由调用方复用；追加随机后缀保证并发请求不撞 job_id
    const jobId = `task:${typeParse.data}:${c.get("traceId")}:${randomUUID()}`;

    try {
      return await pool.run(kind, jobId, async (lease) => {
        const control = c.get("runControl");
        control.start();
        // 取消由控制门触发时只中止本次任务，不影响同请求的其他连接。
        const runAbort = new AbortController();
        try {
          const outcome = await pool.runner.run({
            jobId,
            actorKind: kind,
            taskType: typeParse.data,
            principal: c.get("principal"),
            // 同一请求的任务只属于一个客户端；跨任务不共享。
            // 审查 P0-2：进入槽位后派生根租约的客户端，后续内部请求都带 X-Lease-*
            createClient: () => (lease.backend_lease
              ? c.get("internalClient").withLease(lease.backend_lease)
              : c.get("internalClient")),
            model,
            traceId: c.get("traceId"),
            signal: AbortSignal.any([control.signal, lease.signal, runAbort.signal]),
          }, lease, async ({ context, safePoint }): Promise<TaskOutcome> => {
            const audit = new PersistentRunAudit(context.client.audit, context.run, {
              actor_kind: context.actorKind,
              slot_kind: kind,
              slot_id: lease.slot_id,
            });
            try {
              // 让位只允许发生在审计创建之前：重排后重新建运行记录，不会重复写入已完成动作。
              safePoint();
              await audit.create();
              // 仅治理扫描支持人工控制（RC-R05）；开关关闭或客户端不支持时保持现状。
              const runControl = typeParse.data === "moderation_scan" && isRunControlEnabled()
                ? createRunControlGateIfSupported({
                    client: context.client, agentRunId: context.run.agentRunId, traceId: context.run.traceId,
                    signal: context.run.signal,
                    onCancel: () => runAbort.abort(new RunStoppedError("cancelled")),
                    recordEvent: (type) => audit.controlEvent(type),
                  })
                : undefined;
              const data = await runReviewed({ kind: typeParse.data, input: rawBody, model, run: context.run,
                produce: (feedback) => dispatchTask(typeParse.data, rawBody, {
                  runContext: context.run, model, internalClient: context.client,
                  toolRegistry: context.tools, audit, feedback, runControl,
                }) });
              await audit.finish("succeeded");
              const proposal = buildSkillProposal({
                taskType: typeParse.data,
                courseId: courseIdOf(rawBody),
                sourceRunId: context.run.agentRunId,
                plans: audit.recordedPlans(),
              });
              if (proposal && context.client.createSkillProposal) {
                try {
                  await withUpstreamDeadline(
                    undefined,
                    signal => context.client.createSkillProposal!(proposal, context.run.traceId, signal),
                    5_000,
                  );
                } catch {
                  // Skill 沉淀是任务后副作用；失败不回滚或伪装已完成任务失败。
                  console.error(JSON.stringify({
                    event: "skill_proposal_failed",
                    agent_run_id: context.run.agentRunId,
                    trace_id: context.run.traceId,
                  }));
                }
              }
              return { data };
            } catch (error) {
              return { failure: toErrorResponse(await audit.onFailure(error)), run: context.run };
            }
          });

          if ("failure" in outcome) {
            return c.json({ code: outcome.failure.status, data: null, message: outcome.failure.message,
              agent_run_id: outcome.run.agentRunId, trace_id: outcome.run.traceId }, outcome.failure.status);
          }
          return c.json({ code: 200, data: outcome.data, message: "ok" });
        } finally {
          control.dispose();
        }
      });
    } catch (error) {
      if (error instanceof PoolBusyError) {
        return c.json({ code: 503, data: null, message: BUSY_MESSAGE }, 503);
      }
      throw error;
    }
  });
};
