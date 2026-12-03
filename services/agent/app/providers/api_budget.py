from __future__ import annotations

import logging
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from app.providers.api_keys import ApiKeyPool

logger = logging.getLogger(__name__)


@dataclass
class _SessionLedger:
    live_search_timestamps: deque[float] = field(default_factory=deque)
    total_api_timestamps: deque[float] = field(default_factory=deque)


class ApiBudgetGovernor:
    """
    Tracks per-session and global LLM / live-search API usage plus HTTP 429/403 cooldowns.

    Policy:
    - Default to `live_first` (live cross-platform searches enhanced with Gemini) while session
      and global API usage are within healthy bounds.
    - Automatically switch to `db_connectors` (DB + zero-LLM store connectors) whenever:
      1. The current session has used too many live-search or total LLM API calls in the sliding window,
      2. Global RPM approaches the configured ceiling, or
      3. Gemini recently returned `429 RESOURCE_EXHAUSTED` (automatic cooldown window).
    """

    def __init__(
        self,
        *,
        session_live_limit: int = 4,
        session_total_limit: int = 16,
        session_window_seconds: float = 300.0,
        global_rpm_limit: int = 10,
        rate_limit_cooldown_seconds: float = 90.0,
        connector_block_cooldown_seconds: float = 300.0,
        gemini_key_pool: ApiKeyPool | None = None,
    ):
        self._session_live_limit = max(1, session_live_limit)
        self._session_total_limit = max(2, session_total_limit)
        self._session_window_s = max(30.0, session_window_seconds)
        self._global_rpm_limit = max(2, global_rpm_limit)
        self._rate_limit_cooldown_s = max(10.0, rate_limit_cooldown_seconds)
        self._connector_block_cooldown_s = max(30.0, connector_block_cooldown_seconds)
        self._gemini_key_pool = gemini_key_pool

        self._sessions: dict[str, _SessionLedger] = {}
        self._global_calls: deque[float] = deque()
        self._provider_cooldown_until: dict[str, float] = {}
        self._connector_cooldown_until: dict[str, tuple[float, str]] = {}

    @staticmethod
    def session_key(conversation_id: str | None = None, user_id: str | None = None) -> str:
        if conversation_id and conversation_id.strip():
            return f"conv:{conversation_id.strip()}"
        if user_id and user_id.strip():
            return f"user:{user_id.strip()}"
        return "anon"

    def _prune(self, now: float, ledger: _SessionLedger | None = None) -> None:
        global_cutoff = now - 60.0
        while self._global_calls and self._global_calls[0] < global_cutoff:
            self._global_calls.popleft()
        if ledger is not None:
            sess_cutoff = now - self._session_window_s
            while ledger.live_search_timestamps and ledger.live_search_timestamps[0] < sess_cutoff:
                ledger.live_search_timestamps.popleft()
            while ledger.total_api_timestamps and ledger.total_api_timestamps[0] < sess_cutoff:
                ledger.total_api_timestamps.popleft()

    def _get_ledger(self, key: str) -> _SessionLedger:
        if len(self._sessions) > 1000:
            now = time.monotonic()
            cutoff = now - self._session_window_s
            stale = [
                k
                for k, v in self._sessions.items()
                if not v.total_api_timestamps or v.total_api_timestamps[-1] < cutoff
            ]
            for k in stale[:500]:
                self._sessions.pop(k, None)
        return self._sessions.setdefault(key, _SessionLedger())

    @property
    def effective_global_rpm_limit(self) -> int:
        pool_n = self._gemini_key_pool.total_keys if self._gemini_key_pool else 1
        return self._global_rpm_limit * max(1, pool_n)

    def is_provider_cooled_down(self, provider: str = "gemini") -> bool:
        if provider == "gemini" and self._gemini_key_pool and self._gemini_key_pool.total_keys > 0:
            if self._gemini_key_pool.has_available_key():
                return False
            return True
        until = self._provider_cooldown_until.get(provider, 0.0)
        return time.monotonic() < until

    def provider_cooldown_remaining(self, provider: str = "gemini") -> int:
        if provider == "gemini" and self._gemini_key_pool and self._gemini_key_pool.total_keys > 0:
            if self._gemini_key_pool.has_available_key():
                return 0
            return self._gemini_key_pool.soonest_recovery_seconds()
        until = self._provider_cooldown_until.get(provider, 0.0)
        return max(0, int(round(until - time.monotonic())))

    def record_rate_limit(self, provider: str = "gemini", cooldown_seconds: float | None = None) -> None:
        if provider == "gemini" and self._gemini_key_pool and self._gemini_key_pool.has_available_key():
            logger.info(
                "API budget governor: %s key rotated; healthy key(s) remain so live_first stays active.",
                provider,
            )
            return
        dur = cooldown_seconds if cooldown_seconds is not None else self._rate_limit_cooldown_s
        until = time.monotonic() + dur
        self._provider_cooldown_until[provider] = max(self._provider_cooldown_until.get(provider, 0.0), until)
        logger.warning(
            "API budget governor: %s rate-limited (429); switching live searches to DB connectors for %.0fs.",
            provider,
            dur,
        )

    def record_connector_block(self, connector_name: str, reason: str, cooldown_seconds: float | None = None) -> None:
        dur = cooldown_seconds if cooldown_seconds is not None else self._connector_block_cooldown_s
        self._connector_cooldown_until[connector_name] = (time.monotonic() + dur, reason[:160])
        logger.info("Connector '%s' placed in %.0fs cooldown (%s).", connector_name, dur, reason[:120])

    def is_connector_cooled_down(self, connector_name: str) -> bool:
        entry = self._connector_cooldown_until.get(connector_name)
        if not entry:
            return False
        if time.monotonic() >= entry[0]:
            self._connector_cooldown_until.pop(connector_name, None)
            return False
        return True

    def record_api_call(self, session_key: str = "anon", *, kind: str = "general") -> None:
        now = time.monotonic()
        ledger = self._get_ledger(session_key)
        self._prune(now, ledger)
        self._global_calls.append(now)
        ledger.total_api_timestamps.append(now)
        if kind == "live_search":
            ledger.live_search_timestamps.append(now)

    def can_use_live_gemini(self, session_key: str = "anon") -> tuple[bool, str]:
        """Decide dynamically whether to run Gemini-enhanced live search or switch to DB connectors."""
        now = time.monotonic()
        if self.is_provider_cooled_down("gemini"):
            return False, f"gemini_rate_limit_cooldown({self.provider_cooldown_remaining('gemini')}s)"
        ledger = self._get_ledger(session_key)
        self._prune(now, ledger)
        if len(ledger.live_search_timestamps) >= self._session_live_limit:
            return (
                False,
                f"session_live_budget_reached({len(ledger.live_search_timestamps)}/{self._session_live_limit})",
            )
        if len(ledger.total_api_timestamps) >= self._session_total_limit:
            return False, f"session_api_budget_reached({len(ledger.total_api_timestamps)}/{self._session_total_limit})"
        if len(self._global_calls) >= self.effective_global_rpm_limit:
            return False, f"global_rpm_limit_reached({len(self._global_calls)}/{self.effective_global_rpm_limit})"
        return True, "live_first"

    def recommended_search_mode(self, session_key: str = "anon") -> tuple[str, str]:
        """Return ('live_first' | 'db_connectors', reason)."""
        allow, reason = self.can_use_live_gemini(session_key)
        return ("live_first", reason) if allow else ("db_connectors", reason)

    @staticmethod
    def is_rate_limit_error(exc: BaseException | str) -> bool:
        msg = str(exc).upper()
        return "429" in msg or "RESOURCE_EXHAUSTED" in msg or "QUOTA" in msg or "RATE_LIMIT" in msg

    def snapshot(self, session_key: str | None = None) -> dict[str, Any]:
        now = time.monotonic()
        self._prune(now)
        mode, reason = self.recommended_search_mode(session_key or "anon")
        cooled_connectors = {
            name: {"remaining_s": max(0, int(round(until - now))), "reason": why}
            for name, (until, why) in list(self._connector_cooldown_until.items())
            if now < until
        }
        out: dict[str, Any] = {
            "recommended_mode": mode,
            "reason": reason,
            "global_calls_last_60s": len(self._global_calls),
            "global_rpm_limit": self.effective_global_rpm_limit,
            "gemini_cooldown_remaining_s": self.provider_cooldown_remaining("gemini"),
            "session_live_limit": self._session_live_limit,
            "session_total_limit": self._session_total_limit,
            "session_window_seconds": int(self._session_window_s),
            "cooled_down_connectors": cooled_connectors,
        }
        if session_key:
            ledger = self._get_ledger(session_key)
            self._prune(now, ledger)
            out["session_live_calls"] = len(ledger.live_search_timestamps)
            out["session_total_calls"] = len(ledger.total_api_timestamps)
        return out
