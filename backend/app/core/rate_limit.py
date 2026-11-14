import time
from collections import defaultdict, deque
from typing import Deque, Dict, List, Optional
from fastapi import HTTPException, status


class InMemoryRateLimiter:
    """Sliding-window rate limiter with O(1) deque operations and bounded memory eviction."""

    def __init__(self):
        # key -> deque of timestamps
        self._history: Dict[str, Deque[float]] = defaultdict(deque)
        # key -> lock_until timestamp
        self._lockouts: Dict[str, float] = {}
        self._last_cleanup: float = time.time()

    def _evict_expired(self, now: float) -> None:
        """Evict stale history and lockouts periodically to maintain O(active_keys) space complexity."""
        if now - self._last_cleanup < 60:
            return
        self._last_cleanup = now
        stale_keys = [k for k, q in self._history.items() if not q or (now - q[-1] > 3600)]
        for k in stale_keys:
            self._history.pop(k, None)
        expired_locks = [k for k, until in self._lockouts.items() if until < now]
        for k in expired_locks:
            self._lockouts.pop(k, None)

    def check_rate_limit(
        self,
        key: str,
        max_requests: int,
        window_seconds: int,
        error_message: str = "Too many requests. Please try again later.",
    ) -> None:
        now = time.time()
        self._evict_expired(now)
        queue = self._history[key]
        cutoff = now - window_seconds
        while queue and queue[0] <= cutoff:
            queue.popleft()
        if len(queue) >= max_requests:
            retry_after = int(window_seconds - (now - queue[0])) + 1
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=error_message,
                headers={"Retry-After": str(max(1, retry_after))},
            )
        queue.append(now)

    def check_resend_cooldown(
        self,
        identifier: str,
        cooldown_seconds: int = 60,
        error_message: str = "Please wait before requesting another OTP.",
    ) -> None:
        now = time.time()
        self._evict_expired(now)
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
        self._evict_expired(now)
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
        self._evict_expired(now)
        key = f"fail:{identifier}"
        queue = self._history[key]
        cutoff = now - window_seconds
        while queue and queue[0] <= cutoff:
            queue.popleft()
        queue.append(now)
        if len(queue) >= max_failures:
            self._lockouts[identifier] = now + lockout_seconds
            self._history.pop(key, None)
            return 0  # 0 remaining
        return max_failures - len(queue)

    def record_login_success(self, identifier: str) -> None:
        self._history.pop(f"fail:{identifier}", None)
        self._lockouts.pop(identifier, None)

    def reset(self) -> None:
        self._history.clear()
        self._lockouts.clear()
        self._last_cleanup = time.time()


limiter = InMemoryRateLimiter()

