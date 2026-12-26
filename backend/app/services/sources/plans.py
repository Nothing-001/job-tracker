"""A search API's monthly plan and the app's share of it. Searches are counted in a small file, so a restart doesn't
forget them."""

import calendar
import json
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from ...config import get_settings

CHECKS_A_DAY = 2  # scheduled ones; a day's searches are shared between them


@dataclass(frozen=True)
class Plan:
    id: str  # counted in data/<id>-usage.json
    a_month: int  # searches the plan gives a month
    stop_at: int  # the app stops here, which leaves a few spare
    for_checks: int  # of those, the most that automatic checks use; the rest is for a button you press
    a_check: int = 6  # the most one check makes, however many are left

    def _file(self) -> Path:
        return get_settings().data_path / f"{self.id}-usage.json"

    def _used(self, now: datetime) -> tuple[int, int]:
        """Searches made this month, and by checks today."""
        try:
            saved = json.loads(self._file().read_text(encoding="utf-8"))
            if saved.get("month") == now.strftime("%Y-%m"):
                return int(saved.get("used", 0)), int(saved.get("auto_today", 0)) if saved.get("day") == now.strftime("%Y-%m-%d") else 0
        except (OSError, ValueError, TypeError):
            pass
        return 0, 0

    def spend(self, automatic: bool = True) -> int | None:
        """Count one search. Returns how many have been made this month, this one included, or None when none is left
        for this use."""
        now = datetime.now(UTC)
        used, today = self._used(now)
        if used >= (self.for_checks if automatic else self.stop_at):
            return None
        usage = {"month": now.strftime("%Y-%m"), "used": used + 1, "day": now.strftime("%Y-%m-%d"), "auto_today": today + automatic}
        try:
            self._file().write_text(json.dumps(usage), encoding="utf-8")
        except OSError:
            pass
        return used + 1

    def searches(self) -> Iterator[int]:
        """The searches a check may make now, each counted as it's taken: its number this month. What's left for checks is
        shared over the days left in the month, so it's neither gone by the 10th nor lost at the end."""
        now = datetime.now(UTC)
        used, today = self._used(now)
        days_left = calendar.monthrange(now.year, now.month)[1] - now.day + 1
        a_day = -(-(self.for_checks - used + today) // days_left)
        for _ in range(min(self.a_check, -(-a_day // CHECKS_A_DAY), a_day - today)):
            if (n := self.spend()) is None:
                return
            yield n


JSEARCH = Plan("jsearch", a_month=200, stop_at=190, for_checks=130)
SERPAPI = Plan("serpapi", a_month=250, stop_at=240, for_checks=240)  # cached and failed ones are free
