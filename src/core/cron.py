"""极小的 cron 解析器 —— 只做本项目需要的五段式：分 时 日 月 周。

为什么不引 croniter：依赖已经够多了，而这里只需要「下一个触发时刻」这一个判断，
六十行能说清的东西不值得再引一个包（也省得为 NAS 装包）。

时区处理：容器默认是 UTC，用户脑子里的「九点」是北京时间。
所以全项目统一用 `now_local()`（UTC+8 的挂钟时间，naive datetime），
任务表里的 last_run_at / next_run_at 都存这个挂钟时间，界面直接显示，不做二次换算。
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Dict, List, Optional, Set

from src import config

DOW_NAMES = ["周日", "周一", "周二", "周三", "周四", "周五", "周六"]

_FIELDS = (
    ("minute", 0, 59),
    ("hour", 0, 23),
    ("dom", 1, 31),
    ("month", 1, 12),
    ("dow", 0, 7),
)


def now_local() -> datetime:
    """当前「墙上时间」（默认 UTC+8），naive，项目的任务时间一律用它。"""
    return datetime.utcnow() + timedelta(hours=int(config.TZ_OFFSET))


def _parse_field(expr: str, lo: int, hi: int, label: str) -> Set[int]:
    expr = (expr or "").strip()
    if not expr:
        raise ValueError(f"{label}段为空")
    values: Set[int] = set()
    for part in expr.split(","):
        part = part.strip()
        if not part:
            raise ValueError(f"{label}段有空的项")
        step = 1
        if "/" in part:
            part, step_text = part.split("/", 1)
            try:
                step = int(step_text)
            except ValueError as exc:
                raise ValueError(f"{label}段步长不是数字：{step_text}") from exc
            if step <= 0:
                raise ValueError(f"{label}段步长必须大于 0")
            part = part.strip() or "*"

        if part == "*":
            start, end = lo, hi
        elif "-" in part:
            left, right = part.split("-", 1)
            try:
                start, end = int(left), int(right)
            except ValueError as exc:
                raise ValueError(f"{label}段区间不合法：{part}") from exc
        else:
            try:
                start = int(part)
            except ValueError as exc:
                raise ValueError(f"{label}段不是数字：{part}") from exc
            # "5/10" 的语义是「从 5 开始，每 10」
            end = hi if step != 1 else start

        if start < lo or end > hi:
            raise ValueError(f"{label}段超出范围 {lo}-{hi}：{part}")
        if start > end:
            raise ValueError(f"{label}段起点大于终点：{part}")
        values.update(range(start, end + 1, step))
    return values


def parse(expr: str) -> Dict[str, Set[int]]:
    """把 "0 9 * * *" 解析成各字段的取值集合。周字段里 7 归一成 0（周日）。"""
    parts = (expr or "").split()
    if len(parts) != 5:
        raise ValueError(f"cron 需要 5 段（分 时 日 月 周），收到 {len(parts)} 段：{expr!r}")
    out: Dict[str, Set[int]] = {}
    for (name, lo, hi), text in zip(_FIELDS, parts):
        out[name] = _parse_field(text, lo, hi, name)
    if 7 in out["dow"]:
        out["dow"].discard(7)
        out["dow"].add(0)
    return out


def validate(expr: str) -> tuple[bool, str]:
    try:
        parse(expr)
        return True, ""
    except ValueError as exc:
        return False, str(exc)


def _day_match(dt: datetime, fields: Dict[str, Set[int]], parts: List[str]) -> bool:
    if dt.month not in fields["month"]:
        return False
    dom_restricted = parts[2] != "*"
    dow_restricted = parts[4] != "*"
    dom_ok = dt.day in fields["dom"]
    dow_ok = (dt.weekday() + 1) % 7 in fields["dow"]  # python: 周一=0 → 周日=0
    if dom_restricted and dow_restricted:
        return dom_ok or dow_ok  # 标准 cron 语义：两边都限定时取「或」
    return dom_ok and dow_ok


def next_run(expr: str, after: Optional[datetime] = None) -> Optional[datetime]:
    """下一次触发时刻（严格晚于 after）。400 天内找不到就返回 None。"""
    fields = parse(expr)
    parts = expr.split()
    dt = ((after or now_local()).replace(second=0, microsecond=0) + timedelta(minutes=1))
    limit = dt + timedelta(days=400)
    while dt < limit:
        if not _day_match(dt, fields, parts):
            dt = (dt + timedelta(days=1)).replace(hour=0, minute=0)
            continue
        if dt.hour not in fields["hour"]:
            dt = (dt + timedelta(hours=1)).replace(minute=0)
            continue
        if dt.minute not in fields["minute"]:
            dt += timedelta(minutes=1)
            continue
        return dt
    return None


def describe(expr: str) -> str:
    """翻成人话：能认出来的就说「每天 09:00」，认不出就原样返回。"""
    parts = (expr or "").split()
    if len(parts) != 5:
        return expr or "—"
    minute, hour, dom, month, dow = parts

    def _t(m: str, h: str) -> str:
        return f"{int(h):02d}:{int(m):02d}"

    if minute.isdigit() and hour.isdigit():
        stamp = _t(minute, hour)
        if dom == "*" and month == "*" and dow == "*":
            return f"每天 {stamp}"
        if dom == "*" and month == "*":
            try:
                days = sorted(parse(expr)["dow"], key=lambda d: (d + 6) % 7)
                return f"每{'、'.join(DOW_NAMES[d] for d in days)} {stamp}"
            except ValueError:
                return f"cron {expr}"
        if month == "*" and dow == "*":
            return f"每月 {dom} 日 {stamp}"
        return f"cron {expr}"

    if minute.isdigit() and hour.startswith("*/") and hour[2:].isdigit():
        step = int(hour[2:])
        if int(minute) == 0:
            return f"每 {step} 小时整点"
        return f"每 {step} 小时的 :{int(minute):02d}"
    if hour == "*" and minute.startswith("*/") and minute[2:].isdigit():
        return f"每 {int(minute[2:])} 分钟"
    return f"cron {expr}"


# ---------------------------------------------------------------- 常用调度生成


def every_day(hhmm: str) -> str:
    hour, minute = _split_hhmm(hhmm)
    return f"{minute} {hour} * * *"


def every_hours(step: int, minute: int = 0) -> str:
    step = max(1, min(23, int(step)))
    minute = max(0, min(59, int(minute)))
    return f"{minute} */{step} * * *"


def every_week(day: int, hhmm: str) -> str:
    hour, minute = _split_hhmm(hhmm)
    day = max(0, min(6, int(day)))
    return f"{minute} {hour} * * {day}"


def _split_hhmm(text: str) -> tuple[int, int]:
    raw = (text or "09:00").strip()
    if ":" not in raw:
        raw = f"{raw}:00"
    hour_text, minute_text = raw.split(":", 1)
    hour = max(0, min(23, int(hour_text or 0)))
    minute = max(0, min(59, int(minute_text or 0)))
    return hour, minute


def humanize_delta(target: Optional[datetime], base: Optional[datetime] = None) -> str:
    """「3 小时前」「12 分钟后」这类相对时间，界面用。"""
    if not target:
        return "—"
    base = base or now_local()
    seconds = (target - base).total_seconds()
    future = seconds >= 0
    seconds = abs(seconds)
    if seconds < 60:
        text = "刚刚" if not future else "1 分钟内"
        return text if not future else text
    if seconds < 3600:
        value, unit = int(seconds // 60), "分钟"
    elif seconds < 86400:
        value, unit = int(seconds // 3600), "小时"
    else:
        value, unit = int(seconds // 86400), "天"
    return f"{value} {unit}{'后' if future else '前'}"
