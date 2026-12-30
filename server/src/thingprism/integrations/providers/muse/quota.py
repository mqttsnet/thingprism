r"""What is left on Muse, from the lines its settings show under Usage.

::

    Free plan
    Weekly limit resets on Sep 30
    1% used
    Additional tokens
    Never expires
    0% used (2B tokens left)

The site writes this in the language of the page; English and Chinese are known. The percentage of
the additional tokens is not the weekly one: which is which is told by the heading above it. The
wording and the samples in the tests follow muse2api (MIT).
"""

import re
import unicodedata
from datetime import UTC, datetime

from ..base import QuotaReading, QuotaWindow

SOURCE = "page"
NEAR = r"\d+(\.\d+)?\s*%\s*(?:used|remaining|left)|(?:已(?:使)?用|剩余|剩餘)\s*\d+(\.\d+)?\s*%"
USED = re.compile(r"(\d+(?:\.\d+)?)\s*%\s*used\b|已(?:使)?用\s*(\d+(?:\.\d+)?)\s*%", re.I)
REMAINING = re.compile(
    r"(\d+(?:\.\d+)?)\s*%\s*(?:remaining|left)\b|(?:剩余|剩餘)\s*(\d+(?:\.\d+)?)\s*%", re.I
)
RESETS = re.compile(
    r"weekly limit resets? on (.+)|每(?:星期|周|週)[^0-9]*?(\d{1,2}\s*月\s*\d{1,2}\s*日)\s*(?:重設|重置)",
    re.I,
)
EXTRA = re.compile(r"^(additional|extra)\b.*tokens?|^額外|^额外", re.I)
LEFT = re.compile(r"[（(]\s*(?:剩餘|剩余)?\s*(.+?)\s*(?:left)?\s*[)）]\s*$", re.I)
PLAN = re.compile(r"\bplan$|計劃$|计划$|方案$", re.I)
MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")


def parse_quota(lines: list[str], now: datetime) -> QuotaReading | None:
    week: int | None = None
    resets: datetime | None = None
    extra: str | None = None
    plan: str | None = None
    in_extra = False
    for raw in lines:
        line = unicodedata.normalize("NFKC", raw).strip()
        if EXTRA.search(line):
            in_extra = True
        elif PLAN.search(line) and len(line) <= 40:
            plan = line
        found = RESETS.search(line)
        if found is not None:
            resets, in_extra = _day(found.group(1) or found.group(2), now), False
        used = USED.search(line)
        rem = None if used else REMAINING.search(line)
        if used is None and rem is None:
            continue
        if in_extra:
            left = LEFT.search(line)
            extra = left.group(1)[:60] if left else None
        elif week is None:
            if used is not None:
                week = round(100 - min(100.0, float(used.group(1) or used.group(2))))
            elif rem is not None:
                week = round(min(100.0, max(0.0, float(rem.group(1) or rem.group(2)))))
    if week is None:
        return None
    windows = [QuotaWindow(kind="week", remaining=week, resets_at=resets)]
    if extra is not None:
        windows.append(QuotaWindow(kind="credits", amount=extra))
    return QuotaReading(windows=windows, source=SOURCE, observed_at=now, plan=plan)


def _day(text: str, now: datetime) -> datetime | None:
    """``Sep 30`` or ``10月30日``: the next such day. The page gives no year and no time of day."""
    chinese = re.search(r"(\d{1,2})\s*月\s*(\d{1,2})", text)
    english = re.search(r"([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2})", text)
    if chinese is not None:
        month, day = int(chinese.group(1)), int(chinese.group(2))
    elif english is not None and english.group(1).lower() in MONTHS:
        month, day = MONTHS.index(english.group(1).lower()) + 1, int(english.group(2))
    else:
        return None
    try:
        at = datetime(now.year, month, day, tzinfo=UTC)
        return at if (now - at).days < 180 else at.replace(year=now.year + 1)
    except ValueError:
        return None
