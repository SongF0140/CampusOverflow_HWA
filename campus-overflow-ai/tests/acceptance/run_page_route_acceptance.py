"""检查前端页面直达响应；不登录、不提交表单、不调用 Agent。"""
from __future__ import annotations

import json
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener


ROOT = Path(__file__).resolve().parent
BASE = "http://127.0.0.1:3001"
ROUTES = [
    "/",
    "/search?q=acceptance",
    "/courses",
    "/courses/2",
    "/questions/new",
    "/questions/2",
    "/questions/2/edit",
    "/tags/1",
    "/users/6",
    "/me",
    "/notifications",
    "/appeals/new",
    "/rankings",
    "/action-result",
    "/auth/login",
    "/auth/register",
    "/403",
    "/teacher",
    "/teacher/courses",
    "/teacher/courses/2",
    "/teacher/courses/2/trusted-tags",
    "/teacher/courses/2/knowledge",
    "/teacher/courses/2/experiences",
    "/teacher/courses/2/class-changes",
    "/teacher/certify",
    "/teacher/assistant",
    "/teacher/moderation",
    "/admin",
    "/admin/users",
    "/admin/courses",
    "/admin/moderation/cases",
    "/admin/moderation/appeals",
    "/admin/moderation/approvals",
    "/not-a-real-route",
]
PROTECTED = {
    "/notifications",
    "/me",
    "/questions/new",
    "/questions/2/edit",
    "/teacher",
    "/teacher/courses",
    "/teacher/courses/2",
    "/teacher/courses/2/trusted-tags",
    "/teacher/courses/2/knowledge",
    "/teacher/courses/2/experiences",
    "/teacher/courses/2/class-changes",
    "/teacher/certify",
    "/teacher/assistant",
    "/teacher/moderation",
    "/admin",
    "/admin/users",
    "/admin/courses",
    "/admin/moderation/cases",
    "/admin/moderation/appeals",
    "/admin/moderation/approvals",
    "/appeals/new",
}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        return None


def check(route: str) -> dict:
    request = Request(f"{BASE}{route}")
    started = time.perf_counter()
    try:
        with build_opener(NoRedirect).open(request, timeout=15) as response:
            status = response.status
            location = response.headers.get("Location")
    except HTTPError as error:
        status = error.code
        location = error.headers.get("Location")
    except (URLError, TimeoutError, OSError):
        status = 599
        location = None
    expected = {307, 308, 401, 403} if route in PROTECTED else {404} if route == "/not-a-real-route" else {200}
    return {
        "route": route,
        "status": status,
        "location": location,
        "expected_statuses": sorted(expected),
        "passed": status in expected,
        "elapsed_ms": round((time.perf_counter() - started) * 1000, 2),
    }


def main() -> None:
    rows = [check(route) for route in ROUTES]
    output = {"frontend": BASE, "routes": rows}
    (ROOT / "evidence-page-routes.json").write_text(
        json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    passed = sum(row["passed"] for row in rows)
    print(json.dumps({"routes": len(rows), "passed": passed, "failed": len(rows) - passed}, ensure_ascii=False))
    if passed != len(rows):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
