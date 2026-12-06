"""命令行入口：搜索采集、导出、启动演示服务。"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from pathlib import Path

from . import __version__
from .adapters import AdapterError, PROVIDER_LABELS
from .pipeline import run_search
from .utils import money, pad, sales_text, truncate

ANSI = {
    "bold": "\033[1m",
    "dim": "\033[2m",
    "red": "\033[31m",
    "green": "\033[32m",
    "yellow": "\033[33m",
    "blue": "\033[34m",
    "cyan": "\033[36m",
    "reset": "\033[0m",
}


def _color_enabled(no_color: bool) -> bool:
    return not no_color and sys.stdout.isatty() and os.environ.get("NO_COLOR") is None


def _c(text: str, name: str, enabled: bool) -> str:
    if not enabled:
        return text
    return f"{ANSI[name]}{text}{ANSI['reset']}"


def _print_report(payload: dict, color: bool) -> None:
    s = payload["summary"]
    stats = payload["stats"]
    print()
    print(_c("PriceLens  ·  电商价格雷达", "bold", color), _c(f"v{__version__}", "dim", color))
    print(
        f"关键词：{_c(payload['query'], 'cyan', color)}    "
        f"数据源：{payload['provider_label']}    "
        f"耗时：{payload['elapsed_ms']} ms    "
        f"时间：{payload['generated_at_display']}"
    )
    print(
        f"原始报价 {stats['raw']} 条 → 清洗 {stats['cleaned']} 条 → "
        f"跨平台合并为 {stats['groups']} 个商品组（合并同款 {stats['duplicates_merged']} 条）"
    )
    print(
        f"最低 {_c(money(s['lowest_price']), 'green', color)}（{s['lowest_model']}）    "
        f"均价 {money(s['avg_price'])}    价差 {s['spread_pct']}%    "
        f"全网销量 {sales_text(s['total_sales'])}"
    )

    print()
    print(_c("性价比推荐", "bold", color))
    top = sorted(payload["products"], key=lambda p: p["score"], reverse=True)[:3]
    for idx, p in enumerate(top, start=1):
        badge = f"[{p['badges'][0]}]" if p["badges"] else ""
        print(
            f"  {idx}. {_c(p['model'], 'yellow' if idx == 1 else 'bold', color)}  "
            f"{_c(money(p['price']), 'green', color)}  "
            f"{p['platform_label']}  评分 {p['rating'] or '—'}  "
            f"性价比 {p['score']} 分  {badge}"
        )
        print(f"     {_c(p['reason'], 'dim', color)}")
        print(f"     {_c(p['trend']['advice'], 'dim', color)}")

    print()
    print(_c("商品横向对比（按最低价升序）", "bold", color))
    header = " ".join(
        [
            pad("排名", 5),
            pad("商品", 32),
            pad("最低价", 9, "right"),
            pad("平台", 7),
            pad("销量", 8, "right"),
            pad("评分", 5, "right"),
            pad("折扣", 6, "right"),
            pad("性价比", 7, "right"),
            pad("7日", 7, "right"),
        ]
    )
    print(_c(header, "dim", color))
    for p in payload["products"]:
        trend = p["trend"]["change_7d"]
        trend_text = "—" if trend is None else f"{trend:+.1f}%"
        line = " ".join(
            [
                pad(p["id"][1:], 5),
                pad(truncate(p["model"], 32), 32),
                pad(money(p["price"]), 9, "right"),
                pad(p["platform_label"], 7),
                pad(sales_text(p["sales"]), 8, "right"),
                pad(f"{p['rating']:.1f}" if p["rating"] else "—", 5, "right"),
                pad(f"{p['discount_pct']:.0f}%", 6, "right"),
                pad(f"{p['score']:.1f}", 7, "right"),
                pad(trend_text, 7, "right"),
            ]
        )
        print(line)
        print(_c(f"     {p['url']}", "dim", color))

    costs = "、".join(f"{k} {v} 条" for k, v in stats["platform_counts"].items())
    print()
    print(_c(f"平台分布：{costs}", "dim", color))
    warnings = stats.get("warnings") or []
    for warning in warnings:
        print(_c(f"跳过 {warning['provider']}：{warning['message']}", "yellow", color))
    print(_c(payload["note"], "dim", color))
    print()


def _export_json(payload: dict, path: str) -> None:
    target = Path(path).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"已导出 JSON：{target}")


def _export_csv(payload: dict, path: str) -> None:
    target = Path(path).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "关键词", "商品", "平台", "最低价", "原价", "折扣", "销量", "评分",
        "店铺", "链接", "性价比分", "标签", "7日变化", "购买建议",
    ]
    with target.open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh)
        writer.writerow(fields)
        for p in payload["products"]:
            trend = p["trend"]["change_7d"]
            writer.writerow(
                [
                    payload["query"],
                    p["model"],
                    p["platform_label"],
                    p["price"],
                    p["original_price"] or "",
                    f"{p['discount_pct']:.0f}%",
                    p["sales"],
                    p["rating"] or "",
                    p["shop"],
                    p["url"],
                    p["score"],
                    "/".join(p["badges"]),
                    "" if trend is None else f"{trend:+.1f}%",
                    p["trend"]["advice"],
                ]
            )
    print(f"已导出 CSV：{target}")


def _cmd_search(args: argparse.Namespace) -> int:
    try:
        payload = run_search(args.keyword, provider=args.provider, limit=args.limit)
    except (AdapterError, ValueError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        if args.provider != "demo":
            print("提示：可先使用 --provider demo 体验完整流程。", file=sys.stderr)
        return 2

    color = _color_enabled(args.no_color)
    _print_report(payload, color)
    if args.json:
        _export_json(payload, args.json)
    if args.csv:
        _export_csv(payload, args.csv)
    return 0


def _cmd_serve(args: argparse.Namespace) -> int:
    from .server import serve

    serve(host=args.host, port=args.port)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pricehunter",
        description="PriceLens — 电商商品价格自动化采集与对比工具",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command")

    search = sub.add_parser("search", help="按关键词采集并比价")
    search.add_argument("keyword", help="搜索关键词，例如：无线降噪耳机")
    search.add_argument(
        "-p", "--provider", default="demo",
        choices=["demo", "jd", "taobao", "pdd", "real"],
        help="数据源，默认 demo（演示数据）",
    )
    search.add_argument("-n", "--limit", type=int, default=30, help="最多保留的商品组数量，默认 30")
    search.add_argument("--json", metavar="PATH", help="将完整结果导出为 JSON")
    search.add_argument("--csv", metavar="PATH", help="将对比表导出为 CSV")
    search.add_argument("--no-color", action="store_true", help="关闭终端颜色")
    search.set_defaults(func=_cmd_search)

    serve = sub.add_parser("serve", help="启动本地演示网页")
    serve.add_argument("--host", default="127.0.0.1", help="监听地址，默认 127.0.0.1")
    serve.add_argument("--port", type=int, default=8787, help="监听端口，默认 8787")
    serve.set_defaults(func=_cmd_serve)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
