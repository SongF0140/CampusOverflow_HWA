"""Exercise the real Next BFF against a local synthetic upstream."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx


ROOT = Path(__file__).resolve().parents[2]
FRONTEND = ROOT / "frontend"
ACCEPTANCE = Path(__file__).resolve().parent


def wait_for(url: str, timeout: int = 45) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if httpx.get(url, timeout=2).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(1)
    raise RuntimeError(f"服务未在 {timeout}s 内启动: {url}")


def main() -> None:
    fake = subprocess.Popen(
        [sys.executable, str(ACCEPTANCE / "fake-upstream-20261128.py")],
        cwd=ROOT, stdout=(ACCEPTANCE / "fake-upstream-run.log").open("w"),
        stderr=subprocess.STDOUT,
    )
    env = os.environ.copy()
    env.update({
        "BACKEND_ORIGIN": "http://127.0.0.1:8013",
        "BACKEND_FETCH_TIMEOUT_MS": "200",
        "BACKEND_EXPORT_TIMEOUT_MS": "300",
    })
    next_server = subprocess.Popen(
        ["node", "node_modules/next/dist/bin/next", "dev", "-p", "3013"], cwd=FRONTEND,
        env=env, stdout=(ACCEPTANCE / "bff-3013.log").open("w"),
        stderr=(ACCEPTANCE / "bff-3013.err").open("w"),
    )
    checks: list[dict] = []
    try:
        wait_for("http://127.0.0.1:3013/")
        for scenario in ("status503", "nonjson", "plain"):
            try:
                response = httpx.get(
                    f"http://127.0.0.1:3013/api/backend/api/health/{scenario}",
                    timeout=5,
                )
                body = response.text
            except httpx.HTTPError as exc:
                checks.append({"scenario": scenario, "error": str(exc), "passed": False})
                continue
            checks.append({
                "scenario": scenario,
                "status": response.status_code,
                "content_type": response.headers.get("content-type", ""),
                "body": body,
                "trace_id": response.headers.get("x-trace-id"),
                "retry_after": response.headers.get("retry-after"),
                "passed": (
                    scenario == "status503"
                    and response.status_code in {502, 503, 504}
                    and "private" not in body.lower()
                    and "secret" not in body.lower()
                ) or (
                    scenario in {"nonjson", "plain"}
                    and response.status_code in {502, 503, 504}
                    and response.headers.get("content-type", "").startswith("application/json")
                    and "private" not in body.lower()
                    and "secret" not in body.lower()
                ),
            })
    finally:
        for process in (next_server, fake):
            process.terminate()
        for process in (next_server, fake):
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
    output = {
        "case_id": "API-013",
        "head": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "frontend": "http://127.0.0.1:3013",
        "upstream": "local synthetic mock 127.0.0.1:8013",
        "checks": checks,
        "summary": {"passed": sum(item.get("passed", False) for item in checks), "total": len(checks)},
    }
    (ACCEPTANCE / "evidence-bff-contract-actual-20261128.json").write_text(
        json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8",
    )
    print(json.dumps(output, ensure_ascii=False))


if __name__ == "__main__":
    main()
