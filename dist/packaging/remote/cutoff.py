"""Host-side thresholds for the Knight Capital Cutoff."""

import json
import os
from pathlib import Path
import tempfile


DEFAULTS = {"total": 10_000_000, "rate": 750_000, "warnTotal": 5_000_000, "warnRate": 500_000}
METRICS = (("total", "total", "warnTotal"), ("rate", "perMinute", "warnRate"))
MAX_TOKENS = 10_000_000_000
OPTION = "@mercury-usage-cutoff"
BUDGET_START = "@mercury-usage-budget-start"
REASONS = ("total", "rate", "manual")


def valid_limits(limits):
    return isinstance(limits, dict) and all(
        type(limits.get(key)) is int and (0 if key.startswith("warn") else 1) <= limits[key] <= MAX_TOKENS
        for key in DEFAULTS
    )


class Cutoff:
    def __init__(self, path):
        self.path = Path(path)
        try:
            with self.path.open(encoding="utf-8") as handle:
                self.overrides = json.loads(handle.read(4096))
        except FileNotFoundError:
            self.overrides = {}
        if not isinstance(self.overrides, dict) or not all(map(valid_limits, self.overrides.values())):
            raise ValueError("Invalid Knight Capital Cutoff settings")

    def limits(self, role):
        return self.overrides.get(role, DEFAULTS)

    def save(self, role, limits):
        updated = {**self.overrides, role: {key: limits[key] for key in DEFAULTS}}
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.path.parent, delete=False) as handle:
            pending = Path(handle.name)
            try:
                json.dump(updated, handle)
                handle.flush()
                os.fsync(handle.fileno())
                pending.replace(self.path)
            finally:
                pending.unlink(missing_ok=True)
        self.overrides = updated

    @staticmethod
    def measurement(usage, key, budget_start):
        value = (usage or {}).get(key)
        if key == "total" and value is not None and value >= budget_start:
            return value - budget_start
        return value

    def exceeded(self, role, usage, budget_start=0):
        limits = self.limits(role)
        for key, measurement, _ in METRICS:
            value = self.measurement(usage, measurement, budget_start)
            if value is not None and value >= limits[key]:
                return key
        return None

    def meters(self, role, usage, budget_start=0):
        limits = self.limits(role)
        result = {}
        for key, measurement, warning in METRICS:
            value = self.measurement(usage, measurement, budget_start)
            level = "unknown"
            if value is not None:
                # Give the yellow range room when the operator sets it near the cutoff.
                red = min(limits[key], max((9 * limits[key] + 9) // 10, limits[warning] + 1))
                level = ("red" if value >= red else
                         "yellow" if limits[warning] and value >= limits[warning] else "green")
            result[key] = {"level": level, "value": value, "max": limits[key]}
        return result
