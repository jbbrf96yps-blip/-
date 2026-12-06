"""京东搜索页适配器（真实网络）。

实现思路（公开搜索页的经典链路）：
1. 请求 https://search.jd.com/Search?keyword=... 解析商品列表（sku/标题/店铺/评价数）；
2. 汇总 sku 调用价格接口 https://p.3.cn/prices/mgets 批量补全价格与划线价；
3. 统一清洗后交给下游。
搜索页对游客可见，但高频访问会触发验证码；请配置 Cookie 并保持低频。
"""
from __future__ import annotations

import json
import re
import urllib.parse

from ..models import Product, now_cn
from ..utils import clean_title, parse_price, parse_sales
from .base import BaseAdapter, FetchError, http_get, polite_sleep, read_secret

ITEM_BLOCK_RE = re.compile(r'<li[^>]*class="[^"]*gl-item[^"]*"[^>]*>(.*?)</li>', re.S | re.I)
SKU_RE = re.compile(r'data-sku="(\d+)"')
TITLE_RE = re.compile(r'<div class="p-name[^"]*"[^>]*>.*?<em[^>]*>(.*?)</em>', re.S | re.I)
SHOP_RE = re.compile(r'<div class="p-shop[^"]*".*?<a[^>]*>(.*?)</a>', re.S | re.I)
COMMENT_RE = re.compile(r'<div class="p-commit[^>]*>.*?<strong[^>]*>.*?<a[^>]*>(.*?)</a>', re.S | re.I)


def _strip_tags(text: str) -> str:
    return re.sub(r"<[^>]+>", "", text or "").strip()


class JdAdapter(BaseAdapter):
    key = "jd"
    label = "京东"

    def search(self, keyword: str, limit: int = 30) -> list[Product]:
        keyword = keyword.strip()
        cookie = read_secret("JD_COOKIE", "jd_cookie.txt")
        headers = {"Referer": "https://www.jd.com/"}
        if cookie:
            headers["Cookie"] = cookie

        url = "https://search.jd.com/Search?" + urllib.parse.urlencode(
            {"keyword": keyword, "enc": "utf-8", "page": 1}
        )
        html = http_get(url, headers=headers)
        if "验证" in html and "gl-item" not in html:
            raise FetchError("京东返回验证页面，请配置有效 JD_COOKIE 后重试（.secrets/jd_cookie.txt）")

        raw_items = []
        for block in ITEM_BLOCK_RE.findall(html):
            sku = SKU_RE.search(block)
            title = TITLE_RE.search(block)
            if not sku or not title:
                continue
            shop_m = SHOP_RE.search(block)
            comment_m = COMMENT_RE.search(block)
            raw_items.append(
                {
                    "sku": sku.group(1),
                    "title": clean_title(_strip_tags(title.group(1))),
                    "shop": clean_title(_strip_tags(shop_m.group(1))) if shop_m else "",
                    "sales": parse_sales(_strip_tags(comment_m.group(1))) if comment_m else 0,
                }
            )
            if len(raw_items) >= limit:
                break

        if not raw_items:
            raise FetchError("未能解析京东搜索结果，页面结构可能已调整或被风控拦截")

        # 搜索页价格由 JS 异步加载，使用公开价格接口批量补全
        sku_ids = [f"J_{it['sku']}" for it in raw_items]
        price_url = "https://p.3.cn/prices/mgets?" + urllib.parse.urlencode(
            {"skuIds": ",".join(sku_ids), "type": 1}
        )
        price_map: dict[str, dict] = {}
        try:
            price_raw = http_get(price_url, headers=headers, retries=1)
            for row in json.loads(price_raw):
                price_map[str(row.get("id", ""))] = row
        except Exception:  # noqa: BLE001 - 价格补全失败时保留其余字段
            price_map = {}

        collected_at = now_cn().isoformat(timespec="seconds")
        products: list[Product] = []
        for it in raw_items:
            row = price_map.get(f"J_{it['sku']}", {})
            price = parse_price(row.get("p"))
            if price <= 0:
                continue
            original = parse_price(row.get("m")) or None
            if original and original <= price:
                original = None
            products.append(
                Product(
                    platform="jd",
                    title=it["title"],
                    price=price,
                    original_price=original,
                    sales=it["sales"],
                    rating=None,
                    shop=it["shop"],
                    url=f"https://item.jd.com/{it['sku']}.html",
                    collected_at=collected_at,
                )
            )

        if not products:
            raise FetchError("京东商品价格均为空，可能被风控或缺少有效 Cookie")
        polite_sleep(0.4)
        return products
