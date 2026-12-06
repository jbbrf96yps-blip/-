"""演示数据适配器。

用确定性随机数生成接近真实分布的跨平台报价，保证：
- 同一个关键词每次运行结果一致（便于复现与截图）；
- 三个平台价格、销量、店铺评分有差异，可完整走通“清洗 → 去重聚合 → 评分 → 趋势”链路；
- 不访问外网，任何时候都能直接演示。
"""
from __future__ import annotations

import hashlib
import random
import urllib.parse

from ..models import Product, now_cn
from .base import BaseAdapter

PLATFORM_SEARCH = {
    "jd": "https://search.jd.com/Search?keyword={q}&enc=utf-8",
    "taobao": "https://s.taobao.com/search?q={q}",
    "pdd": "https://mobile.yangkeduo.com/search_result.html?search_key={q}",
}

# 预置了三个常见关键词的高仿真商品目录；其它关键词走通用生成器。
CATALOG: dict[str, list[dict]] = {
    "无线降噪耳机": [
        {"model": "Apple AirPods Pro 2", "title": "Apple AirPods Pro 2 主动降噪无线蓝牙耳机 USB-C 版",
         "brand": "Apple", "price": 1399, "sales": 52000, "rating": 4.9},
        {"model": "索尼 WH-1000XM5", "title": "索尼 WH-1000XM5 头戴式无线降噪耳机 旗舰降噪",
         "brand": "索尼", "price": 1899, "sales": 21000, "rating": 4.9},
        {"model": "华为 FreeBuds Pro 3", "title": "华为 FreeBuds Pro 3 真无线蓝牙降噪耳机 星闪连接",
         "brand": "华为", "price": 1099, "sales": 35000, "rating": 4.9},
        {"model": "三星 Galaxy Buds3 Pro", "title": "三星 Galaxy Buds3 Pro 主动降噪真无线耳机",
         "brand": "三星", "price": 1299, "sales": 12000, "rating": 4.8},
        {"model": "OPPO Enco X3", "title": "OPPO Enco X3 旗舰降噪真无线耳机 丹拿联合调音",
         "brand": "OPPO", "price": 799, "sales": 18000, "rating": 4.8},
        {"model": "小米 Buds 5 Pro", "title": "小米 Buds 5 Pro 入耳式降噪耳机 55dB 深度降噪",
         "brand": "小米", "price": 699, "sales": 45000, "rating": 4.7},
        {"model": "声阔 Liberty 4 NC", "title": "声阔 Liberty 4 NC 自适应降噪真无线耳机",
         "brand": "声阔", "price": 599, "sales": 16000, "rating": 4.8},
        {"model": "漫步者 NeoBuds Pro 2", "title": "漫步者 NeoBuds Pro 2 圈铁混合降噪耳机",
         "brand": "漫步者", "price": 549, "sales": 27000, "rating": 4.7},
        {"model": "vivo TWS 4 Hi-Fi", "title": "vivo TWS 4 Hi-Fi 版 真无线降噪耳机",
         "brand": "vivo", "price": 449, "sales": 14000, "rating": 4.7},
        {"model": "倍思 M2s Pro", "title": "倍思 M2s Pro 半入耳式主动降噪耳机 长续航",
         "brand": "倍思", "price": 299, "sales": 68000, "rating": 4.6},
    ],
    "智能手机": [
        {"model": "iPhone 16 Pro", "title": "Apple iPhone 16 Pro 256GB 原色钛金属",
         "brand": "Apple", "price": 7999, "sales": 88000, "rating": 4.9},
        {"model": "华为 Mate 70 Pro", "title": "华为 Mate 70 Pro 12GB+512GB 鸿蒙旗舰手机",
         "brand": "华为", "price": 6499, "sales": 76000, "rating": 4.9},
        {"model": "小米 15 Pro", "title": "小米 15 Pro 16GB+512GB 徕卡影像旗舰",
         "brand": "小米", "price": 5299, "sales": 92000, "rating": 4.8},
        {"model": "vivo X200 Pro", "title": "vivo X200 Pro 16GB+512GB 蔡司超级长焦",
         "brand": "vivo", "price": 5999, "sales": 41000, "rating": 4.8},
        {"model": "OPPO Find X8 Pro", "title": "OPPO Find X8 Pro 16GB+512GB 哈苏影像",
         "brand": "OPPO", "price": 6499, "sales": 38000, "rating": 4.8},
        {"model": "荣耀 Magic7 Pro", "title": "荣耀 Magic7 Pro 16GB+512GB 鹰眼相机",
         "brand": "荣耀", "price": 5699, "sales": 29000, "rating": 4.8},
        {"model": "一加 13", "title": "一加 13 16GB+512GB 高通骁龙 8 至尊版",
         "brand": "一加", "price": 4499, "sales": 33000, "rating": 4.7},
        {"model": "Redmi K80 Pro", "title": "Redmi K80 Pro 16GB+512GB 2K 屏旗舰",
         "brand": "Redmi", "price": 3699, "sales": 105000, "rating": 4.7},
    ],
    "机械键盘": [
        {"model": "罗技 G915 X", "title": "罗技 G915 X LIGHTSPEED 无线机械键盘",
         "brand": "罗技", "price": 1299, "sales": 21000, "rating": 4.8},
        {"model": "雷蛇 黑寡妇 V4", "title": "雷蛇 黑寡妇蜘蛛 V4 专业版机械键盘",
         "brand": "雷蛇", "price": 1399, "sales": 12000, "rating": 4.8},
        {"model": "樱桃 MX 8.3", "title": "CHERRY 樱桃 MX 8.3 TKL 三模机械键盘",
         "brand": "CHERRY", "price": 1899, "sales": 6000, "rating": 4.7},
        {"model": "珂芝 K75", "title": "珂芝 K75 三模热插拔机械键盘 客制化",
         "brand": "珂芝", "price": 499, "sales": 34000, "rating": 4.7},
        {"model": "狼蛛 F87 Pro", "title": "狼蛛 F87 Pro 三模机械键盘 全键热插拔",
         "brand": "狼蛛", "price": 299, "sales": 120000, "rating": 4.6},
        {"model": "迈从 Z75", "title": "迈从 Z75 铝坨坨三模机械键盘 快银轴",
         "brand": "迈从", "price": 399, "sales": 88000, "rating": 4.7},
        {"model": "达尔优 A98 Pro", "title": "达尔优 A98 Pro 三模机械键盘 天空轴 V4",
         "brand": "达尔优", "price": 599, "sales": 26000, "rating": 4.7},
        {"model": "御斧 Y98", "title": "御斧 Y98 三模机械键盘 客制化 gasket 结构",
         "brand": "御斧", "price": 699, "sales": 15000, "rating": 4.6},
    ],
}

BRANDS = ["优选", "启承", "星野", "简造", "锐行", "云栖", "致选", "元创"]
SUFFIXES = ["旗舰款", "Pro 版", "标准版", "青春版", "升级款", "家用款", "便携款", "套装版"]
SHOP_SUFFIX = {
    "jd": "京东自营旗舰店",
    "taobao": "官方旗舰店",
    "pdd": "品牌官方店",
}
PLATFORM_PRICE_RANGE = {
    "jd": (-0.005, 0.045),
    "taobao": (-0.045, 0.025),
    "pdd": (-0.13, 0.005),
}
PLATFORM_SALES_FACTOR = {
    "jd": (0.35, 0.62),
    "taobao": (0.22, 0.5),
    "pdd": (1.1, 1.9),
}
PLATFORM_RATING_DELTA = {"jd": 0.03, "taobao": -0.02, "pdd": -0.12}


def _rng(*parts: str) -> random.Random:
    seed = hashlib.sha256("|".join(parts).encode("utf-8")).digest()
    return random.Random(int.from_bytes(seed[:8], "big"))


def _round_market_price(value: float) -> float:
    if value >= 100:
        return float(int(round(value / 10.0)) * 10 - 1)
    return float(max(int(round(value)), 1))


def _catalog_for(keyword: str) -> list[dict]:
    if keyword in CATALOG:
        return CATALOG[keyword]
    found = [v for k, v in CATALOG.items() if keyword and keyword in k]
    if found:
        return found[0]
    # 通用目录：任意关键词都能生成 8 个可比较的“款式”
    rng = _rng("catalog", keyword)
    items = []
    for idx, suffix in enumerate(SUFFIXES):
        price = _round_market_price(rng.uniform(99, 2999))
        items.append(
            {
                "model": f"{keyword} {suffix}",
                "title": f"{keyword} {suffix} 2026 新款 正品保障",
                "brand": BRANDS[idx % len(BRANDS)],
                "price": price,
                "sales": int(rng.uniform(2000, 90000)),
                "rating": round(rng.uniform(4.5, 4.9), 1),
            }
        )
    return items


class DemoAdapter(BaseAdapter):
    key = "demo"
    label = "演示数据"

    def search(self, keyword: str, limit: int = 30) -> list[Product]:
        keyword = keyword.strip()
        items = _catalog_for(keyword)[: max(limit, 1)]
        collected_at = now_cn().isoformat(timespec="seconds")
        products: list[Product] = []

        for item in items:
            model = item["model"]
            base_price = float(item["price"])
            msrp = _round_market_price(base_price * 1.28)
            for platform in ("jd", "taobao", "pdd"):
                rng = _rng("offer", keyword, model, platform)
                low, high = PLATFORM_PRICE_RANGE[platform]
                price = _round_market_price(base_price * (1 + rng.uniform(low, high)))
                original = max(msrp, _round_market_price(price * 1.12))
                sales_low, sales_high = PLATFORM_SALES_FACTOR[platform]
                sales = max(int(item["sales"] * rng.uniform(sales_low, sales_high)), 36)
                rating = round(
                    min(5.0, max(4.0, item["rating"] + PLATFORM_RATING_DELTA[platform] + rng.uniform(-0.04, 0.02))),
                    1,
                )
                products.append(
                    Product(
                        platform=platform,
                        title=item["title"],
                        price=price,
                        original_price=original,
                        sales=sales,
                        rating=rating,
                        shop=f"{item['brand']}{SHOP_SUFFIX[platform]}",
                        url=PLATFORM_SEARCH[platform].format(q=urllib.parse.quote(model)),
                        model=model,
                        collected_at=collected_at,
                    )
                )
        return products
