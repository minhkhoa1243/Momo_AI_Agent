from __future__ import annotations

import logging
import os
import re
import threading
import time
from collections.abc import Sequence
from typing import Any

logger = logging.getLogger(__name__)

_SPLIT_RE = re.compile(r"[\s,;]+")
_PLACEHOLDER_KEY_RE = re.compile(
    r"^(?:aq\.your\w*|sk-\.{2,}|gsk_\.{2,}|csk-\.{2,}|sk-or-v1-\.{2,}|"
    r"github_pat_\.{2,}|hf_\.{2,}|serper_key_\d+|your[_-].*|change[_-]?me|\.{3,}|<.+>)$",
    re.IGNORECASE,
)


def is_placeholder_api_key(key: str) -> bool:
    cleaned = (key or "").strip()
    if not cleaned:
        return True
    return bool(_PLACEHOLDER_KEY_RE.match(cleaned))


def parse_api_keys(
    *raw_values: str | Sequence[str] | None,
    env_prefixes: Sequence[str] = (),
    max_numbered: int = 10,
) -> list[str]:
    """
    Collect and deduplicate API keys from:
    - direct string values (single key OR comma/semicolon/newline-separated list),
    - explicit sequences of keys, and
    - numbered environment variables (e.g. `GEMINI_API_KEY_2` .. `GEMINI_API_KEY_10`).
    Order is preserved; empty and copy-pasted example placeholders (e.g. `AIzaKey1`) are ignored.
    """
    ordered: list[str] = []
    seen: set[str] = set()

    def _add_raw(val: str | Sequence[str] | None) -> None:
        if not val:
            return
        if isinstance(val, str):
            parts = _SPLIT_RE.split(val.strip())
        else:
            parts = [str(x).strip() for x in val if x]
        for part in parts:
            cleaned = part.strip().strip('"').strip("'")
            if cleaned and not is_placeholder_api_key(cleaned) and cleaned not in seen:
                seen.add(cleaned)
                ordered.append(cleaned)

    for v in raw_values:
        _add_raw(v)

    for prefix in env_prefixes:
        if not prefix:
            continue
        for idx in range(1, max_numbered + 1):
            _add_raw(os.environ.get(f"{prefix}_{idx}"))

    return ordered


def is_vertex_express_key(api_key: str) -> bool:
    """Google Vertex AI Express Mode (and newer AI Studio) API keys begin with `AQ.`."""
    return (api_key or "").strip().startswith("AQ.")


def should_retry_aq_in_ai_studio(api_key: str, exc: BaseException | str) -> bool:
    """
    Google AI Studio now also issues `AQ.` keys alongside Vertex AI Express Mode.
    When an `AQ.` key sent to `vertexai=True` fails with a Vertex-API-disabled / 403 error,
    retrying that same key on Google AI Studio (`vertexai=False`) makes it work automatically!
    Skip retry when the error explicitly indicates a Vertex paid-billing/region restriction.
    """
    if not is_vertex_express_key(api_key):
        return False
    msg = str(exc).upper()
    if "ELIGIBLE PAID BILLING" in msg:
        return False
    return any(
        tok in msg
        for tok in (
            "AIPLATFORM.GOOGLEAPIS.COM",
            "AGENT PLATFORM API",
            "PERMISSION_DENIED",
            "API_KEY_SERVICE_BLOCKED",
            "403",
        )
    )


def build_gemini_client(api_key: str, *, vertexai: bool | None = None) -> Any:
    """
    Construct a `google.genai.Client` supporting BOTH:
    - Google AI Studio / Gemini Developer API (`vertexai=False`), which accepts `AIza...` AND newer `AQ....` keys
    - Google Vertex AI Express Mode (`vertexai=True`), which accepts GCP Vertex `AQ....` keys.
    When `vertexai` is None, defaults to `True` for `AQ.` keys and `False` for `AIza...` keys;
    callers automatically retry `AQ.` keys on the opposite mode when 403/402 indicates the other endpoint.
    """
    from google import genai

    key = (api_key or "").strip()
    use_vertex = is_vertex_express_key(key) if vertexai is None else bool(vertexai)
    if use_vertex:
        return genai.Client(vertexai=True, api_key=key)
    return genai.Client(vertexai=False, api_key=key)


class ApiKeyPool:
    """
    Thread-safe rotating API key pool with automatic per-key cooldown on:
    - HTTP 429 / RESOURCE_EXHAUSTED / quota exhaustion (rate_limit_cooldown_seconds, default 90s)
    - Timeouts / network hangs / 5xx overload (timeout_cooldown_seconds, default 35s)
    - HTTP 401 / 403 / invalid key (auth_cooldown_seconds, default 600s)

    Never logs or returns raw key material in telemetry snapshots.
    """

    def __init__(
        self,
        provider: str,
        keys: Sequence[str],
        *,
        rate_limit_cooldown_seconds: float = 90.0,
        timeout_cooldown_seconds: float = 35.0,
        auth_cooldown_seconds: float = 600.0,
    ):
        self.provider = provider
        self._keys: list[str] = parse_api_keys(keys)
        self._rate_limit_cd = max(10.0, float(rate_limit_cooldown_seconds))
        self._timeout_cd = max(5.0, float(timeout_cooldown_seconds))
        self._auth_cd = max(30.0, float(auth_cooldown_seconds))
        self._lock = threading.Lock()
        self._cursor = 0
        # key -> (cooldown_until_monotonic, reason_kind)
        self._cooldowns: dict[str, tuple[float, str]] = {}

    @property
    def total_keys(self) -> int:
        return len(self._keys)

    def __bool__(self) -> bool:
        return bool(self._keys)

    def _is_cooled_down_locked(self, key: str, now: float) -> bool:
        entry = self._cooldowns.get(key)
        if not entry:
            return False
        if now >= entry[0]:
            self._cooldowns.pop(key, None)
            return False
        return True

    def has_available_key(self) -> bool:
        now = time.monotonic()
        with self._lock:
            return any(not self._is_cooled_down_locked(k, now) for k in self._keys)

    def soonest_recovery_seconds(self) -> int:
        now = time.monotonic()
        with self._lock:
            if not self._keys:
                return 0
            if any(not self._is_cooled_down_locked(k, now) for k in self._keys):
                return 0
            soonest = min(until for until, _ in self._cooldowns.values())
            return max(0, int(round(soonest - now)))

    def get_active_key(
        self,
        *,
        allow_fallback_when_all_cooled: bool = False,
        advance: bool = False,
    ) -> str | None:
        """
        Return the current healthy key, skipping cooled-down keys automatically.
        When `advance=True`, advances the round-robin cursor so consecutive calls spread
        evenly across all configured healthy keys before any single key hits quota.
        """
        now = time.monotonic()
        with self._lock:
            n = len(self._keys)
            if n == 0:
                return None
            for offset in range(n):
                idx = (self._cursor + offset) % n
                cand = self._keys[idx]
                if not self._is_cooled_down_locked(cand, now):
                    self._cursor = ((idx + 1) % n) if (advance and n > 1) else idx
                    return cand
            if allow_fallback_when_all_cooled:
                # Pick whichever key recovers soonest
                best_idx = min(range(n), key=lambda i: self._cooldowns.get(self._keys[i], (0.0, ""))[0])
                self._cursor = ((best_idx + 1) % n) if (advance and n > 1) else best_idx
                return self._keys[best_idx]
            return None

    def iter_candidate_keys(
        self,
        *,
        allow_fallback_when_all_cooled: bool = False,
        advance: bool = True,
    ) -> list[str]:
        """
        Return all currently healthy keys ordered starting from the active cursor.
        By default (`advance=True`), proactively advances the round-robin cursor by 1
        so each request automatically rotates across all healthy keys (AI Studio,
        Vertex Express, Groq, Cerebras, OpenRouter, Serper, etc.) while still failing
        over within the same request if a key returns 429/timeout/5xx.
        """
        now = time.monotonic()
        with self._lock:
            n = len(self._keys)
            if n == 0:
                return []
            ordered_indices = [(self._cursor + offset) % n for offset in range(n)]
            healthy_indices = [i for i in ordered_indices if not self._is_cooled_down_locked(self._keys[i], now)]
            if healthy_indices:
                if advance and n > 1:
                    self._cursor = (healthy_indices[0] + 1) % n
                return [self._keys[i] for i in healthy_indices]
            if allow_fallback_when_all_cooled:
                soonest_idx = min(range(n), key=lambda i: self._cooldowns.get(self._keys[i], (0.0, ""))[0])
                if advance and n > 1:
                    self._cursor = (soonest_idx + 1) % n
                return [self._keys[soonest_idx]]
            return []

    def classify_error(self, exc: BaseException | str) -> tuple[bool, float, str]:
        """Classify an exception to decide whether to rotate to the next key and for how long."""
        if isinstance(exc, (TimeoutError,)):
            return True, self._timeout_cd, "timeout"
        name = type(exc).__name__.upper() if isinstance(exc, BaseException) else ""
        msg = str(exc).upper()
        if any(
            tok in msg or tok in name
            for tok in ("TIMEOUT", "TIMED OUT", "DEADLINE_EXCEEDED", "READTIMEOUT", "CONNECTTIMEOUT")
        ):
            return True, self._timeout_cd, "timeout"
        # Billing must be checked before rate limits: Google returns 402 with status
        # RESOURCE_EXHAUSTED when prepaid credits run out, which is not a transient limit.
        # A 429 ("check your plan and billing details") stays a rate limit.
        if "429" not in msg and any(
            tok in msg
            for tok in (
                "402",
                "PAYMENT_REQUIRED",
                "PAYMENT REQUIRED",
                "PAYMENT_METHOD_REQUIRED",
                "CREDITS ARE DEPLETED",
                "DEPLETED",
                "SUBSCRIPTION",
                "BILLING",
                "410",
                "GONE",
            )
        ):
            return True, self._auth_cd, "billing_or_gone"
        if any(
            tok in msg
            for tok in ("429", "RESOURCE_EXHAUSTED", "QUOTA", "RATE_LIMIT", "RATE LIMIT", "TOO MANY REQUESTS")
        ):
            return True, self._rate_limit_cd, "rate_limit"
        if any(
            tok in msg
            for tok in (
                "401",
                "403",
                "UNAUTHENTICATED",
                "PERMISSION_DENIED",
                "API_KEY_INVALID",
                "INVALID_API_KEY",
                "API KEY NOT VALID",
            )
        ):
            return True, self._auth_cd, "auth_error"
        if any(tok in msg for tok in ("500", "502", "503", "504", "UNAVAILABLE", "OVERLOADED", "SERVICE_UNAVAILABLE")):
            return True, self._timeout_cd, "upstream_5xx"
        return False, 0.0, "other"

    def mark_failed(
        self,
        key: str,
        exc: BaseException | str,
        *,
        force_rotate: bool = False,
        cooldown_seconds: float | None = None,
    ) -> tuple[bool, str]:
        """
        Mark a key as failed and rotate the cursor to the next healthy key if rotatable.
        Returns `(rotated, kind)`.
        """
        rotatable, default_cd, kind = self.classify_error(exc)
        if not rotatable and not force_rotate:
            return False, kind
        cd = cooldown_seconds if cooldown_seconds is not None else (default_cd or self._timeout_cd)
        now = time.monotonic()
        with self._lock:
            if key not in self._keys:
                return False, kind
            key_idx = self._keys.index(key)
            self._cooldowns[key] = (now + cd, kind)
            if len(self._keys) > 1:
                self._cursor = (key_idx + 1) % len(self._keys)
            avail = sum(1 for k in self._keys if not self._is_cooled_down_locked(k, now))
        logger.warning(
            "API key pool [%s]: key #%d/%d cooled down for %.0fs (%s); %d healthy key(s) remaining.",
            self.provider,
            key_idx + 1,
            len(self._keys),
            cd,
            kind,
            avail,
        )
        return True, kind

    def mark_success(self, key: str) -> None:
        with self._lock:
            self._cooldowns.pop(key, None)

    def snapshot(self) -> dict[str, Any]:
        """Safe telemetry summary (never exposes key strings or prefixes)."""
        now = time.monotonic()
        with self._lock:
            n = len(self._keys)
            cooled = [
                {
                    "key_slot": idx + 1,
                    "reason": self._cooldowns[k][1],
                    "remaining_s": max(0, int(round(self._cooldowns[k][0] - now))),
                }
                for idx, k in enumerate(self._keys)
                if self._is_cooled_down_locked(k, now)
            ]
            available = n - len(cooled)
            soonest = min((c["remaining_s"] for c in cooled), default=0) if available == 0 else 0
            out: dict[str, Any] = {
                "total_keys": n,
                "available_keys": available,
                "cooled_down_keys": len(cooled),
                "active_slot": (self._cursor + 1) if n else 0,
                "rotation_mode": "round_robin_with_cooldown" if n > 1 else "single_with_cooldown",
                "soonest_recovery_s": soonest,
            }
            if self.provider == "gemini" and n:
                out["key_modes"] = ["vertex_express" if is_vertex_express_key(k) else "ai_studio" for k in self._keys]
            if cooled:
                out["cooldown_details"] = cooled
            return out
