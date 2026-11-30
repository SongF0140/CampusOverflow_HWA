"""Run only 100-VU mixed acceptance load against the isolated sandbox."""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import time
import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import httpx
import psutil
from sqlalchemy.engine import make_url


ROOT = Path(__file__).resolve().parent
BASE = "http://127.0.0.1:8002"
PASSWORD = os.environ["ACCEPTANCE_TEST_PASSWORD"]
ACCOUNTS = [f"acceptance_student_{letter}" for letter in "abcdefgh"]
QUESTION_IDS = [1012, 1013, 1015, 1021, 1023, 1025, 1029]
STOP = asyncio.Event()


def percentile(values: list[float], percent: int) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int((percent / 100) * len(ordered)))]


def check_isolation() -> tuple[int, str]:
    import psutil

    candidates = []
    for process in psutil.process_iter(["pid", "cmdline"]):
        try:
            command = " ".join(process.info["cmdline"] or [])
            if "uvicorn" in command and "8002" in command:
                env = process.environ()
                raw = env.get("BACKEND_DATABASE_URL", "")
                if raw:
                    db = make_url(raw)
                    if (db.host, db.port, db.database) != (
                        "127.0.0.1", 3307, "campus_overflow_test"
                    ):
                        continue
                    candidates.append(process.pid)
        except (psutil.AccessDenied, psutil.NoSuchProcess, ValueError):
            continue
    if not candidates:
        raise RuntimeError("未能确认 8002 后端连接到 127.0.0.1:3307/campus_overflow_test")
    return candidates[0], "campus_overflow_test@127.0.0.1:3307"


async def sample_resources(pid: int, samples: list[dict]) -> None:
    process = psutil.Process(pid)
    process.cpu_percent(None)
    while not STOP.is_set():
        try:
            cpu = process.cpu_percent(None)
            memory = process.memory_info().rss
            threads = process.num_threads()
            docker = subprocess.run(
                ["docker", "stats", "--no-stream", "--format", "{{.CPUPerc}}|{{.MemUsage}}",
                 "campus-overflow-test-sandbox-mysql-1"],
                check=True, capture_output=True, text=True, timeout=10,
            ).stdout.strip()
            samples.append({
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "backend_cpu_percent": cpu,
                "backend_rss_bytes": memory,
                "backend_threads": threads,
                "mysql_docker_stats": docker,
            })
        except (psutil.Error, subprocess.SubprocessError, OSError) as exc:
            samples.append({"monitor_error": type(exc).__name__})
        try:
            await asyncio.wait_for(STOP.wait(), timeout=15)
        except TimeoutError:
            pass


async def run_phase(phase: str, seconds: int, pid: int) -> dict:
    counts: Counter[str] = Counter()
    latencies: list[float] = []
    errors: list[str] = []
    writes: list[dict] = []
    resources: list[dict] = []
    clients: list[httpx.AsyncClient] = []
    tokens: list[str] = []
    stopped_by_threshold = False
    async with httpx.AsyncClient(timeout=20, limits=httpx.Limits(
        max_connections=100, max_keepalive_connections=100,
    )) as login_client:
        for account in ACCOUNTS:
            response = await login_client.post(
                f"{BASE}/api/auth/login",
                json={"account": account, "password": PASSWORD},
            )
            if response.status_code != 200:
                raise RuntimeError(f"synthetic login failed ({response.status_code})")
            tokens.append(response.json()["data"]["access_token"])
    clients = [httpx.AsyncClient(
        base_url=BASE,
        headers={"Authorization": f"Bearer {tokens[i % len(tokens)]}"},
        timeout=20,
        limits=httpx.Limits(max_connections=1, max_keepalive_connections=1),
    ) for i in range(100)]
    deadline = time.monotonic() + seconds
    started_at = time.monotonic()

    async def worker(index: int, client: httpx.AsyncClient) -> None:
        nonlocal stopped_by_threshold
        cycle = 0
        while time.monotonic() < deadline and not STOP.is_set():
            question_id = QUESTION_IDS[(index + cycle) % len(QUESTION_IDS)]
            requests = [
                ("GET", "/api/courses?page=1&page_size=20", None),
                ("GET", "/api/questions?page=1&page_size=20", None),
                ("GET", "/api/search?q=acceptance&page=1&page_size=10", None),
                ("GET", f"/api/questions/{question_id}", None),
                ("GET", "/api/users/me", None),
            ]
            method, path, body = requests[cycle % len(requests)]
            if cycle > 0 and cycle % 250 == 0:
                marker = f"[ACCEPTANCE-SEED] LOAD-100-{phase}-{index}-{cycle}-{uuid.uuid4().hex[:8]}"
                method, path, body = "POST", "/api/questions", {
                    "title": marker[:100],
                    "body": f"{marker} synthetic mixed-load write",
                    "course_id": 2,
                }
            started = time.perf_counter()
            try:
                response = await client.request(method, path, json=body)
                elapsed = (time.perf_counter() - started) * 1000
                latencies.append(elapsed)
                counts[str(response.status_code)] += 1
                if not response.is_success:
                    errors.append(f"{method} {path}: {response.status_code}")
                elif method == "POST":
                    data = response.json().get("data", {})
                    writes.append({"id": data.get("id"), "title": body["title"]})
            except (httpx.HTTPError, ValueError) as exc:
                errors.append(type(exc).__name__)
                counts["network_error"] += 1
            cycle += 1
            if sum(counts.values()) >= 1000 and len(errors) / sum(counts.values()) > 0.05:
                stopped_by_threshold = True
                STOP.set()
                break
            await asyncio.sleep(0.25)

    monitor = asyncio.create_task(sample_resources(pid, resources))
    try:
        await asyncio.gather(*(worker(i, client) for i, client in enumerate(clients)))
    finally:
        elapsed_seconds = time.monotonic() - started_at
        STOP.set()
        await monitor
        await asyncio.gather(*(client.aclose() for client in clients))
        STOP.clear()
    total = sum(counts.values())
    successful = sum(int(count) for status, count in counts.items()
                     if status.isdigit() and 200 <= int(status) < 300)
    return {
        "phase": phase,
        "concurrency": 100,
        "planned_seconds": seconds,
        "actual_seconds": round(elapsed_seconds, 2),
        "requests": total,
        "successful": successful,
        "error_count": total - successful,
        "success_rate_percent": round(successful * 100 / total, 4) if total else 0,
        "statuses": dict(counts),
        "p50_ms": round(percentile(latencies, 50), 2),
        "p95_ms": round(percentile(latencies, 95), 2),
        "p99_ms": round(percentile(latencies, 99), 2),
        "max_ms": round(max(latencies, default=0), 2),
        "rps": round(total / seconds, 2) if seconds else 0,
        "write_count": len(writes),
        "write_ids": writes,
        "resource_samples": resources,
        "stop_threshold_triggered": stopped_by_threshold,
    }


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--phase", choices=["steady", "burst"], required=True)
    parser.add_argument("--round", type=int, default=0)
    parser.add_argument("--seconds", type=int, required=True)
    args = parser.parse_args()
    pid, database = check_isolation()
    result = await run_phase(args.phase if not args.round else f"{args.phase}-{args.round}", args.seconds, pid)
    result["head"] = subprocess.run(
        ["git", "rev-parse", "HEAD"], check=True, capture_output=True, text=True,
    ).stdout.strip()
    result["database"] = database
    result["backend_pid"] = pid
    result["endpoint_mix"] = ["GET /api/courses", "GET /api/questions", "GET /api/search",
                              "GET /api/questions/{id}", "GET /api/users/me",
                              "POST /api/questions (one in every 250 requests per VU)"]
    out_path = ROOT / f"evidence-load-100-mixed-{args.phase}{'-' + str(args.round) if args.round else ''}-20261128.json"
    out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({key: value for key, value in result.items()
                      if key not in ("write_ids", "resource_samples")}, ensure_ascii=False))
    if result["stop_threshold_triggered"]:
        raise SystemExit("已触发 >5% 错误率停止门槛")


if __name__ == "__main__":
    asyncio.run(main())
