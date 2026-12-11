"""Host-side thresholds for the Knight Capital Cutoff."""

import json
import os
from pathlib import Path
import tempfile


DEFAULTS = {"total": 10_000_000, "rate": 750_000, "warnTotal": 5_000_000, "warnRate": 500_000}
CODEX_DEFAULTS = {**DEFAULTS, "total": 50_000_000}
CLAUDE_DEFAULTS = {**CODEX_DEFAULTS, "rateBasis": "withoutCacheReads"}
AGENT_DEFAULTS = {"claude-code": CLAUDE_DEFAULTS, "codex": CODEX_DEFAULTS}
RAW_RATE_MULTIPLIER = 4
MAX_TOKENS = 10_000_000_000
OPTION = "@mercury-usage-cutoff"
BUDGET_START = "@mercury-usage-budget-start"
REASONS = ("total", "rate", "raw-rate", "manual")


def valid_limits(limits):
    return isinstance(limits, dict) and limits.get("rateBasis", "all") in ("all", "withoutCacheReads") and all(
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
        return self.overrides.get(role, AGENT_DEFAULTS.get(role, DEFAULTS))

    def save(self, role, limits):
        saved = {key: limits[key] for key in DEFAULTS}
        basis = limits.get("rateBasis", self.limits(role).get("rateBasis"))
        if basis:
            saved["rateBasis"] = basis
        updated = {**self.overrides, role: saved}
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

    def raw_rate_limit(self, role):
        limits = self.limits(role)
        if limits.get("rateBasis") == "withoutCacheReads":
            return min(MAX_TOKENS, limits["rate"] * RAW_RATE_MULTIPLIER)
        return None

    def rate(self, role, usage):
        readings = usage or {}
        rate = readings.get("perMinute")
        cached = readings.get("cachedPerMinute")
        if self.raw_rate_limit(role) is not None and rate is not None and cached is not None:
            return max(0, rate - cached)
        return rate

    def rate_reason(self, role, usage):
        hard = self.limits(role)["rate"]
        rate = self.rate(role, usage)
        if rate is not None and rate >= hard:
            return "rate"
        raw_limit = self.raw_rate_limit(role)
        raw = (usage or {}).get("perMinute")
        if raw_limit is not None and raw is not None and raw >= raw_limit:
            return "raw-rate"
        return None

    @staticmethod
    def allowance_used(usage, budget_start):
        total = (usage or {}).get("total")
        # Legacy resume baselines do not subtract from a rolling time window.
        return total

    def exceeded(self, role, usage, budget_start=0):
        used = self.allowance_used(usage, budget_start)
        if used is not None and used >= self.limits(role)["total"]:
            return "total"
        return self.rate_reason(role, usage)

    def meters(self, role, usage, budget_start=0):
        limits = self.limits(role)
        result = {}
        readings = (("total", self.allowance_used(usage, budget_start), "warnTotal"),
                    ("rate", self.rate(role, usage), "warnRate"))
        for key, value, warning in readings:
            level = "unknown"
            if value is not None:
                # Give the yellow range room when the operator sets it near the cutoff.
                red = min(limits[key], max((9 * limits[key] + 9) // 10, limits[warning] + 1))
                level = ("red" if value >= red else
                         "yellow" if limits[warning] and value >= limits[warning] else "green")
            result[key] = {"level": level, "value": value, "max": limits[key]}
        raw_limit = self.raw_rate_limit(role)
        if raw_limit is not None:
            result["rawRate"] = {"value": (usage or {}).get("perMinute"), "max": raw_limit}
        return result
