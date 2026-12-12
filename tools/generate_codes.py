#!/usr/bin/env python3
"""Batch generator for LumaBox Pro redemption codes.

Usage examples:
  python3 tools/generate_codes.py --plan month --count 10
  python3 tools/generate_codes.py --plan year --count 5 --out codes_year.txt
  python3 tools/generate_codes.py --plan lifetime --count 3
  python3 tools/generate_codes.py --days 7 --count 20   # 7-day trial codes
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from acan_studio.core.redeem import PLAN_PRESETS, describe_days, generate_redeem_code


def main() -> int:
    parser = argparse.ArgumentParser(description="生成光匣 LumaBox Pro 会员兑换码")
    parser.add_argument(
        "--plan",
        choices=list(PLAN_PRESETS.keys()),
        default="month",
        help="套餐类型：month(30天) / quarter(90天) / year(365天) / lifetime(永久)",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=None,
        help="自定义天数（0 表示永久），设置后会覆盖 --plan",
    )
    parser.add_argument("--count", type=int, default=5, help="生成数量（默认 5）")
    parser.add_argument("--out", type=str, default="", help="可选：导出到 txt/csv 文件路径")
    parser.add_argument("--secret", type=str, default=None, help="可选：自定义签名密钥")
    args = parser.parse_args()

    days = args.days if args.days is not None else PLAN_PRESETS[args.plan][0]
    label = describe_days(days)
    codes = [generate_redeem_code(days=days, secret=args.secret) for _ in range(max(1, args.count))]

    print(f"=== LumaBox {label} 兑换码（共 {len(codes)} 个）===")
    for code in codes:
        print(code)

    if args.out:
        out_path = Path(args.out).expanduser().resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text("\n".join(codes) + "\n", encoding="utf-8")
        print(f"\n已导出至：{out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
