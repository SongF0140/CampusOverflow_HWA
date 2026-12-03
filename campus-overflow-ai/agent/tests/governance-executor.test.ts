import { afterEach, expect, it, vi } from "vitest";
import { runGovernanceJob, startGovernanceExecutor } from "../src/scheduler/governance-executor.js";

const receipt = { executed: true };
const claim = { execution_id: "job" };
afterEach(() => { vi.useRealTimers(); });
it("恢复先查回执，已执行不再调用处置", async () => {
  const client = { claim: vi.fn(async () => claim), read: vi.fn(async () => ({ executed: true, receipt })),
    execute: vi.fn(), report: vi.fn() };
  await runGovernanceJob(client);
  expect(client.execute).not.toHaveBeenCalled();
  expect(client.report).toHaveBeenCalledWith(claim, "completed");
});
it("响应丢失先核对同一任务，不重复处置", async () => {
  const client = { claim: vi.fn(async () => claim), read: vi.fn().mockResolvedValueOnce({ executed: false }).mockResolvedValue({ executed: true, receipt }),
    execute: vi.fn().mockRejectedValue(new Error("network")), report: vi.fn() };
  await runGovernanceJob(client, { wait: async () => {} });
  expect(client.execute).toHaveBeenCalledTimes(1);
  expect(client.report).toHaveBeenCalledWith(claim, "completed");
});
it("三次核对仍未知即停，不能新建动作", async () => {
  const client = { claim: vi.fn(async () => claim), read: vi.fn(async () => ({ executed: false })),
    execute: vi.fn().mockRejectedValue(new Error("timeout")), report: vi.fn() };
  await runGovernanceJob(client, { wait: async () => {} });
  expect(client.execute).toHaveBeenCalledTimes(1);
  expect(client.read).toHaveBeenCalledTimes(4);
  expect(client.report).toHaveBeenCalledWith(claim, "result_unknown");
});
it("执行器连续认领直到队列为空，空档才进入下一次轮询", async () => {
  vi.useFakeTimers();
  const first = { execution_id: "job-1" };
  const second = { execution_id: "job-2" };
  const client = {
    claim: vi.fn()
      .mockResolvedValueOnce(first)
      .mockResolvedValueOnce(second)
      .mockResolvedValue(null),
    read: vi.fn(async () => ({ executed: true, receipt })),
    execute: vi.fn(),
    report: vi.fn(async () => undefined),
  };

  const stop = startGovernanceExecutor(() => client, true);
  await vi.advanceTimersByTimeAsync(0);

  expect(client.claim).toHaveBeenCalledTimes(3);
  expect(client.report).toHaveBeenCalledTimes(2);
  expect(client.report).toHaveBeenNthCalledWith(1, first, "completed");
  expect(client.report).toHaveBeenNthCalledWith(2, second, "completed");
  expect(vi.getTimerCount()).toBeGreaterThan(0);
  stop();
});
