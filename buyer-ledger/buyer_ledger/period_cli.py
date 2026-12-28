"""CLI adapter for buyer-side Adovo period recalculation."""
from __future__ import annotations

import json
from pathlib import Path

from .period_recalculation import recalculate_period


def _load(path):
    return json.loads(Path(path).read_text(encoding="utf-8")) if path else None


def _run(args):
    result = recalculate_period(
        _load(args.current),
        previous_document=_load(args.previous),
        buyer_acceptance=_load(args.buyer_acceptance),
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


def add_parser(subparsers):
    parser = subparsers.add_parser("recalculate-period", help="买方逐笔复算 Adovo 账期版本与交付验收")
    parser.add_argument("--current", required=True, help="当前 Adovo economics bundle 或 media-spend JSON")
    parser.add_argument("--previous", default="", help="上一版 bundle；迟到退款与重新结算对照")
    parser.add_argument("--buyer-acceptance", default="", help="买方按 order_id 给出的 ACCEPTED/REJECTED/PENDING JSON")
    parser.set_defaults(func=_run)
