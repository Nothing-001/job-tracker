"""A search API's monthly plan and the app's share of it. Searches are counted in a small file, so a restart doesn't
forget them."""

import json
from dataclasses import dataclass
from datetime import UTC, datetime

from ...config import get_settings


@dataclass(frozen=True)
class Plan:
    id: str  # counted in data/<id>-usage.json
    a_month: int  # searches the plan gives a month
    stop_at: int  # the app stops here, which leaves a few spare
    for_checks: int  # of those, the most that automatic checks use; the rest is for a button you press
    checks_a_day: int

    def spend(self, automatic: bool = True) -> int | None:
        """Count one search. Returns how many have been made this month, this one included, or None when none is left
        for this use."""
        path = get_settings().data_path / f"{self.id}-usage.json"
        now = datetime.now(UTC)
        month, day = now.strftime("%Y-%m"), now.strftime("%Y-%m-%d")
        used = auto_today = 0
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
            if saved.get("month") == month:
                used = int(saved.get("used", 0))
                if saved.get("day") == day:
                    auto_today = int(saved.get("auto_today", 0))
        except (OSError, ValueError, TypeError):
            pass
        if used >= (self.for_checks if automatic else self.stop_at):
            return None
        if automatic and auto_today >= self.checks_a_day:
            return None
        used += 1
        auto_today += 1 if automatic else 0
        try:
            path.write_text(json.dumps({"month": month, "used": used, "day": day, "auto_today": auto_today}), encoding="utf-8")
        except OSError:
            pass
        return used


JSEARCH = Plan("jsearch", a_month=200, stop_at=190, for_checks=130, checks_a_day=3)
SERPAPI = Plan("serpapi", a_month=250, stop_at=240, for_checks=240, checks_a_day=4)  # cached and failed ones are free
