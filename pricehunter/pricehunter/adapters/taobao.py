"""淘宝/天猫搜索页适配器（真实网络，需要登录态）。

淘宝搜索对未登录访客基本不返回商品数据，因此必须提供 Cookie：
    export TAOBAO_COOKIE="cookie1=...; cookie2=..."
或写入 .secrets/taobao_cookie.txt

搜索页在 window.g_page_config 中内嵌 JSON，本适配器提取其中的 auctions。
若淘宝改版或触发滑块验证，会抛出 FetchError 并给出提示。
"""
from __future__ import annotations

import json
import re
import urllib.parse

from ..models import Product, now_cn
from ..utils import clean_title, parse_price, parse_sales
from .base import BaseAdapter, FetchError, NotConfigured, http_get, read_secret


def _extract_json_object(text: str, anchor: str) -> dict | None:
    """从 g_page_config = {...}; 中按括号配对提取 JSON。"""
    start = text.find(anchor)
    if start < 0:
        return None
    brace = text.find("{", start)
    if brace < 0:
        return None
    depth = 0
    in_str = False
    escape = False
    for i in range(brace, len(text)):
        ch = text[i]
        if in_str:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(text[brace : i + 1])
                except json.JSONDecodeError:
                    return None
    return None


class TaobaoAdapter(BaseAdapter):
    key = "taobao"
    label = "淘宝"

    def search(self, keyword: str, limit: int = 30) -> list[Product]:
        cookie = read_secret("TAOBAO_COOKIE", "taobao_cookie.txt")
        if not cookie:
            raise NotConfigured(
                "淘宝搜索需要登录 Cookie：请设置环境变量 TAOBAO_COOKIE 或写入 .secrets/taobao_cookie.txt"
            )

        url = "https://s.taobao.com/search?" + urllib.parse.urlencode({"q": keyword, "s": 0})
        html = http_get(
            url,
            headers={
                "Cookie": cookie,
                "Referer": "https://www.taobao.com/",
            },
        )
        config = _extract_json_object(html, "g_page_config")
        if not config:
            hint = "可能触发了滑块验证或登录态失效"
            if "punish" in html or "验证" in html:
                hint = "淘宝触发风控验证，请更新 Cookie 并降低采集频率"
            raise FetchError(f"未能解析淘宝搜索结果（{hint}）")

        try:
            auctions = config["mods"]["itemlist"]["data"]["auctions"]
        except (KeyError, TypeError):
            auctions = []

        collected_at = now_cn().isoformat(timespec="seconds")
        products: list[Product] = []
        for item in auctions[:limit]:
            price = parse_price(item.get("view_price"))
            if price <= 0:
                continue
            link = str(item.get("detail_url") or "")
            if link.startswith("//"):
                link = "https:" + link
            elif link.startswith("/"):
                link = "https://item.taobao.com" + link
            title = clean_title(item.get("raw_title") or item.get("title") or "")
            if not title:
                continue
            products.append(
                Product(
                    platform="taobao",
                    title=title,
                    price=price,
                    original_price=None,
                    sales=parse_sales(item.get("view_sales")),
                    rating=None,
                    shop=clean_title(item.get("nick") or ""),
                    url=link or "https://s.taobao.com/search?q=" + urllib.parse.quote(keyword),
                    collected_at=collected_at,
                )
            )
        if not products:
            raise FetchError("淘宝搜索结果为空，可能是关键词无结果或 Cookie 权限不足")
        return products
