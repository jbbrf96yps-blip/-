"""本地演示服务：静态页面 + 现场执行采集脚本的 JSON API。"""
from __future__ import annotations

import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from . import __version__
from .adapters import AdapterError
from .pipeline import run_search

WEB_DIR = Path(__file__).resolve().parent / "web"
DEFAULT_KEYWORD = "无线降噪耳机"
MIME = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
}


class Handler(BaseHTTPRequestHandler):
    server_version = f"PriceLens/{__version__}"

    # ---------- 响应工具 ----------
    def _send_json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path: Path) -> None:
        if not path.is_file():
            self._send_json({"ok": False, "error": "文件不存在"}, 404)
            return
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", MIME.get(path.suffix.lower(), "application/octet-stream"))
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _error(self, message: str, status: int = 500, hint: str = "") -> None:
        payload = {"ok": False, "error": message}
        if hint:
            payload["hint"] = hint
        self._send_json(payload, status)

    # ---------- 路由 ----------
    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        if path in ("/", "/index.html"):
            self._send_file(WEB_DIR / "index.html")
            return
        if path.startswith("/static/"):
            target = (WEB_DIR / path[len("/static/") :]).resolve()
            if WEB_DIR.resolve() not in target.parents:
                self._error("非法路径", 403)
                return
            self._send_file(target)
            return
        if path == "/api/health":
            self._send_json({"ok": True, "version": __version__})
            return
        if path in ("/api/search", "/api/demo"):
            params = parse_qs(parsed.query)
            keyword = (params.get("q") or [DEFAULT_KEYWORD])[0].strip()
            provider = "demo" if path == "/api/demo" else (params.get("provider") or ["demo"])[0]
            try:
                limit = int((params.get("limit") or ["30"])[0])
            except ValueError:
                limit = 30
            self._run(keyword, provider, limit)
            return
        self._error("页面不存在", 404)

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path != "/api/search":
            self._error("接口不存在", 404)
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(length) or b"{}")
        except (ValueError, json.JSONDecodeError):
            self._error("请求体不是合法 JSON", 400)
            return
        keyword = str(body.get("q") or body.get("keyword") or "").strip()
        provider = str(body.get("provider") or "demo")
        try:
            limit = int(body.get("limit") or 30)
        except (TypeError, ValueError):
            limit = 30
        self._run(keyword, provider, limit)

    def _run(self, keyword: str, provider: str, limit: int) -> None:
        if not keyword:
            self._error("请输入搜索关键词", 400)
            return
        if len(keyword) > 40:
            self._error("关键词过长（最多 40 个字符）", 400)
            return
        if provider not in ("demo", "jd", "taobao", "pdd", "real"):
            self._error(f"未知数据源：{provider}", 400)
            return
        try:
            payload = run_search(keyword, provider=provider, limit=limit)
            self._send_json(payload)
        except (AdapterError, ValueError) as exc:
            hint = ""
            if provider != "demo":
                hint = "真实平台需要登录态或网关配置；可切换到“演示数据”体验完整流程，详见 README。"
            self._error(str(exc), 502, hint)
        except Exception as exc:  # noqa: BLE001 - 保证接口始终返回 JSON
            self._error(f"服务内部错误：{exc}", 500)

    def log_message(self, fmt: str, *args) -> None:
        sys.stderr.write("[pricehunter] %s - %s\n" % (self.address_string(), fmt % args))


def serve(host: str = "127.0.0.1", port: int = 8787) -> None:
    httpd = ThreadingHTTPServer((host, port), Handler)
    httpd.daemon_threads = True
    shown_host = "127.0.0.1" if host in ("0.0.0.0", "::") else host
    print(f"PriceLens v{__version__} 演示服务已启动")
    print(f"  页面：http://{shown_host}:{port}")
    print(f"  接口：http://{shown_host}:{port}/api/search?q=无线降噪耳机&provider=demo")
    print("  按 Ctrl+C 停止")
    sys.stdout.flush()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止。")
    finally:
        httpd.server_close()
