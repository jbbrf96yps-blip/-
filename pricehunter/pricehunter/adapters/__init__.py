"""采集适配器注册表。"""
from __future__ import annotations

from .base import AdapterError, BaseAdapter, FetchError, NotConfigured
from .demo import DemoAdapter
from .jd import JdAdapter
from .pdd import PddAdapter
from .taobao import TaobaoAdapter

ADAPTERS = {
    "demo": DemoAdapter,
    "jd": JdAdapter,
    "taobao": TaobaoAdapter,
    "pdd": PddAdapter,
}

PROVIDER_LABELS = {
    "demo": "演示数据",
    "jd": "京东实时",
    "taobao": "淘宝实时",
    "pdd": "拼多多实时",
    "real": "全部真实平台",
}


def get_adapters(provider: str) -> list[BaseAdapter]:
    if provider == "real":
        return [JdAdapter(), TaobaoAdapter(), PddAdapter()]
    cls = ADAPTERS.get(provider)
    if not cls:
        raise ValueError(f"未知数据源 provider={provider!r}，可选：demo / jd / taobao / pdd / real")
    return [cls()]


__all__ = [
    "ADAPTERS",
    "PROVIDER_LABELS",
    "AdapterError",
    "BaseAdapter",
    "FetchError",
    "NotConfigured",
    "get_adapters",
]
