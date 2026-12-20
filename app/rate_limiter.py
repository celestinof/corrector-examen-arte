import asyncio
import time
from collections import deque


class SlidingWindowRateLimiter:
    """Limitador de peticiones por minuto (RPM) para respetar la capa gratuita de Gemini."""

    def __init__(self, max_requests: int = 15, window_seconds: float = 60.0) -> None:
        self.max_requests = max(1, max_requests)
        self.window_seconds = window_seconds
        self._timestamps: deque[float] = deque()
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        """Espera hasta que haya un hueco disponible dentro de la ventana de 60 segundos."""
        while True:
            async with self._lock:
                now = time.monotonic()
                while self._timestamps and (now - self._timestamps[0]) >= self.window_seconds:
                    self._timestamps.popleft()

                if len(self._timestamps) < self.max_requests:
                    self._timestamps.append(now)
                    return

                wait_time = self.window_seconds - (now - self._timestamps[0]) + 0.1

            await asyncio.sleep(max(0.1, wait_time))
