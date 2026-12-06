"""通用小工具：数字解析、文本归一化、终端宽度。"""
from __future__ import annotations

import html
import math
import re
import unicodedata

_MARKETING_WORDS = (
    "官方旗舰店", "官方授权", "品牌直营", "京东自营", "自营", "旗舰店", "官方",
    "正品", "包邮", "新款", "全新", "国行", "顺丰", "秒杀", "限时", "直降",
    "到手价", "券后", "优惠券", "百亿补贴", "补贴", "天猫", "京东", "拼多多",
    "赠品", "送礼", "支持", "分期", "免息", "现货", "速发", "爆款", "热卖",
    "正品保障", "假一赔十", "退货包运费", "官方正品",
)


def parse_price(value) -> float:
    """'¥1,299.00' / '1299元' / 1299 -> 1299.0；无法解析返回 0。"""
    if value is None:
        return 0.0
    if isinstance(value, (int, float)):
        return float(value) if math.isfinite(float(value)) else 0.0
    text = str(value).replace(",", "").replace("，", "")
    m = re.search(r"\d+(?:\.\d+)?", text)
    if not m:
        return 0.0
    try:
        return float(m.group(0))
    except ValueError:
        return 0.0


def parse_sales(value) -> int:
    """'10万+' / '1.2万人付款' / '5000' -> 整数销量。"""
    if value is None:
        return 0
    if isinstance(value, (int, float)):
        return max(int(value), 0)
    text = str(value).replace(",", "").replace(" ", "")
    m = re.search(r"(\d+(?:\.\d+)?)\s*(万|w|W|千|k|K)?", text)
    if not m:
        return 0
    num = float(m.group(1))
    unit = m.group(2)
    if unit in ("万", "w", "W"):
        num *= 10000
    elif unit in ("千", "k", "K"):
        num *= 1000
    return max(int(num), 0)


def parse_rating(value) -> float | None:
    """解析 0-5 的店铺评分，超出范围或缺失返回 None。"""
    if value is None:
        return None
    try:
        num = float(str(value).strip())
    except (TypeError, ValueError):
        return None
    if 0 < num <= 5:
        return round(num, 1)
    if 0 < num <= 50:  # 少数平台是百分制
        return round(num / 10, 1)
    return None


def clean_title(text: str, limit: int = 120) -> str:
    text = html.unescape(str(text or ""))
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit]


def normalize_title(text: str) -> str:
    """去掉营销词/符号，用于跨平台相似度比较。"""
    text = clean_title(text).lower()
    for word in _MARKETING_WORDS:
        text = text.replace(word, " ")
    text = re.sub(r"[【】\[\]()（）<>《》\"'“”‘’·|/\\_\-—+,，。;；:：!！?？★☆~`]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def bigrams(text: str) -> set[str]:
    compact = re.sub(r"\s+", "", text)
    if len(compact) < 2:
        return {compact} if compact else set()
    return {compact[i : i + 2] for i in range(len(compact) - 1)}


def title_similarity(a: str, b: str) -> float:
    """字符二元组 Jaccard，对中文标题的容错优于编辑距离。"""
    ga, gb = bigrams(a), bigrams(b)
    if not ga or not gb:
        return 0.0
    inter = len(ga & gb)
    return 2 * inter / (len(ga) + len(gb))


def money(value: float) -> str:
    if value is None:
        return "—"
    if abs(value - round(value)) < 0.005:
        return f"¥{int(round(value)):,}"
    return f"¥{value:,.2f}"


def sales_text(value: int) -> str:
    value = int(value or 0)
    if value >= 100000000:
        return f"{value / 100000000:.1f}亿"
    if value >= 10000:
        return f"{value / 10000:.1f}万"
    return str(value)


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def display_width(text: str) -> int:
    width = 0
    for ch in str(text):
        width += 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
    return width


def truncate(text: str, width: int) -> str:
    """按终端显示宽度截断，中文算 2 列。"""
    text = str(text)
    if display_width(text) <= width:
        return text
    out, used = [], 0
    for ch in text:
        w = 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
        if used + w > width - 1:
            break
        out.append(ch)
        used += w
    return "".join(out) + "…"


def pad(text: str, width: int, align: str = "left") -> str:
    text = truncate(text, width)
    space = width - display_width(text)
    if align == "right":
        return " " * space + text
    if align == "center":
        left = space // 2
        return " " * left + text + " " * (space - left)
    return text + " " * space
