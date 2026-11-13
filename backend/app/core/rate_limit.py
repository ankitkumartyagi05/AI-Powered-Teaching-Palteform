import time
from collections import defaultdict
from typing import Dict, List, Tuple
from fastapi import HTTPException, status


class InMemoryRateLimiter:
    """Sliding-window rate limiter with automatic expiration."""

    def __init__(self):
        # key -> list of timestamps
        self._history: Dict[str, List[float]] = defaultdict(list)
        # key -> lock_until timestamp
        self._lockouts: Dict[str, float] = {}

    def check_rate_limit(
        self,
        key: str,
        max_requests: int,
        window_seconds: int,
        error_message: str = "Too many requests. Please try again later.",
    ) -> None:
        now = time.time()
        # Clean old timestamps
        timestamps = [t for t in self._history[key] if now - t < window_seconds]
        if len(timestamps) >= max_requests:
            retry_after = int(window_seconds - (now - timestamps[0])) + 1
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=error_message,
                headers={"Retry-After": str(max(1, retry_after))},
            )
        timestamps.append(now)
        self._history[key] = timestamps

    def check_resend_cooldown(
        self,
        identifier: str,
        cooldown_seconds: int = 60,
        error_message: str = "Please wait before requesting another OTP.",
    ) -> None:
        now = time.time()
        cooldown_key = f"cooldown:{identifier}"
        lock_until = self._lockouts.get(cooldown_key, 0)
        if now < lock_until:
            wait_remaining = int(lock_until - now) + 1
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"{error_message} You can request another OTP in {wait_remaining} seconds.",
                headers={"Retry-After": str(wait_remaining)},
            )
        self._lockouts[cooldown_key] = now + cooldown_seconds

    def check_login_lockout(
        self,
        identifier: str,
        max_failures: int = 5,
        lockout_seconds: int = 900,  # 15 minutes lockout
    ) -> None:
        now = time.time()
        lock_until = self._lockouts.get(identifier, 0)
        if now < lock_until:
            wait_remaining = int(lock_until - now) + 1
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Account locked due to multiple failed login attempts. Try again in {wait_remaining} seconds.",
                headers={"Retry-After": str(wait_remaining)},
            )

    def record_login_failure(
        self,
        identifier: str,
        max_failures: int = 5,
        lockout_seconds: int = 900,
        window_seconds: int = 900,
    ) -> int:
        now = time.time()
        key = f"fail:{identifier}"
        timestamps = [t for t in self._history[key] if now - t < window_seconds]
        timestamps.append(now)
        self._history[key] = timestamps
        if len(timestamps) >= max_failures:
            self._lockouts[identifier] = now + lockout_seconds
            self._history.pop(key, None)
            return 0  # 0 remaining
        return max_failures - len(timestamps)

    def record_login_success(self, identifier: str) -> None:
        self._history.pop(f"fail:{identifier}", None)
        self._lockouts.pop(identifier, None)

    def reset(self) -> None:
        self._history.clear()
        self._lockouts.clear()


limiter = InMemoryRateLimiter()

