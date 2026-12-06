"""适配器基类与 HTTP 工具。

设计原则：
- 每个平台一个适配器，统一输出 List[Product]，下游清洗/去重/评分与平台无关。
- 真实采集只依赖标准库，带 UA、Cookie、超时、重试与限速，避免高频请求。
- 平台登录/签名不可用时抛出 NotConfigured，由上层降级并给出可操作提示。
"""
from __future__ import annotations

import gzip
import io
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

from ..models import Product

ROOT = Path(__file__).resolve().parents[2]
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)


class AdapterError(RuntimeError):
    """采集过程中的可预期错误。"""


class NotConfigured(AdapterError):
    """缺少登录态 / 代理配置，适配器无法工作。"""


class FetchError(AdapterError):
    """请求失败、被风控或页面结构变化。"""


class BaseAdapter:
    key = ""
    label = ""

    def search(self, keyword: str, limit: int = 30) -> list[Product]:
        raise NotImplementedError


def read_secret(env_name: str, file_name: str) -> str:
    """优先读环境变量，其次读项目 .secrets/ 下的文件。"""
    value = os.environ.get(env_name, "").strip()
    if value:
        return value
    path = ROOT / ".secrets" / file_name
    if path.exists():
        return path.read_text(encoding="utf-8").strip()
    return ""


def http_get(url: str, headers: dict | None = None, timeout: float = 12, retries: int = 2) -> str:
    base_headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/json,application/xhtml+xml,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.6",
        "Accept-Encoding": "gzip, deflate",
        "Connection": "close",
    }
    if headers:
        base_headers.update(headers)

    last_error: Exception | None = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers=base_headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
                if resp.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.GzipFile(fileobj=io.BytesIO(raw)).read()
                charset = resp.headers.get_content_charset() or "utf-8"
                return raw.decode(charset, errors="replace")
        except urllib.error.HTTPError as exc:
            last_error = exc
            if exc.code in (403, 429):
                # 被风控时不要继续硬刷
                break
        except Exception as exc:  # noqa: BLE001 - 网络异常统一重试
            last_error = exc
        if attempt < retries:
            time.sleep(0.8 * (attempt + 1))
    raise FetchError(f"请求失败：{last_error}") from last_error


def polite_sleep(seconds: float = 0.6) -> None:
    """真实站点请求之间的礼貌间隔。"""
    if seconds > 0:
        time.sleep(seconds)
