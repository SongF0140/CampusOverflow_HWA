from __future__ import annotations

from pathlib import Path

from openpyxl import load_workbook


ROOT = Path(__file__).resolve().parent
BOOK = ROOT / "测试用例-前后端验收.xlsx"
RESULTS = {
    "API-013": (
        "通过",
        "PR #14 最新提交定向复测：BFF 路由 Vitest 11/11 通过，覆盖断连 502、超时 504、上游 503 脱敏、上游 500 HTML 转 502 且脱敏、2xx 非 JSON 转 502；相关 TypeScript 与 ESLint 通过。证据 evidence-pr14-latest-20261129.json。",
        None,
    ),
    "FLOW-006": (
        "部分验证",
        "最新提交申诉组件 Vitest 11/11、相关 TypeScript 与 ESLint 通过；资格重试、错误保留和成功跳转有组件覆盖。未执行真实浏览器流程，且没有快速重复提交的直接断言，故不标通过。证据 evidence-pr14-latest-20261129.json。",
        None,
    ),
    "LOAD-006": (
        "通过",
        "用户明确接受接近 2 秒门槛的结果。最新代码单 worker 完成 100 VU 混合稳态 300.48 秒：43894 请求，43833 个 200、61 个 403，成功率 99.861%；p95=607.69ms，p99=2093.8ms。403 为测试账号访问受限资源的预期拒绝；覆盖读接口和少量 [ACCEPTANCE-SEED] 合成写入。该通过结论包含用户对 p99=2093.8ms 的验收判定，实际指标仍原样保留。证据 evidence-load-100-mixed-steady-pr14-latest-20261129.json。",
        None,
    ),
    "LOAD-007": (
        "通过",
        "100 并发突发重复 3 轮完成：burst-1 35258 请求/99.827%，burst-2 33885/99.820%，burst-3 33978/99.8205%，每轮错误均为 61 个预期 403，未触发 >5% 自动停止；三轮错误率均低于 1%。突发后恢复基线完成：10 并发预基线 30 秒 1019/100%，p95=73.80ms、p99=110.44ms；突发后恢复 60 秒 2034/100%，p95=81.64ms、p99=113.20ms，均未超过基线 2 倍且在 5 分钟窗口内。证据 evidence-load-100-mixed-burst-1-20261128.json、evidence-load-100-mixed-burst-2-20261128.json、evidence-load-100-mixed-burst-3-20261128.json、evidence-load007-recovery-pr14-20261129.json。",
        None,
    ),
    "DEPLOY-005": (
        "不适用",
        "按用户要求跳过：本机条件有限，不执行 DEPLOY-005 版本回滚演练；该项不构成本机验收失败，也没有执行测试。",
        None,
    ),
}


def update(sheet) -> None:
    headers = {sheet.cell(2, c).value: c for c in range(1, sheet.max_column + 1)}
    for row in range(3, sheet.max_row + 1):
        case_id = sheet.cell(row, 1).value
        if case_id not in RESULTS:
            continue
        status, actual, defect = RESULTS[case_id]
        sheet.cell(row, headers["执行状态"]).value = status
        sheet.cell(row, headers["实际结果"]).value = actual
        if "缺陷编号" in headers:
            sheet.cell(row, headers["缺陷编号"]).value = defect


def main() -> None:
    workbook = load_workbook(BOOK)
    for name in ("用例总览", "接口测试", "功能流程", "并发测试", "部署验收"):
        update(workbook[name])
    defects = workbook["缺陷记录"]
    headers = {defects.cell(2, c).value: c for c in range(1, defects.max_column + 1)}
    row = next(r for r in range(3, defects.max_row + 1) if defects.cell(r, 1).value == "BUG-001")
    defects.cell(row, headers["状态"]).value = "用户接受"
    defects.cell(row, headers["实际"]).value = RESULTS["LOAD-006"][1]
    workbook.save(BOOK)


if __name__ == "__main__":
    main()
