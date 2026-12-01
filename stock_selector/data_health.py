"""Data source health checks for daily A-share reviews."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
import os
import subprocess
from typing import Callable


@dataclass(frozen=True)
class DataSourceCheck:
    name: str
    required_for: str
    status: str
    source: str
    detail: str
    fallback: str

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


def build_daily_review_data_health(
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> dict[str, object]:
    """Check the sources needed before writing a daily market review."""
    review_date = _review_date()
    checks = [
        _run_check(
            runner=runner,
            name="腾讯指数收盘",
            required_for="指数、成交额、盘中强弱",
            command=[
                "curl",
                "-s",
                "--noproxy",
                "*",
                "--compressed",
                "https://qt.gtimg.cn/q=sh000001,sz399001,sz399006,sh000300,sh000905",
            ],
            success_marker="v_sh000001",
            source="qt.gtimg.cn",
            fallback="用同花顺/东方财富指数页人工交叉，不得用旧指数。",
        ),
        _run_check(
            runner=runner,
            name="涨停池",
            required_for="短线情绪、题材强度、连板统计",
            command=[
                "python3",
                "-c",
                (
                    "from data_sources.limit_pool_client import fetch_limit_pool; "
                    f"pool=fetch_limit_pool('zt', date='{review_date}'); "
                    "print(f'涨停池 count={pool.total} details={len(pool.rows)}')"
                ),
            ],
            success_marker="count=",
            source="data_sources.limit_pool_client/东方财富",
            fallback="若失败，使用东方财富网页人工交叉，标注为待核验。",
        ),
        _run_check(
            runner=runner,
            name="跌停池",
            required_for="风险情绪、亏钱效应",
            command=[
                "python3",
                "-c",
                (
                    "from data_sources.limit_pool_client import fetch_limit_pool; "
                    f"pool=fetch_limit_pool('dt', date='{review_date}'); "
                    "print(f'跌停池 count={pool.total} details={len(pool.rows)}')"
                ),
            ],
            success_marker="details=",
            source="data_sources.limit_pool_client/东方财富",
            fallback="若失败，检查排序参数；跌停池默认使用 zdp:asc 取明细。",
        ),
        _run_check(
            runner=runner,
            name="炸板池",
            required_for="炸板率、短线亏钱效应",
            command=[
                "python3",
                "-c",
                (
                    "from data_sources.limit_pool_client import fetch_limit_pool; "
                    f"pool=fetch_limit_pool('zb', date='{review_date}'); "
                    "print(f'炸板池 count={pool.total} details={len(pool.rows)}')"
                ),
            ],
            success_marker="count=",
            source="data_sources.limit_pool_client/东方财富",
            fallback="若失败，只写涨跌停数量，不写炸板率。",
        ),
        _run_check(
            runner=runner,
            name="行业资金流",
            required_for="板块轮动、主线资金确认",
            command=[
                "python3",
                "-c",
                (
                    "from data_sources.fund_flow_client import industry_fund_flow_health_line; "
                    "print(industry_fund_flow_health_line())"
                ),
            ],
            success_marker="stale=False",
            source="东方财富行业资金 clist / 深交所交易日历",
            fallback="回退同花顺无行情时间截面，单列口径并暂停日期资金排名。",
        ),
        _run_check(
            runner=runner,
            name="全A市场广度",
            required_for="全市场上涨/下跌家数、普涨普跌判断",
            command=[
                "python3",
                "-c",
                (
                    "from data_sources.eastmoney_breadth_client import fetch_a_share_breadth; "
                    "from data_sources.realtime_breadth_client import fetch_a_share_breadth_tencent; "
                    "\ntry:\n result=fetch_a_share_breadth().to_dict()"
                    "\nexcept Exception:\n result=fetch_a_share_breadth_tencent().to_dict()"
                    "\nprint(result)"
                ),
            ],
            success_marker="coverage_complete': True",
            source="东方财富；失败时 Tushare stk_auction + 腾讯实时行情",
            fallback="使用竞价有效股票池分批拉取腾讯实时行情；未完成覆盖时不得写全A涨跌家数。",
            timeout_seconds=60,
        ),
    ]
    return summarize_checks(checks)


def _review_date() -> str:
    explicit = os.environ.get("DAILY_REVIEW_DATE")
    if explicit:
        return explicit
    day = datetime.now()
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return day.strftime("%Y%m%d")


def summarize_checks(checks: list[DataSourceCheck]) -> dict[str, object]:
    missing = [check for check in checks if check.status == "missing"]
    degraded = [check for check in checks if check.status == "degraded"]
    if missing:
        overall = "partial"
    elif degraded:
        overall = "degraded"
    else:
        overall = "ok"
    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "overall": overall,
        "checks": [check.to_dict() for check in checks],
        "missing_required_for": [check.required_for for check in missing],
        "review_rule": (
            "Only use metrics from ok/degraded sources. If a required source is missing, "
            "state the gap and do not invent rankings or counts."
        ),
    }


def _run_check(
    *,
    runner: Callable[..., subprocess.CompletedProcess[str]],
    name: str,
    required_for: str,
    command: list[str],
    success_marker: str,
    source: str,
    fallback: str,
    timeout_seconds: int = 20,
) -> DataSourceCheck:
    try:
        result = runner(
            command,
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_seconds,
        )
    except Exception as exc:
        return DataSourceCheck(
            name=name,
            required_for=required_for,
            status="missing",
            source=source,
            detail=str(exc)[:180],
            fallback=fallback,
        )

    stdout = result.stdout or ""
    stderr = result.stderr or ""
    if result.returncode == 0 and success_marker in stdout:
        status = "ok"
        detail = _first_content_line(stdout) or "source returned expected marker"
    elif result.returncode == 0 and stdout.strip():
        status = "degraded"
        detail = _first_content_line(stdout) or "source returned data without expected marker"
    else:
        status = "missing"
        detail = (stderr.strip() or stdout.strip() or "no output")[:180]

    return DataSourceCheck(
        name=name,
        required_for=required_for,
        status=status,
        source=source,
        detail=detail,
        fallback=fallback,
    )


def _first_content_line(output: str) -> str:
    for line in output.splitlines():
        clean = line.strip()
        if clean and not clean.startswith("["):
            return clean[:180]
    return ""
