"""从前向研究索引复算模拟表现。只读本地证据，不连接行情或账户。"""

import argparse
import csv
import re
from collections import Counter, defaultdict
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import NamedTuple
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[4]
LEDGER = ROOT / "data/paper-trading/kd-trading-assistant-v1/opportunities.csv"
FIELDS = "version trade_date code mode plan_at plan_ref status fill_at exit_at initial_risk net_pnl result_ref".split()
START = date(2026, 11, 28)
STATUSES = {
    "planned": "已发条件卡", "watch": "观察", "rejected": "否决", "expired": "到期未成交",
    "unknown": "待核", "open": "未平仓", "closed": "已平仓",
}


class Outcome(NamedTuple):
    mode: str
    status: str
    filled: bool
    net_r: Decimal | None


def read_time(value):
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}[ T][0-9]{2}:[0-9]{2}(:[0-9]{2})?", value):
        raise ValueError("请用北京时间 YYYY-MM-DD HH:MM[:SS]")
    return datetime.fromisoformat(value)


def money(value):
    number = Decimal(value)
    if not number.is_finite():
        raise ValueError("金额必须是有限数值")
    return number


def check_ref(value):
    path = (ROOT / value).resolve()
    if not value or Path(value).is_absolute() or not path.is_relative_to(ROOT) or not path.is_file():
        raise ValueError(f"缺少项目内的证据文件 {value!r}")


def check_row(row, now):
    if None in row or any(value is None for value in row.values()):
        raise ValueError("字段数量与表头不一致")
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]*", row["version"]):
        raise ValueError("版本须为小写字母、数字、点、横线或下划线")
    if not row["mode"] or row["mode"] != row["mode"].strip():
        raise ValueError("请填写无首尾空白的入场模式")
    if not re.fullmatch(r"[0-9]{6}\.(SH|SZ|BJ)", row["code"]):
        raise ValueError("证券代码须带交易所后缀")
    session = date.fromisoformat(row["trade_date"])
    if row["trade_date"] != session.isoformat() or session.weekday() >= 5:
        raise ValueError("计划交易日须为 YYYY-MM-DD 格式的交易日")
    plan = read_time(row["plan_at"])
    state = row["status"]
    if state not in STATUSES or not START <= plan.date() <= session or plan > now:
        raise ValueError("状态未知或建卡时间超出本助手的实际前向观察期")
    check_ref(row["plan_ref"])
    if state in {"open", "closed", "expired", "unknown"} or row["result_ref"]:
        check_ref(row["result_ref"])

    has_fill = bool(row["fill_at"])
    if state in {"open", "closed"} and not has_fill:
        raise ValueError("持仓或平仓缺少模拟成交时间")
    if has_fill:
        fill = read_time(row["fill_at"])
        if state not in {"open", "closed", "unknown"} or not plan < fill <= now or fill.date() != session:
            raise ValueError("建卡、计划交易日、状态与成交时序冲突")
        if money(row["initial_risk"]) <= 0:
            raise ValueError("成交时冻结的初始风险金额须大于零")
    elif row["initial_risk"]:
        raise ValueError("未成交行不能填写已成交仓位的风险金额")
    if state == "closed":
        exit_at = read_time(row["exit_at"])
        if exit_at > now or exit_at.date() <= session or exit_at.weekday() >= 5:
            raise ValueError("退出须已发生且在入场日之后的可卖交易日")
        return Outcome(row["mode"], state, True, money(row["net_pnl"]) / money(row["initial_risk"]))
    if row["net_pnl"] or row["exit_at"]:
        raise ValueError("仅合法平仓记录可填写最终盈亏及退出时间")
    return Outcome(row["mode"], state, has_fill, None)


def read_groups(path, now):
    groups = defaultdict(list)
    seen = set()
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        if reader.fieldnames != FIELDS:
            raise ValueError("前向索引表头与助手格式不一致")
        for row in reader:
            try:
                outcome = check_row(row, now)
                key = (row["version"], row["trade_date"], row["code"])
                if key in seen:
                    raise ValueError("同版本、同股、同日机会重复")
                seen.add(key)
                groups[row["version"]].append(outcome)
            except (ValueError, InvalidOperation) as error:
                raise ValueError(f"第 {reader.line_num} 行校验失败，{error}") from error
    return groups


def describe(rows):
    states = Counter(row.status for row in rows)
    settled = [row.net_r for row in rows if row.net_r is not None]
    fills = sum(row.filled for row in rows)
    counts = "，".join(f"{STATUSES[k]} {v}" for k, v in sorted(states.items()))
    unsettled = f"{fills-len(settled)}/{fills}" if fills else "无成交"
    prefix = f"登记 {len(rows)}（{counts}），已结算 {len(settled)}，已成交中未结 {unsettled}"
    if not settled:
        return prefix + "，净胜率与平均净R不可估计"
    wins = sum(value > 0 for value in settled)
    flat = settled.count(0)
    return (f"{prefix}，盈利 {wins}，持平 {flat}，亏损 {len(settled)-wins-flat}，"
            f"净胜率 {wins}/{len(settled)}（{wins/len(settled):.2%}），"
            f"平均净R {sum(settled)/len(settled):+.3f}，最差单笔 {min(settled):+.3f}R")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger", type=Path, default=LEDGER, help="指定同口径的 CSV 文件")
    args = parser.parse_args()
    try:
        now = datetime.now(ZoneInfo("Asia/Shanghai")).replace(tzinfo=None)
        groups = read_groups(args.ledger, now)
    except (OSError, ValueError, csv.Error) as error:
        parser.exit(2, f"无法结算：{error}\n")
    if not groups:
        print("登记 0，已结算 0，净胜率与平均净R不可估计。")
    for version, rows in sorted(groups.items()):
        print(f"{version}｜{describe(rows)}")
        for mode in sorted({row.mode for row in rows}):
            print(f"  {mode}｜{describe([row for row in rows if row.mode == mode])}")


if __name__ == "__main__":
    main()
