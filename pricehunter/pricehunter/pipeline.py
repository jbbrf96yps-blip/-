"""采集流水线：采集 → 清洗 → 去重聚合 → 历史快照 → 评分推荐 → 汇总。

该模块与平台、展示层完全解耦，CLI 和 Web 都调用 run_search()。
"""
from __future__ import annotations

import math
import statistics
import time

from . import history
from .adapters import PROVIDER_LABELS, AdapterError, get_adapters
from .models import Group, now_cn, platform_label
from .utils import (
    clean_title,
    clamp,
    normalize_title,
    parse_rating,
    parse_sales,
    sales_text,
    title_similarity,
)

SIMILARITY_THRESHOLD = 0.72


def _log(logs: list, step: str, detail: str, started: float, status: str = "ok") -> None:
    logs.append(
        {
            "step": step,
            "detail": detail,
            "ms": round((time.perf_counter() - started) * 1000, 1),
            "status": status,
        }
    )


def _unique_key(base: str, used: set) -> str:
    key = base or "item"
    idx = 2
    while key in used:
        key = f"{base}#{idx}"
        idx += 1
    used.add(key)
    return key


def _clean(items: list) -> tuple[list, int]:
    cleaned = []
    invalid = 0
    for item in items:
        title = clean_title(item.title)
        price = round(float(item.price or 0), 2)
        if not title or price <= 0:
            invalid += 1
            continue
        item.title = title
        item.price = price
        item.sales = parse_sales(item.sales)
        item.rating = parse_rating(item.rating)
        item.shop = clean_title(item.shop)
        if item.original_price:
            original = round(float(item.original_price), 2)
            item.original_price = original if original > price else None
        item.url = (item.url or "").strip()
        cleaned.append(item)
    return cleaned, invalid


def _dedupe_exact(items: list) -> tuple[list, int]:
    seen = set()
    unique = []
    removed = 0
    for item in items:
        key = (item.platform, normalize_title(item.title), round(item.price, 2))
        if key in seen:
            removed += 1
            continue
        seen.add(key)
        unique.append(item)
    return unique, removed


def _group(items: list) -> list[Group]:
    groups: list[Group] = []
    used_keys: set[str] = set()
    for item in items:
        model = (item.model or "").strip()
        norm = normalize_title(item.title)
        target: Group | None = None

        if model:
            for g in groups:
                if g.model and g.model.casefold() == model.casefold():
                    target = g
                    break
        if target is None and norm:
            for g in groups:
                if g.norm and title_similarity(norm, g.norm) >= SIMILARITY_THRESHOLD:
                    target = g
                    break

        if target is not None:
            target.offers.append(item.to_dict())
        else:
            base = model or norm[:48]
            groups.append(
                Group(
                    key=_unique_key(base, used_keys),
                    model=model,
                    offers=[item.to_dict()],
                    norm=norm,
                )
            )

    for group in groups:
        group.offers.sort(key=lambda o: o["price"])
        if not group.model:
            group.model = group.offers[0]["title"]
        best_price = group.offers[0]["price"]
        for offer in group.offers:
            offer["is_best"] = offer["price"] == best_price
            offer["delta_pct"] = (
                round((offer["price"] - best_price) / best_price * 100, 1) if best_price else 0.0
            )
    return groups


def _score(products: list[dict]) -> None:
    if not products:
        return
    prices = [p["price"] for p in products]
    low, high = min(prices), max(prices)
    spread = high - low
    max_sales = max(p["sales"] for p in products)
    max_discount = max(p["discount_pct"] for p in products)

    for p in products:
        price_score = (high - p["price"]) / spread if spread > 0 else 1.0
        sales_score = math.log1p(p["sales"]) / math.log1p(max_sales) if max_sales > 0 else 0.0
        rating_score = clamp(((p["rating"] or 4.5) - 4.0) / 1.0, 0.0, 1.0)
        discount_score = p["discount_pct"] / max_discount if max_discount > 0 else 0.0
        p["score"] = round(
            100 * (0.38 * price_score + 0.27 * sales_score + 0.20 * rating_score + 0.15 * discount_score),
            1,
        )


def _assign_badges(products: list[dict]) -> None:
    if not products:
        return
    for p in products:
        p["badges"] = []

    def add(target: dict, badge: str) -> None:
        if badge not in target["badges"] and len(target["badges"]) < 2:
            target["badges"].append(badge)

    add(max(products, key=lambda p: p["score"]), "性价比之王")
    add(min(products, key=lambda p: p["price"]), "全网低价")
    add(max(products, key=lambda p: p["sales"]), "销量冠军")
    rated = [p for p in products if p["rating"]]
    if rated:
        add(max(rated, key=lambda p: p["rating"]), "口碑之选")
    for p in products:
        if p["discount_pct"] >= 20:
            add(p, "大额优惠")


def _reason(product: dict) -> str:
    parts = []
    saving = product["highest"] - product["price"]
    if saving > 0.5:
        parts.append(f"较同款最高报价省 ¥{saving:.0f}")
    if product["discount_pct"] >= 5:
        parts.append(f"标价直降 {product['discount_pct']:.0f}%")
    parts.append(f"全网销量 {sales_text(product['sales'])}")
    if product["rating"]:
        parts.append(f"店铺评分 {product['rating']:.1f}")
    return " · ".join(parts[:3])


def _trend(product: dict, entries: dict) -> dict:
    points = history.group_points(entries.get(product["key"], {}), days=14)
    change_7d = None
    if len(points) >= 2:
        anchor = points[-8] if len(points) >= 8 else points[0]
        if anchor["price"] > 0:
            change_7d = round(
                (points[-1]["price"] - anchor["price"]) / anchor["price"] * 100, 1
            )
    lowest_14d = min((p["price"] for p in points), default=None)

    if not points:
        advice = "首次采集，暂无历史价格"
    elif len(points) >= 3 and lowest_14d is not None and points[-1]["price"] <= lowest_14d * 1.005:
        advice = "已处于近 14 天最低价，建议入手"
    elif len(points) < 3 or change_7d is None:
        advice = "历史样本不足，建议持续观察"
    elif change_7d <= -2:
        advice = f"近 7 天下降 {abs(change_7d):.1f}%，处于短期低位"
    elif change_7d >= 2:
        advice = f"近 7 天上涨 {change_7d:.1f}%，建议观望"
    else:
        advice = "价格平稳，可按需入手"

    return {
        "points": points,
        "change_7d": change_7d,
        "lowest_14d": lowest_14d,
        "advice": advice,
    }


def run_search(keyword: str, provider: str = "demo", limit: int = 30) -> dict:
    """执行一次完整采集，返回可直接 JSON 序列化的结果。"""
    keyword = (keyword or "").strip()
    if not keyword:
        raise ValueError("关键词不能为空")
    limit = max(1, min(int(limit or 30), 100))

    started_all = time.perf_counter()
    logs: list[dict] = []
    warnings: list[dict] = []

    step = time.perf_counter()
    adapters = get_adapters(provider)
    raw = []
    for adapter in adapters:
        sub = time.perf_counter()
        try:
            items = adapter.search(keyword, limit=limit)
            raw.extend(items)
            _log(logs, f"采集 · {adapter.label}", f"返回 {len(items)} 条报价", sub)
        except AdapterError as exc:
            warnings.append({"provider": adapter.label, "message": str(exc)})
            _log(logs, f"采集 · {adapter.label}", str(exc), sub, status="warn")

    if not raw:
        detail = "；".join(f"{w['provider']}：{w['message']}" for w in warnings) or "未获取到商品"
        raise AdapterError(f"采集失败：{detail}")

    platform_counts: dict[str, int] = {}
    for item in raw:
        platform_counts[item.platform] = platform_counts.get(item.platform, 0) + 1
    _log(
        logs,
        "采集汇总",
        f"{keyword} 共 {len(raw)} 条报价（"
        + " / ".join(f"{platform_label(k)} {v}" for k, v in platform_counts.items())
        + "）",
        step,
    )

    step = time.perf_counter()
    cleaned, invalid = _clean(raw)
    _log(logs, "清洗", f"规范化 {len(cleaned)} 条，剔除 {invalid} 条无效价格/标题", step, "warn" if invalid else "ok")

    step = time.perf_counter()
    unique, exact_dupes = _dedupe_exact(cleaned)
    groups = _group(unique)
    merged = len(unique) - len(groups)
    _log(
        logs,
        "去重聚合",
        f"{len(unique)} 条报价 → {len(groups)} 个跨平台商品组"
        f"（合并同款 {merged} 条，站内重复 {exact_dupes} 条）",
        step,
    )

    # 按最低价保留前 limit 个商品组
    groups.sort(key=lambda g: g.lowest)
    if len(groups) > limit:
        groups = groups[:limit]

    step = time.perf_counter()
    history.record_snapshot(keyword, groups, seed_days=13 if provider == "demo" else 0)
    entries = history.get_keyword_history(keyword)
    platform_series = history.platform_trend(entries, days=14)
    _log(logs, "趋势", f"写入 {sum(len(g.offers) for g in groups)} 条快照，生成 14 天价格序列", step)

    step = time.perf_counter()
    products = []
    for group in groups:
        best = group.best
        products.append(
            {
                "key": group.key,
                "title": best["title"],
                "model": group.model,
                "platform": best["platform"],
                "platform_label": platform_label(best["platform"]),
                "price": round(group.lowest, 2),
                "highest": round(group.highest, 2),
                "original_price": best.get("original_price"),
                "discount_pct": group.max_discount,
                "sales": group.total_sales,
                "rating": group.rating,
                "shop": best.get("shop", ""),
                "url": best.get("url", ""),
                "offers": group.offers,
                "score": 0.0,
                "badges": [],
            }
        )

    _score(products)
    for p in products:
        p["reason"] = _reason(p)
        p["trend"] = _trend(p, entries)
    _assign_badges(products)
    _log(logs, "评分推荐", "完成性价比打分、标签与买入时机判断", step)

    products.sort(key=lambda p: (p["price"], -p["score"]))
    for idx, p in enumerate(products, start=1):
        p["id"] = f"p{idx}"

    prices = [p["price"] for p in products]
    lowest = products[0]
    highest = max(products, key=lambda p: p["price"])
    avg_price = round(sum(prices) / len(prices), 2)
    best_value = max(products, key=lambda p: p["score"])
    listing_total = sum(len(p["offers"]) for p in products)

    stats = {
        "raw": len(raw),
        "cleaned": len(cleaned),
        "invalid": invalid,
        "exact_duplicates": exact_dupes,
        "duplicates_merged": merged,
        "groups": len(products),
        "listings": listing_total,
        "platform_counts": platform_counts,
        "warnings": warnings,
    }
    summary = {
        "lowest_price": lowest["price"],
        "lowest_model": lowest["model"],
        "highest_price": highest["price"],
        "highest_model": highest["model"],
        "avg_price": avg_price,
        "median_price": round(statistics.median(prices), 2),
        "spread_pct": round((highest["price"] - lowest["price"]) / lowest["price"] * 100, 1),
        "total_sales": sum(p["sales"] for p in products),
        "avg_discount": round(sum(p["discount_pct"] for p in products) / len(products), 1),
        "best_value_model": best_value["model"],
        "best_value_score": best_value["score"],
        "best_value_price": best_value["price"],
    }

    elapsed = round((time.perf_counter() - started_all) * 1000, 1)
    logs.append({"step": "完成", "detail": f"输出 {len(products)} 个商品组，耗时 {elapsed} ms", "ms": elapsed, "status": "ok"})

    return {
        "ok": True,
        "query": keyword,
        "provider": provider,
        "provider_label": PROVIDER_LABELS.get(provider, provider),
        "generated_at": now_cn().isoformat(timespec="seconds"),
        "generated_at_display": now_cn().strftime("%Y-%m-%d %H:%M"),
        "elapsed_ms": elapsed,
        "stats": stats,
        "summary": summary,
        "products": products,
        "platform_trend": platform_series,
        "platforms": [
            {
                "key": key,
                "label": platform_label(key),
                "count": platform_counts.get(key, 0),
            }
            for key in ("jd", "taobao", "pdd")
        ],
        "logs": logs,
        "note": (
            "演示数据由本地确定性生成器产生，用于展示采集、清洗、比价与推荐链路，不代表真实市场价格。"
            if provider == "demo"
            else "数据来自公开搜索页/授权网关，请遵守目标平台 robots 协议与服务条款，仅用于个人比价研究。"
        ),
    }
