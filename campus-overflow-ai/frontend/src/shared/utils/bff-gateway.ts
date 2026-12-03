// BFF 网关错误：业务后端与 AI 服务共用同一脱敏响应，避免上游堆栈或内部地址透出
export type GatewayStatus = 502 | 503 | 504;

/** 网关错误：统一结构、带 trace 与重试提示，不暴露上游地址或异常细节。 */
export function gatewayError(status: GatewayStatus, traceId: string): Response {
  return Response.json(
    {
      code: status,
      data: null,
      message: status === 504 ? "上游服务响应超时，请稍后重试" : "上游服务暂不可用，请稍后重试",
    },
    { status, headers: { "x-trace-id": traceId, "retry-after": "5" } },
  );
}
