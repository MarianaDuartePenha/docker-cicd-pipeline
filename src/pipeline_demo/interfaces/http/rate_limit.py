"""Rate limit em memória (janela deslizante) por identidade autenticada.

Limitação conhecida: o contador é local ao processo. Com mais de uma réplica é
necessário um backend compartilhado (Redis). Documentado em SECURITY.md.
"""

import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass


class RateLimitExceeded(Exception):
    """Sinaliza 429 com o tempo de espera sugerido."""

    def __init__(self, retry_after_seconds: int) -> None:
        super().__init__("rate limit excedido")
        self.retry_after_seconds = max(1, retry_after_seconds)


@dataclass
class _Window:
    hits: deque[float]


class SlidingWindowLimiter:
    """Permite ``limit`` requisições por janela, com poda preguiçosa."""

    def __init__(
        self,
        limit: int,
        window_seconds: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._limit = limit
        self._window = window_seconds
        self._clock = clock
        self._windows: dict[str, _Window] = {}
        self._lock = threading.Lock()

    def check(self, key: str) -> None:
        now = self._clock()
        with self._lock:
            window = self._windows.setdefault(key, _Window(deque()))
            cutoff = now - self._window
            while window.hits and window.hits[0] <= cutoff:
                window.hits.popleft()
            if len(window.hits) >= self._limit:
                retry_after = self._window - (now - window.hits[0])
                raise RateLimitExceeded(retry_after_seconds=int(retry_after) + 1)
            window.hits.append(now)

    def reset(self) -> None:
        with self._lock:
            self._windows.clear()
