"""价格历史：负责快照落盘、演示历史生成与趋势序列计算。

存储结构（data/history.json）：
{
  "version": 1,
  "keywords": {
    "无线降噪耳机": {
      "Apple AirPods Pro 2": {
        "jd":     {"2026-11-23": 1429.0, ...},
        "taobao": {...},
        "pdd":    {...}
      }
    }
  }
}
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import threading
from datetime import date, timedelta
from pathlib import Path

from .models import now_cn

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = Path(os.environ.get("PRICEHUNTER_DATA", ROOT / "data"))
HISTORY_FILE = DATA_DIR / "history.json"
_lock = threading.Lock()
MAX_POINTS = 90


def _today() -> date:
    return now_cn().date()


def _load() -> dict:
    if not HISTORY_FILE.exists():
        return {"version": 1, "keywords": {}}
    try:
        data = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or "keywords" not in data:
            raise ValueError
        return data
    except Exception:  # noqa: BLE001 - 文件损坏时重建，避免工具不可用
        return {"version": 1, "keywords": {}}


def _save(data: dict) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = HISTORY_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, HISTORY_FILE)


def _seed_backwards(keyword: str, group_key: str, platform: str, price: float, days: int) -> dict:
    """以今天的价格为锚，反向生成随机游走的历史价格。"""
    seed_src = f"{keyword}|{group_key}|{platform}".encode("utf-8")
    rng = random.Random(int.from_bytes(hashlib.sha256(seed_src).digest()[:8], "big"))
    trend = rng.uniform(-0.05, 0.09)  # 过去相对今天的溢价，正值表示近期降价
    today = _today()
    points = {}
    for i in range(days, 0, -1):
        d = today - timedelta(days=i)
        wave = trend * (i / days) + rng.uniform(-0.018, 0.018)
        # 临近大促时给一个更低的“活动价”凹陷，增强趋势可读性
        if i in (2, 3):
            wave -= rng.uniform(0.0, 0.02)
        points[d.isoformat()] = round(max(price * (1 + wave), price * 0.72), 2)
    return points


def record_snapshot(keyword: str, groups: list, seed_days: int = 0) -> None:
    """记录本次采集快照；演示模式可补全历史，让趋势图有内容。"""
    if not groups:
        return
    with _lock:
        data = _load()
        kw = data.setdefault("keywords", {}).setdefault(keyword, {})
        today_key = _today().isoformat()
        for group in groups:
            slot = kw.setdefault(group.key, {})
            for offer in group.offers:
                platform = offer["platform"]
                series = slot.setdefault(platform, {})
                if seed_days > 0 and not series:
                    series.update(
                        _seed_backwards(keyword, group.key, platform, float(offer["price"]), seed_days)
                    )
                series[today_key] = round(float(offer["price"]), 2)
                if len(series) > MAX_POINTS:
                    for old in sorted(series.keys())[:-MAX_POINTS]:
                        series.pop(old, None)
        _save(data)


def get_keyword_history(keyword: str) -> dict:
    with _lock:
        data = _load()
    return data.get("keywords", {}).get(keyword, {}) or {}


def group_points(entry: dict, days: int = 14) -> list[dict]:
    """单个商品组的历史最低价序列（跨平台取当日最低）。"""
    if not entry:
        return []
    dates: set[str] = set()
    for series in entry.values():
        dates.update(series.keys())
    ordered = sorted(dates)[-days:]
    points = []
    for d in ordered:
        vals = [series[d] for series in entry.values() if d in series]
        if not vals:
            continue
        points.append(
            {
                "date": d[5:],
                "full_date": d,
                "price": round(min(vals), 2),
            }
        )
    return points


def platform_trend(entries: dict, days: int = 14) -> list[dict]:
    """各平台每日均价序列，用于多线趋势图。"""
    if not entries:
        return []
    dates: set[str] = set()
    for entry in entries.values():
        for series in entry.values():
            dates.update(series.keys())
    ordered = sorted(dates)[-days:]
    rows = []
    for d in ordered:
        row = {"date": d[5:], "full_date": d}
        for platform in ("jd", "taobao", "pdd"):
            vals = [
                entry[platform][d]
                for entry in entries.values()
                if platform in entry and d in entry[platform]
            ]
            row[platform] = round(sum(vals) / len(vals), 2) if vals else None
        rows.append(row)
    return rows
