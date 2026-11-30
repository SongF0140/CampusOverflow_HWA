"""Measure a low-concurrency baseline and post-burst recovery in the sandbox."""
from __future__ import annotations

import argparse
import asyncio
import os
import json
import subprocess
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import httpx
import psutil
from sqlalchemy.engine import make_url

BASE = "http://127.0.0.1:8002"
PASSWORD = os.environ["ACCEPTANCE_TEST_PASSWORD"]
ACCOUNTS = [f"acceptance_student_{letter}" for letter in "abcdefgh"]
QUESTION_IDS = [1012, 1013, 1015, 1021, 1023, 1025, 1029]
ROOT = Path(__file__).resolve().parent


def percentile(values: list[float], percent: int) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(percent / 100 * len(ordered)))]


def check_isolation() -> tuple[int, str]:
    for process in psutil.process_iter(["pid", "cmdline"]):
        try:
            command = " ".join(process.info["cmdline"] or [])
            if "uvicorn" not in command or "8002" not in command:
                continue
            env = process.environ()
            raw = env.get("BACKEND_DATABASE_URL", "")
            if raw:
                db = make_url(raw)
                if (db.host, db.port, db.database) == (
                    "127.0.0.1", 3307, "campus_overflow_test"
                ):
                    return process.pid, "campus_overflow_test@127.0.0.1:3307"
        except (psutil.AccessDenied, psutil.NoSuchProcess, ValueError):
            continue
    raise RuntimeError("未能确认 8002 后端连接到隔离测试库")


async def run_phase(name: str, seconds: int, tokens: list[str]) -> dict:
    counts: Counter[str] = Counter()
    latencies: list[float] = []
    stop_at = time.monotonic() + seconds

    async def worker(index: int) -> None:
        headers = {"Authorization": f"Bearer {tokens[index % len(tokens)]}"}
        limits = httpx.Limits(max_connections=1, max_keepalive_connections=1)
        async with httpx.AsyncClient(base_url=BASE, headers=headers, timeout=20,
                                     limits=limits) as client:
            cycle = 0
            while time.monotonic() < stop_at:
                question_id = QUESTION_IDS[(index + cycle) % len(QUESTION_IDS)]
                path = [
                    "/api/courses?page=1&page_size=20",
                    "/api/questions?page=1&page_size=20",
                    "/api/search?q=acceptance&page=1&page_size=10",
                    f"/api/questions/{question_id}",
                    "/api/users/me",
                ][cycle % 5]
                started = time.perf_counter()
                try:
                    response = await client.get(path)
                    latencies.append((time.perf_counter() - started) * 1000)
                    counts[str(response.status_code)] += 1
                except httpx.HTTPError as exc:
                    counts[type(exc).__name__] += 1
                cycle += 1
                await asyncio.sleep(0.25)

    started_at = time.monotonic()
    await asyncio.gather(*(worker(index) for index in range(10)))
    total = sum(counts.values())
    success = sum(value for status, value in counts.items()
                  if status.isdigit() and 200 <= int(status) < 300)
    return {
        "phase": name,
        "concurrency": 10,
        "planned_seconds": seconds,
        "actual_seconds": round(time.monotonic() - started_at, 2),
        "requests": total,
        "successful": success,
        "error_count": total - success,
        "success_rate_percent": round(success * 100 / total, 4) if total else 0,
        "statuses": dict(counts),
        "p50_ms": round(percentile(latencies, 50), 2),
        "p95_ms": round(percentile(latencies, 95), 2),
        "p99_ms": round(percentile(latencies, 99), 2),
        "max_ms": round(max(latencies, default=0), 2),
    }


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline-seconds", type=int, default=30)
    parser.add_argument("--recovery-seconds", type=int, default=60)
    args = parser.parse_args()
    pid, database = check_isolation()
    async with httpx.AsyncClient(base_url=BASE, timeout=20) as client:
        tokens = []
        for account in ACCOUNTS:
            response = await client.post("/api/auth/login",
                                         json={"account": account,
                                               "password": PASSWORD})
            response.raise_for_status()
            tokens.append(response.json()["data"]["access_token"])
    baseline = await run_phase("pre-burst-baseline", args.baseline_seconds, tokens)
    recovery = await run_phase("post-burst-recovery", args.recovery_seconds, tokens)
    result = {
        "head": subprocess.run(["git", "rev-parse", "HEAD"], check=True,
                                capture_output=True, text=True).stdout.strip(),
        "database": database,
        "backend_pid": pid,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "baseline": baseline,
        "recovery": recovery,
        "criteria": {
            "recovery_window_seconds": 300,
            "success_rate_min_percent": 99,
            "latency_comparison": "recovery p95/p99 no more than 2x baseline",
        },
    }
    output = ROOT / "evidence-load007-recovery-pr14-20261129.json"
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
