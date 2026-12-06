"""领域模型与平台常量。"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Optional

CN_TZ = timezone(timedelta(hours=8))

PLATFORMS = {
    "jd": {"label": "京东", "color": "#e5484d", "short": "京东"},
    "taobao": {"label": "淘宝", "color": "#f76b15", "short": "淘宝"},
    "pdd": {"label": "拼多多", "color": "#e93d82", "short": "拼多多"},
}


def platform_label(key: str) -> str:
    return PLATFORMS.get(key, {}).get("label", key)


def now_cn() -> datetime:
    """统一使用东八区时间，避免沙箱时区漂移影响历史数据。"""
    return datetime.now(CN_TZ)


@dataclass
class Product:
    """一条商品报价（某个平台上的一个链接）。"""

    platform: str
    title: str
    price: float
    sales: int
    url: str
    shop: str = ""
    rating: Optional[float] = None
    original_price: Optional[float] = None
    model: str = ""
    collected_at: str = ""

    def to_dict(self) -> dict:
        return {
            "platform": self.platform,
            "platform_label": platform_label(self.platform),
            "title": self.title,
            "price": round(self.price, 2),
            "original_price": round(self.original_price, 2) if self.original_price else None,
            "sales": self.sales,
            "rating": round(self.rating, 1) if self.rating else None,
            "shop": self.shop,
            "url": self.url,
            "model": self.model,
            "collected_at": self.collected_at,
        }


@dataclass
class Group:
    """跨平台聚合后的“同一款商品”，包含多个平台报价。"""

    key: str
    model: str
    offers: list = field(default_factory=list)
    norm: str = ""

    @property
    def best(self) -> dict:
        return min(self.offers, key=lambda o: o["price"])

    @property
    def lowest(self) -> float:
        return self.best["price"]

    @property
    def highest(self) -> float:
        return max(o["price"] for o in self.offers)

    @property
    def total_sales(self) -> int:
        return sum(int(o.get("sales") or 0) for o in self.offers)

    @property
    def rating(self) -> Optional[float]:
        rated = [o for o in self.offers if o.get("rating")]
        if not rated:
            return None
        weight = sum(max(int(o.get("sales") or 1), 1) for o in rated)
        return round(sum(o["rating"] * max(int(o.get("sales") or 1), 1) for o in rated) / weight, 1)

    @property
    def max_discount(self) -> float:
        pcts = []
        for o in self.offers:
            op = o.get("original_price")
            if op and op > o["price"] > 0:
                pcts.append((op - o["price"]) / op * 100)
        return round(max(pcts), 1) if pcts else 0.0

    def to_dict(self) -> dict:
        return {
            "key": self.key,
            "model": self.model,
            "offers": self.offers,
            "lowest": round(self.lowest, 2),
            "highest": round(self.highest, 2),
            "total_sales": self.total_sales,
            "rating": self.rating,
            "max_discount": self.max_discount,
        }
