#!/usr/bin/env python3
"""智测平台：零依赖的 API 测试平台演示项目。"""

from __future__ import annotations

import json
import os
import re
import time
import uuid
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parent
STATIC_DIR = ROOT / "static"
STORE_FILE = ROOT / "data.json"
HOST, PORT = "127.0.0.1", 8080


def now() -> str:
    return datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S")


def default_store() -> dict[str, list[dict[str, Any]]]:
    # 这三条用例指向项目内置 mock API，克隆项目后即可马上运行。
    return {
        "cases": [
            {
                "id": "case-health-001",
                "name": "服务健康检查",
                "module": "基础服务",
                "method": "GET",
                "url": "http://127.0.0.1:8080/mock/health",
                "body": "",
                "expected_status": 200,
                "expected_body": "ok",
                "priority": "P0",
                "tags": ["冒烟", "演示"],
                "created_at": now(),
            },
            {
                "id": "case-users-002",
                "name": "获取用户列表",
                "module": "用户中心",
                "method": "GET",
                "url": "http://127.0.0.1:8080/mock/users",
                "body": "",
                "expected_status": 200,
                "expected_body": "Alice",
                "priority": "P1",
                "tags": ["回归"],
                "created_at": now(),
            },
            {
                "id": "case-login-003",
                "name": "账号密码登录",
                "module": "用户中心",
                "method": "POST",
                "url": "http://127.0.0.1:8080/mock/login",
                "body": '{"username":"intern","password":"123456"}',
                "expected_status": 200,
                "expected_body": "token",
                "priority": "P0",
                "tags": ["冒烟", "鉴权"],
                "created_at": now(),
            },
        ],
        "runs": [],
    }


def read_store() -> dict[str, list[dict[str, Any]]]:
    if not STORE_FILE.exists():
        store = default_store()
        write_store(store)
        return store
    try:
        return json.loads(STORE_FILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return default_store()


def write_store(store: dict[str, list[dict[str, Any]]]) -> None:
    temp_file = STORE_FILE.with_suffix(".tmp")
    temp_file.write_text(json.dumps(store, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temp_file, STORE_FILE)


def json_response(handler: BaseHTTPRequestHandler, status: int, payload: Any) -> None:
    raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(raw)))
    handler.end_headers()
    handler.wfile.write(raw)


def parse_body(handler: BaseHTTPRequestHandler) -> dict[str, Any]:
    length = int(handler.headers.get("Content-Length", "0"))
    raw = handler.rfile.read(length)
    if not raw:
        return {}
    try:
        data = json.loads(raw.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError("请求体必须是 JSON") from exc
    if not isinstance(data, dict):
        raise ValueError("请求体必须是对象")
    return data


def normalize_case(payload: dict[str, Any], existing: dict[str, Any] | None = None) -> dict[str, Any]:
    required = ("name", "method", "url", "expected_status")
    missing = [name for name in required if payload.get(name) in (None, "")]
    if missing:
        raise ValueError(f"缺少必填字段：{', '.join(missing)}")

    method = str(payload["method"]).upper()
    if method not in {"GET", "POST", "PUT", "PATCH", "DELETE"}:
        raise ValueError("不支持的 HTTP 方法")
    url = str(payload["url"]).strip()
    if not re.match(r"^https?://", url):
        raise ValueError("URL 必须以 http:// 或 https:// 开头")
    try:
        expected_status = int(payload["expected_status"])
    except (TypeError, ValueError) as exc:
        raise ValueError("期望状态码必须是数字") from exc
    if not 100 <= expected_status <= 599:
        raise ValueError("期望状态码范围为 100-599")

    tags = payload.get("tags", [])
    if isinstance(tags, str):
        tags = [tag.strip() for tag in tags.split(",") if tag.strip()]
    if not isinstance(tags, list):
        tags = []
    result = {
        "id": existing["id"] if existing else f"case-{uuid.uuid4().hex[:8]}",
        "name": str(payload["name"]).strip(),
        "module": str(payload.get("module", "未分类")).strip() or "未分类",
        "method": method,
        "url": url,
        "body": str(payload.get("body", "")).strip(),
        "expected_status": expected_status,
        "expected_body": str(payload.get("expected_body", "")).strip(),
        "priority": str(payload.get("priority", "P1")).upper(),
        "tags": tags,
        "created_at": existing.get("created_at", now()) if existing else now(),
    }
    if result["priority"] not in {"P0", "P1", "P2"}:
        result["priority"] = "P1"
    return result


def execute_case(case: dict[str, Any]) -> dict[str, Any]:
    started = time.perf_counter()
    headers = {"Accept": "application/json, text/plain, */*"}
    body = case.get("body", "")
    request_body = body.encode("utf-8") if body and case["method"] not in {"GET", "DELETE"} else None
    if request_body:
        headers["Content-Type"] = "application/json; charset=utf-8"
    request = Request(case["url"], data=request_body, headers=headers, method=case["method"])
    response_status: int | None = None
    response_text = ""
    error = ""
    try:
        with urlopen(request, timeout=10) as response:
            response_status = response.status
            response_text = response.read().decode("utf-8", errors="replace")
    except HTTPError as exc:
        response_status = exc.code
        response_text = exc.read().decode("utf-8", errors="replace")
    except (URLError, TimeoutError, OSError) as exc:
        error = str(exc.reason) if isinstance(exc, URLError) else str(exc)

    elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
    expected_status = case["expected_status"]
    expected_body = case.get("expected_body", "")
    status_ok = response_status == expected_status
    body_ok = not expected_body or expected_body in response_text
    if error:
        result = "ERROR"
        reason = f"请求异常：{error}"
    elif status_ok and body_ok:
        result = "PASS"
        reason = "状态码与响应断言均符合预期"
    elif not status_ok:
        result = "FAIL"
        reason = f"状态码期望 {expected_status}，实际 {response_status}"
    else:
        result = "FAIL"
        reason = f"响应中未找到断言文本：{expected_body}"
    return {
        "id": f"run-{uuid.uuid4().hex[:10]}",
        "case_id": case["id"],
        "case_name": case["name"],
        "result": result,
        "reason": reason,
        "response_status": response_status,
        "duration_ms": elapsed_ms,
        "response_preview": response_text[:500],
        "ran_at": now(),
    }


def dashboard(store: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    runs = store["runs"]
    # runs 按最新在前保存；每个用例只取第一条（即最近一次）执行结果。
    latest: dict[str, dict[str, Any]] = {}
    for run in runs:
        latest.setdefault(run["case_id"], run)
    pass_count = sum(run["result"] == "PASS" for run in latest.values())
    fail_count = sum(run["result"] in {"FAIL", "ERROR"} for run in latest.values())
    executed = len(latest)
    return {
        "case_count": len(store["cases"]),
        "executed_count": executed,
        "pass_count": pass_count,
        "fail_count": fail_count,
        "pass_rate": round(pass_count / executed * 100, 1) if executed else 0,
        "recent_runs": runs[:12],
    }


class AppHandler(BaseHTTPRequestHandler):
    server_version = "ZhiCe/1.0"

    def log_message(self, fmt: str, *args: Any) -> None:
        print(f"[{now()}] {self.address_string()} - {fmt % args}")

    def do_GET(self) -> None:
        if self.path == "/api/cases":
            return json_response(self, 200, read_store()["cases"])
        if self.path == "/api/dashboard":
            return json_response(self, 200, dashboard(read_store()))
        if self.path == "/api/runs":
            return json_response(self, 200, read_store()["runs"])
        if self.path == "/mock/health":
            return json_response(self, 200, {"status": "ok", "service": "zhice-mock", "timestamp": now()})
        if self.path == "/mock/users":
            return json_response(self, 200, {"data": [{"id": 1, "name": "Alice"}, {"id": 2, "name": "Bob"}], "total": 2})
        return self.serve_static()

    def do_POST(self) -> None:
        if self.path == "/mock/login":
            return self.mock_login()
        try:
            payload = parse_body(self)
            store = read_store()
            if self.path == "/api/cases":
                case = normalize_case(payload)
                store["cases"].append(case)
                write_store(store)
                return json_response(self, HTTPStatus.CREATED, case)
            if self.path.startswith("/api/run/"):
                case_id = self.path.rsplit("/", 1)[-1]
                case = next((item for item in store["cases"] if item["id"] == case_id), None)
                if not case:
                    return json_response(self, 404, {"error": "未找到该用例"})
                run = execute_case(case)
                store["runs"].insert(0, run)
                write_store(store)
                return json_response(self, 200, run)
        except ValueError as exc:
            return json_response(self, 400, {"error": str(exc)})
        return json_response(self, 404, {"error": "接口不存在"})

    def do_PUT(self) -> None:
        if not self.path.startswith("/api/cases/"):
            return json_response(self, 404, {"error": "接口不存在"})
        try:
            case_id = self.path.rsplit("/", 1)[-1]
            payload = parse_body(self)
            store = read_store()
            for index, current in enumerate(store["cases"]):
                if current["id"] == case_id:
                    case = normalize_case(payload, current)
                    store["cases"][index] = case
                    write_store(store)
                    return json_response(self, 200, case)
            return json_response(self, 404, {"error": "未找到该用例"})
        except ValueError as exc:
            return json_response(self, 400, {"error": str(exc)})

    def do_DELETE(self) -> None:
        if not self.path.startswith("/api/cases/"):
            return json_response(self, 404, {"error": "接口不存在"})
        case_id = self.path.rsplit("/", 1)[-1]
        store = read_store()
        before = len(store["cases"])
        store["cases"] = [item for item in store["cases"] if item["id"] != case_id]
        if len(store["cases"]) == before:
            return json_response(self, 404, {"error": "未找到该用例"})
        write_store(store)
        return json_response(self, 200, {"ok": True})

    def mock_login(self) -> None:
        try:
            payload = parse_body(self)
        except ValueError as exc:
            return json_response(self, 400, {"error": str(exc)})
        if payload.get("username") == "intern" and payload.get("password") == "123456":
            return json_response(self, 200, {"token": "demo-token-2026", "user": "intern"})
        return json_response(self, 401, {"error": "用户名或密码错误"})

    def serve_static(self) -> None:
        relative = self.path.split("?", 1)[0].lstrip("/") or "index.html"
        file_path = (STATIC_DIR / relative).resolve()
        if STATIC_DIR not in file_path.parents and file_path != STATIC_DIR:
            return json_response(self, 403, {"error": "禁止访问"})
        if not file_path.is_file():
            return json_response(self, 404, {"error": "页面不存在"})
        content_type = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "application/javascript; charset=utf-8"}.get(file_path.suffix, "application/octet-stream")
        raw = file_path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


if __name__ == "__main__":
    print("\n智测平台已启动：http://127.0.0.1:8080\n按 Ctrl+C 停止服务。\n")
    ThreadingHTTPServer((HOST, PORT), AppHandler).serve_forever()
