"""拼多多适配器。

拼多多 Web/App 搜索接口依赖 anti_content 风控签名与设备参数，无法用纯 HTTP
稳定复现。工程上通常自建合规的数据网关，本适配器读取该网关返回的结构化 JSON：

    export PDD_API_URL="https://your-gateway.example.com/pdd/search"
    export PDD_API_TOKEN="..."   # 可选

网关需接受 ?q=关键词&limit=30，返回以下任一结构：
    {"items": [{"title": "...", "price": 99, "sales": 1200, "shop": "...",
                "url": "...", "rating": 4.8, "original_price": 129}]}
    [{"title": "...", ...}]
"""
from __future__ import annotations

import json
import urllib.parse

from ..models import Product, now_cn
from ..utils import clean_title, parse_price, parse_rating, parse_sales
from .base import BaseAdapter, FetchError, NotConfigured, http_get, read_secret


class PddAdapter(BaseAdapter):
    key = "pdd"
    label = "拼多多"

    def search(self, keyword: str, limit: int = 30) -> list[Product]:
        api = read_secret("PDD_API_URL", "pdd_api_url.txt")
        if not api:
            raise NotConfigured(
                "拼多多搜索需要 anti_content 签名，请配置合规数据网关 PDD_API_URL，"
                "或使用演示数据 provider=demo"
            )
        token = read_secret("PDD_API_TOKEN", "pdd_api_token.txt")
        url = api + ("&" if "?" in api else "?") + urllib.parse.urlencode(
            {"q": keyword, "limit": limit}
        )
        headers = {"Accept": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        raw = http_get(url, headers=headers)

        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise FetchError("拼多多网关返回的不是合法 JSON") from exc
        items = payload.get("items") if isinstance(payload, dict) else payload
        if not isinstance(items, list):
            raise FetchError("拼多多网关返回结构不符合约定（缺少 items 数组）")

        collected_at = now_cn().isoformat(timespec="seconds")
        products: list[Product] = []
        for item in items[:limit]:
            if not isinstance(item, dict):
                continue
            price = parse_price(item.get("price"))
            title = clean_title(item.get("title") or item.get("goods_name") or "")
            if price <= 0 or not title:
                continue
            original = parse_price(item.get("original_price")) or None
            if original and original <= price:
                original = None
            products.append(
                Product(
                    platform="pdd",
                    title=title,
                    price=price,
                    original_price=original,
                    sales=parse_sales(item.get("sales")),
                    rating=parse_rating(item.get("rating")),
                    shop=clean_title(item.get("shop") or item.get("mall_name") or ""),
                    url=str(item.get("url") or item.get("link") or "https://mobile.yangkeduo.com/"),
                    collected_at=collected_at,
                )
            )
        if not products:
            raise FetchError("拼多多网关返回的商品数据为空")
        return products
