import time
from collections import defaultdict, deque

from fastapi import Request

from app.errors import TooManyRequests


class RateLimiter:
    """At most `limit` attempts per key in the last `window` seconds (a sliding window).

    Kept in memory: fine for one server process (Render free). With several processes or
    servers each one counts on its own, and the counts would have to move to Postgres or Redis.
    """

    def __init__(self, limit: int, window: int):
        self.limit = limit
        self.window = window
        # key -> times of recent attempts, oldest on the left
        self.attempts: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        recent = self.attempts[key]
        while recent and now - recent[0] > self.window:
            recent.popleft()
        if len(recent) >= self.limit:
            return False
        recent.append(now)
        return True

    def check(self, key: str) -> None:
        if not self.allow(key.strip().lower()):
            raise TooManyRequests()

    def reset(self) -> None:
        self.attempts.clear()


def client_ip(request: Request) -> str:
    # behind Render's proxy this is the real address: uvicorn runs with --proxy-headers
    return request.client.host if request.client else "unknown"


# login and reset are counted per email, not per IP: the whole campus Wi-Fi shares one IP,
# so a per-IP limit would lock out everyone at once. Register has no account yet, so it uses the IP
login_limiter = RateLimiter(limit=5, window=60)
forgot_password_limiter = RateLimiter(limit=3, window=15 * 60)
register_limiter = RateLimiter(limit=20, window=10 * 60)
# giving the admin role asks for the admin's password; counted per admin, so a stolen session can't guess it
admin_password_limiter = RateLimiter(limit=5, window=15 * 60)
# feedback can come from a guest, so it is counted per account when logged in, per IP otherwise
feedback_limiter = RateLimiter(limit=10, window=60 * 60)
# reports need an account, so they are counted per account
report_limiter = RateLimiter(limit=20, window=60 * 60)


def feedback_key(request: Request, user_id: int | None) -> str:
    return f"user:{user_id}" if user_id else f"ip:{client_ip(request)}"


ALL_LIMITERS = (login_limiter, forgot_password_limiter, register_limiter, admin_password_limiter, feedback_limiter,
                report_limiter)
