"""隔离验收环境的真实 API 烟测与 100 并发基线。

只调用业务公开 API；不调用 /internal/agent、/api/agent 或 Agent 页面。
结果写入当前目录，避免把令牌、密码和响应正文落盘。
"""
from __future__ import annotations

import json
import os
import statistics
import sys
import threading
import time
from urllib.error import HTTPError
from urllib.error import URLError
from urllib.request import Request, urlopen
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path


ROOT = Path(__file__).resolve().parent
BASE = os.getenv("ACCEPTANCE_BACKEND", "http://127.0.0.1:8001")
PASSWORD = os.environ["ACCEPTANCE_TEST_PASSWORD"]
ACCOUNTS = {
    "admin": "acceptance_admin",
    "teacher": "acceptance_teacher_a",
    "student": "acceptance_student_a",
}


def login(account: str) -> str:
    payload = json.dumps({"account": account, "password": PASSWORD}).encode()
    req = Request(f"{BASE}/api/auth/login", data=payload, headers={"Content-Type": "application/json"})
    with urlopen(req, timeout=10) as response:
        return json.loads(response.read())["data"]["access_token"]


def request(method: str, path: str, token: str | None = None) -> dict:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    req = Request(f"{BASE}{path}", headers=headers, method=method)
    started = time.perf_counter()
    try:
        with urlopen(req, timeout=15) as response:
            status = response.status
    except HTTPError as error:
        status = error.code
    except URLError:
        status = 599
    except (TimeoutError, OSError):
        status = 599
    elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
    return {"status": status, "elapsed_ms": elapsed_ms}


def smoke(tokens: dict[str, str]) -> list[dict]:
    checks = [
        ("GET", "/health", None, 200),
        ("GET", "/api/health", None, 200),
        ("GET", "/api/courses?page=1&page_size=5", "student", 200),
        ("GET", "/api/questions?page=1&page_size=5", "student", 200),
        ("GET", "/api/search?q=acceptance&page=1&page_size=5", "student", 200),
        ("GET", "/api/tags?page=1&page_size=5", "student", 200),
        ("GET", "/api/notifications?page=1&page_size=5", "student", 200),
        ("GET", "/api/reputation/me", "student", 200),
        ("GET", "/api/governance/moderation/cases?page=1&page_size=5", "student", 403),
        ("GET", "/api/governance/moderation/cases?page=1&page_size=5", "admin", 200),
        ("GET", "/api/governance/appeals?page=1&page_size=5", "admin", 200),
        ("GET", "/api/users/me", "admin", 200),
    ]
    results = []
    for method, path, role, expected in checks:
        actual = request(method, path, tokens.get(role) if role else None)
        results.append({"method": method, "path": path, "expected": expected, **actual})
    return results


def concurrent_read(tokens: dict[str, str], users: int = 100) -> dict:
    paths = [
        ("/api/courses?page=1&page_size=20", "student"),
        ("/api/questions?page=1&page_size=20", "student"),
        ("/api/search?q=acceptance&page=1&page_size=20", "student"),
        ("/api/tags?page=1&page_size=20", "student"),
        ("/api/reputation/rank?page=1&page_size=20", "student"),
        ("/api/governance/moderation/cases?page=1&page_size=20", "admin"),
    ]

    def one(index: int) -> dict:
        path, role = paths[index % len(paths)]
        result = request("GET", path, tokens[role])
        return {"path": path, **result}

    started = time.perf_counter()
    rows = []
    with ThreadPoolExecutor(max_workers=users) as pool:
        futures = [pool.submit(one, index) for index in range(users)]
        for future in as_completed(futures):
            rows.append(future.result())
    duration_ms = round((time.perf_counter() - started) * 1000, 2)
    latencies = [row["elapsed_ms"] for row in rows]
    successes = sum(row["status"] == 200 for row in rows)
    return {
        "virtual_users": users,
        "requests": len(rows),
        "duration_ms": duration_ms,
        "successes": successes,
        "errors": len(rows) - successes,
        "success_rate": round(successes / len(rows), 4),
        "min_ms": min(latencies),
        "mean_ms": round(statistics.mean(latencies), 2),
        "p95_ms": round(sorted(latencies)[int(len(latencies) * 0.95) - 1], 2),
        "p99_ms": round(sorted(latencies)[int(len(latencies) * 0.99) - 1], 2),
        "max_ms": max(latencies),
        "by_path": {
            path: {
                "count": sum(row["path"] == path for row in rows),
                "errors": sum(row["path"] == path and row["status"] != 200 for row in rows),
            }
            for path, _ in paths
        },
    }


def run_load_profiles(tokens: dict[str, str]) -> None:
    """执行完整方案的基线、阶梯、稳态、突发及 2 小时耐久读负载。"""
    quick = os.getenv("ACCEPTANCE_QUICK_LOAD") == "1"
    factor = int(os.getenv("ACCEPTANCE_STAGE_SECONDS", "30")) if quick else 1
    stages = [
        ("基线", 5, 600 if not quick else factor),
        ("阶梯-10", 10, 600 if not quick else factor),
        ("阶梯-25", 25, 600 if not quick else factor),
        ("阶梯-50", 50, 600 if not quick else factor),
        ("阶梯-75", 75, 600 if not quick else factor),
        ("阶梯-100", 100, 600 if not quick else factor),
        ("100并发稳态", 100, 1800 if not quick else factor * 2),
    ]
    stages.extend((f"峰值突发-{index}", 100, 300 if not quick else factor) for index in range(1, 4))
    stages.append(("耐久-常态基准25", 25, 7200 if not quick else factor * 4))
    paths = [
        ("/api/courses?page=1&page_size=20", "student"),
        ("/api/questions?page=1&page_size=20", "student"),
        ("/api/search?q=acceptance&page=1&page_size=20", "student"),
        ("/api/tags?page=1&page_size=20", "student"),
        ("/api/reputation/rank?page=1&page_size=20", "student"),
        ("/api/notifications?page=1&page_size=20", "student"),
        ("/api/governance/moderation/cases?page=1&page_size=20", "admin"),
    ]
    report: dict = {
        "backend": BASE,
        "assumptions": (
            "快速档：每阶段" + str(factor) + "秒，覆盖所有负载类型但不替代正式持续时长；"
            if quick else "25 VU 常态耐久基准；只读混合业务 API；各 VU 间隔 0.8 秒；不含 Agent。"
        ),
        "stages": [],
    }
    output = ROOT / "evidence-load-phases.json"

    for name, users, duration_seconds in stages:
        deadline = time.monotonic() + duration_seconds
        barrier = threading.Barrier(users)
        lock = threading.Lock()
        rows: list[dict] = []

        def user_loop(index: int) -> None:
            cursor = index
            try:
                barrier.wait(timeout=30)
            except threading.BrokenBarrierError:
                return
            while time.monotonic() < deadline:
                path, role = paths[cursor % len(paths)]
                result = request("GET", path, tokens[role])
                with lock:
                    rows.append({"status": result["status"], "elapsed_ms": result["elapsed_ms"]})
                if result["status"] >= 500:
                    time.sleep(0.8)
                else:
                    time.sleep(0.8)
                cursor += 1

        started = time.monotonic()
        with ThreadPoolExecutor(max_workers=users) as pool:
            futures = [pool.submit(user_loop, index) for index in range(users)]
            while time.monotonic() < deadline:
                time.sleep(min(30, max(0.1, deadline - time.monotonic())))
                with lock:
                    snapshot = list(rows)
                if snapshot:
                    errors = sum(row["status"] >= 500 for row in snapshot)
                    print(f"{name}: users={users}, requests={len(snapshot)}, 5xx={errors}", flush=True)
                    if len(snapshot) >= 100 and errors / len(snapshot) > 0.05:
                        print(f"停止当前及后续负载：{name} 累计 5xx 比例超过 5%", flush=True)
                        deadline = time.monotonic()
                        break
            for future in as_completed(futures):
                future.result()

        latencies = sorted(row["elapsed_ms"] for row in rows)
        errors = sum(row["status"] >= 500 for row in rows)
        stage_result = {
            "name": name,
            "virtual_users": users,
            "planned_seconds": duration_seconds,
            "actual_seconds": round(time.monotonic() - started, 2),
            "requests": len(rows),
            "server_errors": errors,
            "success_rate": round((len(rows) - errors) / len(rows), 4) if rows else 0,
            "mean_ms": round(statistics.mean(latencies), 2) if latencies else None,
            "p95_ms": latencies[int(len(latencies) * 0.95) - 1] if latencies else None,
            "p99_ms": latencies[int(len(latencies) * 0.99) - 1] if latencies else None,
            "max_ms": latencies[-1] if latencies else None,
        }
        report["stages"].append(stage_result)
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(stage_result, ensure_ascii=False), flush=True)
        if stage_result["success_rate"] < 0.95:
            print("停止后续负载：阶段成功率低于 95%", flush=True)
            break


def main() -> None:
    tokens = {role: login(account) for role, account in ACCOUNTS.items()}
    if "--full-load" in sys.argv:
        run_load_profiles(tokens)
        return
    result = {
        "backend": BASE,
        "smoke": smoke(tokens),
        "concurrency": concurrent_read(tokens),
    }
    output = ROOT / "evidence-api-concurrency.json"
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
